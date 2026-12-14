"""Measure native-grid boundary and dry-frame errors for the frozen Photi ONNX references."""

from datetime import UTC, datetime
from functools import lru_cache
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import photi_boundary_metrics, photi_lakeice_baselines
from .benchmark_target_camera import read_bound_bytes
from .fixed_water_masks import FIXED_WATER_MASK_RULES
from .photi_lakeice_ade20k import (
    CHECKPOINT, MODEL_FILES, REVISION, WATER_CLASSES, _natural_open_water, _verified_model_files,
)
from .photi_lakeice_baselines import FrameKey, score_pairs, verified_archive, verified_pairs
from .photi_lakeice_onnx_reference import EXPECTED_SHAPES, REFERENCE_SHA256, _input, _mask
from .rosebud_reference import EXPORT_RECEIPT_SHA256, ONNX_VARIANTS, _verified_graphs
from ..reviewed_bundle import sha256_file


def _native_mask(logits: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    import torch

    tensor = torch.from_numpy(logits).contiguous(memory_format=torch.channels_last)
    resized = torch.nn.functional.interpolate(tensor, size=size, mode="bilinear", align_corners=False)
    labels = resized[0].permute(1, 2, 0).numpy().argmax(axis=-1)
    return _natural_open_water(labels)


def _check_cohort(scores: dict, published: dict) -> None:
    if (
        scores["archive_sha256"] != published["archive_sha256"]
        or scores["fixed_pair_list_sha256"] != published["fixed_pair_list_sha256"]
        or len(scores["camera_winters"]) != len(published["camera_winters"])
    ):
        raise ValueError("boundary replay differs from the published Photi cohort")
    for current, recorded in zip(
        [scores["pooled"], *scores["camera_winters"]],
        [published["pooled"], *published["camera_winters"]],
        strict=True,
    ):
        if (
            any(current[key] != value for key, value in recorded.items() if key != "rules")
            or any(current["rules"][rule] != recorded["rules"][rule] for rule in FIXED_WATER_MASK_RULES)
        ):
            raise ValueError("boundary replay changed scored support or published fixed-rule counts")


def evaluate(
    archive: Path,
    model_dir: Path,
    graph_dir: Path,
    pytorch_reference: Path,
    *,
    threads: int = 4,
    variant: str | None = None,
) -> dict:
    import onnxruntime as ort
    import torch
    import transformers
    from transformers import SegformerImageProcessor

    if threads < 1:
        raise ValueError("CPU threads must be positive")
    if variant is not None and variant not in ONNX_VARIANTS:
        raise ValueError(f"unsupported published graph variant: {variant}")
    selected_variants = (variant,) if variant is not None else ONNX_VARIANTS
    recorded = json.loads(read_bound_bytes(pytorch_reference, REFERENCE_SHA256, "published Photi reference"))
    bindings, graphs = _verified_graphs(graph_dir)
    export_receipt = json.loads(read_bound_bytes(
        graph_dir / "research-reference.json", EXPORT_RECEIPT_SHA256, "published ONNX export receipt",
    ))
    torch.set_num_threads(threads)
    with TemporaryDirectory(prefix="hydroshield-photi-processor-") as directory:
        snapshot = Path(directory)
        _verified_model_files(model_dir, snapshot)
        processor = SegformerImageProcessor.from_pretrained(snapshot, local_files_only=True)

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    sessions = {
        name: ort.InferenceSession(graphs[f"onnx_{name}"], options, providers=["CPUExecutionProvider"])
        for name in selected_variants
    }
    del graphs
    boundary = photi_boundary_metrics.PhotiBoundaryMetrics()
    observed_frames = 0
    probe_digests: set[str] = set()
    validated_probes: dict[str, set[str]] = {name: set() for name in selected_variants}

    @lru_cache(maxsize=1)
    def prepare(data: bytes) -> tuple[np.ndarray, tuple[int, int], str]:
        tensor, size = _input(processor, data)
        return tensor.numpy(), size, sha256(data).hexdigest()

    def prediction_for(session, name: str):
        def predict(data: bytes) -> np.ndarray:
            values, size, digest = prepare(data)
            logits, = session.run(["logits"], {"pixel_values": values})
            if logits.shape != EXPECTED_SHAPES[0] or not np.isfinite(logits).all():
                raise ValueError(f"published ONNX graph returned invalid logits: {name}")
            prediction = _native_mask(logits, size)
            if digest in probe_digests:
                expected = _mask(processor, torch.from_numpy(logits), size)
                if not np.array_equal(prediction, expected):
                    raise ValueError(f"native mask differs from the published processor on a probe: {name}")
                validated_probes[name].add(digest)
            return prediction
        return predict

    def observe(key: FrameKey, truth: np.ndarray, predictions: dict[str, np.ndarray]) -> None:
        nonlocal observed_frames
        boundary.add(key, truth, predictions)
        observed_frames += 1
        if observed_frames % 64 == 0:
            print(f"Scored {observed_frames} native fixed-camera frames.", flush=True)

    with verified_archive(archive) as stream:
        print("Verified the publisher archive SHA-256.", flush=True)
        images, labels = verified_pairs(stream)
        probe_digests = {images[tuple(row["frame"])] for row in export_receipt["parity_probes"]}
        if len(probe_digests) != len(export_receipt["parity_probes"]):
            raise ValueError("published native processor probes must bind distinct frames")
        print(f"Verified the paired frame inventory and selected {len(probe_digests)} frozen probes.", flush=True)
        scores = score_pairs(
            stream,
            images,
            labels,
            additional_models={name: prediction_for(session, name) for name, session in sessions.items()},
            observe=observe,
        )
    _check_cohort(scores, recorded)
    if observed_frames != scores["pooled"]["scored_frames"]:
        raise ValueError("native boundary observations differ from the verified scored-frame count")
    if any(probes != probe_digests for probes in validated_probes.values()):
        raise ValueError("a published native processor probe was not scored")

    compact_reproduces_prior = None
    if "fp16_weights" in selected_variants:
        prior = export_receipt["compact_onnx_replay"]
        compact_reproduces_prior = all(
            current["rules"]["fp16_weights"] == original["rules"]["model"]
            for current, original in zip(
                [scores["pooled"], *scores["camera_winters"]],
                [prior["pooled"], *prior["camera_winters"]],
                strict=True,
            )
        )
    return {
        "schema_version": 1,
        "status": "COMPLETE",
        "evidence_class": "published_model_noncommercial_fixed_camera_boundary_reference",
        "evaluated_at_utc": datetime.now(UTC).isoformat(),
        "source_sha256": {
            "runner": sha256_file(Path(__file__)),
            "boundary_metrics": sha256_file(Path(photi_boundary_metrics.__file__)),
            "paired_scorer": sha256_file(Path(photi_lakeice_baselines.__file__)),
        },
        "archive_sha256": scores["archive_sha256"],
        "fixed_pair_list_sha256": scores["fixed_pair_list_sha256"],
        "published_reference_sha256": REFERENCE_SHA256,
        "onnx_export_receipt_sha256": EXPORT_RECEIPT_SHA256,
        "model": {"id": CHECKPOINT, "revision": REVISION, "files_sha256": MODEL_FILES},
        "water_classes": WATER_CLASSES,
        "onnx_variants": {name: bindings[name] for name in selected_variants},
        "platform": {
            "device": "CPU", "threads": threads, "torch": torch.__version__,
            "transformers": transformers.__version__, "onnxruntime": ort.__version__,
        },
        "fixed_rule_counts_match_published": True,
        "compact_pixel_metrics_match_prior": compact_reproduces_prior,
        "published_processor_probe_matches": {name: len(results) for name, results in validated_probes.items()},
        "scored_frames": observed_frames,
        "label_policy": scores["label_policy"],
        "pixel_metrics": {"pooled": scores["pooled"], "camera_winters": scores["camera_winters"]},
        "boundary_metrics": boundary.summary(),
        "scope": (
            "Frozen published graphs and fixed rules on repeated native-grid St. Moritz camera frames. "
            "The labeled negative regions contain ice or snow. Pretraining overlap remains unresolved. "
            "These results support noncommercial research on this lake."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("archive", "model-dir", "graph-dir", "pytorch-reference", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--variant", choices=ONNX_VARIANTS)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("choose a new output path")
    report = evaluate(
        args.archive, args.model_dir, args.graph_dir, args.pytorch_reference,
        threads=args.threads, variant=args.variant,
    )
    payload = (json.dumps(report, indent=2, allow_nan=False) + "\n").encode("utf-8")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".photi-boundary-", dir=args.output.parent) as directory:
        staged = Path(directory) / args.output.name
        staged.write_bytes(payload)
        os.link(staged, args.output)
    print(args.output)


if __name__ == "__main__":
    main()
