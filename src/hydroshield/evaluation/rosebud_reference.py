"""Score frozen published SegFormer exports on the verified freshwater cohort."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np
from PIL import Image

from . import rosebud
from .evaluator import EvaluationAccumulator
from .fixed_water_masks import FIXED_WATER_MASK_RULES, fixed_water_masks
from .photi_lakeice_ade20k import (
    CHECKPOINT, MODEL_FILES, REVISION, WATER_CLASSES, _verified_model_files,
)
from .photi_lakeice_onnx_reference import EXPECTED_SHAPES, LICENSE_SHA256, MASK_DISAGREEMENT_LIMIT, _mask


EXPORT_RECEIPT_SHA256 = "8971f673d8ec3bf5ff749d5d00207a685d5ab623b62760f3818ef4eed6ce8ee7"
ONNX_VARIANTS = ("fp32", "fp16_weights")


def _verified_graphs(graph_dir: Path) -> tuple[dict, dict[str, bytes]]:
    payload = (graph_dir / "research-reference.json").read_bytes()
    if sha256(payload).hexdigest() != EXPORT_RECEIPT_SHA256:
        raise ValueError("the published ONNX reference receipt differs from the frozen revision")
    if sha256((graph_dir / "LICENSE").read_bytes()).hexdigest() != LICENSE_SHA256:
        raise ValueError("the published ONNX license differs from the recorded license")
    record = json.loads(payload)
    graphs = {}
    for variant in ONNX_VARIANTS:
        graph = (graph_dir / f"ade20k_reference_{variant}.onnx").read_bytes()
        binding = record["variants"][variant]
        if sha256(graph).hexdigest() != binding["sha256"] or len(graph) != binding["bytes"]:
            raise ValueError(f"published ONNX bytes differ from the frozen artifact: {variant}")
        graphs[f"onnx_{variant}"] = graph
    return record["variants"], graphs


def _score(archive: ZipFile, predict: Callable[[np.ndarray], dict[str, np.ndarray]]) -> dict:
    export_arms = tuple(f"onnx_{variant}" for variant in ONNX_VARIANTS)
    arms = ("pytorch", *export_arms, *FIXED_WATER_MASK_RULES)
    scores = {
        group: {
            arm: EvaluationAccumulator(boundary_tolerance=rosebud.BOUNDARY_TOLERANCE) for arm in arms
        }
        for group, _ in rosebud.TRAVERSALS
    }
    parity = {
        group: {
            arm: {"identical_frames": 0, "different_pixels": 0, "total_pixels": 0,
                  "maximum_frame_disagreement": 0.0}
            for arm in export_arms
        }
        for group in scores
    }
    for group, frame_id, data, truth in rosebud._frames(archive):
        with Image.open(BytesIO(data)) as image:
            rgb = np.asarray(image)
        masks = predict(rgb)
        for arm in export_arms:
            different = int(np.count_nonzero(masks["pytorch"] != masks[arm]))
            comparison = parity[group][arm]
            comparison["identical_frames"] += int(different == 0)
            comparison["different_pixels"] += different
            comparison["total_pixels"] += truth.size
            comparison["maximum_frame_disagreement"] = max(
                comparison["maximum_frame_disagreement"], different / truth.size,
            )
        for arm, mask in (*masks.items(), *fixed_water_masks(rgb)):
            scores[group][arm].add(frame_id, truth, mask)

    traversals = {
        group: {arm: accumulator.summary() for arm, accumulator in group_scores.items()}
        for group, group_scores in scores.items()
    }
    for group, count in rosebud.TRAVERSALS:
        if any(summary["sample_count"] != len(count) for summary in traversals[group].values()):
            raise ValueError("evaluation arms did not cover the same traversal")
    return {"traversals": traversals, "native_mask_parity": parity}


def evaluate(archive_path: Path, model_dir: Path, graph_dir: Path, *, threads: int = 4) -> dict:
    import onnxruntime as ort
    import torch
    import transformers
    from transformers import SegformerForSemanticSegmentation, SegformerImageProcessor

    if threads < 1:
        raise ValueError("CPU threads must be positive")
    bindings, graphs = _verified_graphs(graph_dir)
    torch.set_num_threads(threads)
    with TemporaryDirectory(prefix="hydroshield-ade20k-") as directory:
        snapshot = Path(directory)
        _verified_model_files(model_dir, snapshot)
        processor = SegformerImageProcessor.from_pretrained(snapshot, local_files_only=True)
        model = SegformerForSemanticSegmentation.from_pretrained(
            snapshot, local_files_only=True, use_safetensors=True,
        ).eval()
    if model.config.num_labels != 150 or any(
        model.config.id2label.get(class_id) != label for class_id, label in WATER_CLASSES.items()
    ):
        raise ValueError("the published model labels differ from the frozen mapping")

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    sessions = {
        name: ort.InferenceSession(graph, options, providers=["CPUExecutionProvider"])
        for name, graph in graphs.items()
    }
    frames = 0

    def predict(rgb: np.ndarray) -> dict[str, np.ndarray]:
        nonlocal frames
        values = processor(images=rgb, return_tensors="pt")["pixel_values"]
        with torch.inference_mode():
            logits = {"pytorch": model(pixel_values=values).logits.numpy()}
        for name, session in sessions.items():
            logits[name], = session.run(["logits"], {"pixel_values": values.numpy()})
        if any(array.shape != EXPECTED_SHAPES[0] or not np.isfinite(array).all()
               for array in logits.values()):
            raise ValueError("a published reference returned invalid logits")
        frames += 1
        if frames % 100 == 0:
            print(f"Scored {frames} freshwater frames.", flush=True)
        return {
            name: _mask(processor, torch.from_numpy(array), rgb.shape[:2])
            for name, array in logits.items()
        }

    with rosebud._verified_archive(archive_path) as archive:
        scores = _score(archive, predict)
    return {
        "schema_version": 1,
        "status": "COMPLETE",
        "evidence_class": "published_model_noncommercial_freshwater_reference",
        "evaluated_at_utc": datetime.now(UTC).isoformat(),
        "evaluator_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "source_doi": "10.4231/MMJ2-NH88",
        "archive_sha256": rosebud.ARCHIVE_SHA256,
        "image_and_class_mask_pair_list_sha256": rosebud.PAIR_LIST_SHA256,
        "scoring_image_size": list(rosebud.SIZE),
        "model": {"id": CHECKPOINT, "revision": REVISION, "files_sha256": MODEL_FILES},
        "water_classes": WATER_CLASSES,
        "onnx_export_receipt_sha256": EXPORT_RECEIPT_SHA256,
        "onnx_variants": {
            name: {key: binding[key] for key in ("sha256", "bytes")}
            for name, binding in bindings.items()
        },
        "platform": {"device": "CPU", "threads": threads, "torch": torch.__version__,
                     "transformers": transformers.__version__, "onnxruntime": ort.__version__},
        "boundary_tolerance_pixels": rosebud.BOUNDARY_TOLERANCE,
        "mask_disagreement_fraction_limit": MASK_DISAGREEMENT_LIMIT,
        "fixed_rules": FIXED_WATER_MASK_RULES,
        "scope": (
            "Frozen published model and mask-rule comparison on two moving-camera traversals. "
            "Pretraining overlap is unresolved. Utility release, dry-scene performance and "
            "fixed-camera transfer require their own evidence."
        ),
        **scores,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("archive", "model-dir", "graph-dir", "output"):
        parser.add_argument(f"--{option}", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("choose a new output path")
    report = evaluate(args.archive, args.model_dir, args.graph_dir, threads=args.threads)
    payload = (json.dumps(report, indent=2, allow_nan=False) + "\n").encode("utf-8")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".rosebud-reference-", dir=args.output.parent) as directory:
        staged = Path(directory) / args.output.name
        staged.write_bytes(payload)
        os.link(staged, args.output)
    print(args.output)


if __name__ == "__main__":
    main()
