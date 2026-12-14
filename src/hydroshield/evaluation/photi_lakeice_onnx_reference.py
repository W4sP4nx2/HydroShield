"""Export and replay the published ADE20K checkpoint for local research."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np
from PIL import Image

from hydroshield.evaluation.compact_onnx import write_fp16_weight_variant
from hydroshield.evaluation.onnx_parity import compare_outputs
from hydroshield.evaluation.photi_lakeice_ade20k import (
    CHECKPOINT, MODEL_FILES, REVISION, WATER_CLASSES, _natural_open_water, _verified_model_files,
)
from hydroshield.evaluation.photi_lakeice_baselines import (
    _fixed_members, _water_mask, score_pairs, verified_archive, verified_pairs,
)
from hydroshield.reviewed_bundle import sha256_file


REFERENCE_SHA256 = "83961efdcc095e67088e85858c41184ad3866ed33f343281460ab74bb785dd92"
LICENSE_SHA256 = "f549820c06519e3105e5174a2fd7285224ffd2268a7f879a843b1a255fd04a61"
LICENSE_URI = "https://github.com/NVlabs/SegFormer/blob/master/LICENSE"
OUTPUTS = ("logits", "embedding")
EXPECTED_SHAPES = [(1, 150, 128, 128), (1, 256)]
VARIANTS = ("fp32", "fp16_weights")
TOLERANCES = {"fp32": (1e-4, 1e-3), "fp16_weights": (0.1, 0.0)}
MASK_DISAGREEMENT_LIMIT = 0.001
METRICS = (
    "water_iou", "water_recall", "dry_scene_false_positive_rate", "dry_pixel_false_positive_rate",
)


def _input(processor, data):
    with Image.open(BytesIO(data)) as image:
        size = (image.height, image.width)
        values = processor(images=image.convert("RGB"), return_tensors="pt")["pixel_values"]
    return values, size


def _mask(processor, logits, size):
    labels, = processor.post_process_semantic_segmentation(
        SimpleNamespace(logits=logits), target_sizes=[size],
    )
    return _natural_open_water(labels.numpy())


def _probe_frames(stream, images, labels):
    selected = {}
    for key in sorted(labels):
        with Image.open(BytesIO(labels[key])) as label:
            truth, status = _water_mask(label)
        if truth is not None:
            selected.setdefault((*key[:2], status), key)
    if len(selected) != 6:
        raise ValueError("expected one wet and one dry probe in each scored camera/winter group")
    by_key = {key: strata[-1] for strata, key in selected.items()}
    stream.seek(0)
    found = {}
    import tarfile

    with tarfile.open(fileobj=stream, mode="r|xz") as archive:
        for key, _, data in _fixed_members(archive, "Data"):
            if key in by_key:
                if sha256(data).hexdigest() != images[key]:
                    raise ValueError("probe frame differs from the verified inventory")
                found[key] = data
                if len(found) == len(by_key):
                    break
    return [(key, by_key[key], found[key]) for key in sorted(by_key)]


def _check_parity(model, processor, sessions, examples):
    import torch

    rows = []
    with torch.inference_mode():
        for key, status, image in examples:
            pixels, size = _input(processor, image)
            reference = dict(zip(OUTPUTS, (value.numpy() for value in model(pixels)), strict=True))
            expected = _mask(processor, torch.from_numpy(reference["logits"]), size)
            by_variant = {}
            for variant, session in sessions.items():
                outputs = session.run(list(OUTPUTS), {"pixel_values": pixels.numpy()})
                if [value.shape for value in outputs] != EXPECTED_SHAPES:
                    raise ValueError("unexpected ADE20K ONNX output shape")
                actual = dict(zip(OUTPUTS, outputs, strict=True))
                abs_tol, rel_tol = TOLERANCES[variant]
                parity = compare_outputs(
                    reference, actual, absolute_tolerance=abs_tol, relative_tolerance=rel_tol,
                )
                mask = _mask(processor, torch.from_numpy(actual["logits"]), size)
                different = int(np.count_nonzero(expected != mask))
                by_variant[variant] = {
                    "tensor_parity": parity.to_dict(),
                    "mask_pixels": int(mask.size),
                    "different_mask_pixels": different,
                    "mask_disagreement_fraction": different / mask.size,
                }
            rows.append({"frame": list(key), "label_support": status, "variants": by_variant})
    return rows


def _variant_summary(probes, variant):
    rows = [probe["variants"][variant] for probe in probes]
    difference = max(row["mask_disagreement_fraction"] for row in rows)
    tensors_pass = all(row["tensor_parity"]["passed"] for row in rows)
    return {
        "tensor_parity_passed": tensors_pass,
        "max_mask_disagreement_fraction": difference,
        "passes": tensors_pass and difference <= MASK_DISAGREEMENT_LIMIT,
    }


def run(archive, model_dir, published_receipt, license_path, output, *, threads):
    import onnx
    import onnxruntime as ort
    import torch
    import transformers
    from transformers import SegformerForSemanticSegmentation, SegformerImageProcessor

    from hydroshield.pipelines.train_segformer_mvp import SegformerEdgeExport, export_fixed_onnx

    if threads < 1:
        raise ValueError("CPU threads must be positive")
    if output.exists() or output.is_symlink():
        raise FileExistsError("choose a new output directory")
    reference, license_data = published_receipt.read_bytes(), license_path.read_bytes()
    if sha256(reference).hexdigest() != REFERENCE_SHA256 or sha256(license_data).hexdigest() != LICENSE_SHA256:
        raise ValueError("expected the pinned PyTorch reference receipt and NVIDIA license")
    recorded = json.loads(reference)
    torch.set_num_threads(threads)

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".photi-reference-", dir=output.parent) as directory:
        stage = Path(directory)
        with TemporaryDirectory() as checkpoint:
            snapshot = Path(checkpoint)
            _verified_model_files(model_dir, snapshot)
            model = SegformerForSemanticSegmentation.from_pretrained(
                snapshot, local_files_only=True, use_safetensors=True,
            ).eval()
            processor = SegformerImageProcessor.from_pretrained(snapshot, local_files_only=True)
        if model.config.num_labels != 150 or any(
            model.config.id2label.get(key) != name for key, name in WATER_CLASSES.items()
        ):
            raise ValueError("ADE20K labels differ from the frozen reference")

        paths = {variant: stage / f"ade20k_reference_{variant}.onnx" for variant in VARIANTS}
        export_fixed_onnx(model, paths["fp32"])
        graph = onnx.load(paths["fp32"], load_external_data=False)
        onnx.helper.set_model_props(graph, {
            "checkpoint": CHECKPOINT, "revision": REVISION, "license": LICENSE_URI,
            "evidence_scope": "local noncommercial reference; ADE20K 150-class output",
        })
        onnx.checker.check_model(graph, full_check=True)
        onnx.save(graph, paths["fp32"])
        del graph
        count = write_fp16_weight_variant(paths["fp32"], paths["fp16_weights"])
        print(f"Exported both references and compacted {count} initializers.", flush=True)

        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        sessions = {
            variant: ort.InferenceSession(path.read_bytes(), options, providers=["CPUExecutionProvider"])
            for variant, path in paths.items()
        }
        with verified_archive(archive) as stream:
            images, labels = verified_pairs(stream)
            probes = _check_parity(SegformerEdgeExport(model).eval(), processor, sessions,
                                  _probe_frames(stream, images, labels))
            summaries = {variant: _variant_summary(probes, variant) for variant in VARIANTS}
            print(f"Completed same-frame parity on {len(probes)} real probes.", flush=True)
            del model
            session = sessions.pop("fp16_weights")
            sessions.clear()
            calls = 0

            def predict(data):
                nonlocal calls
                values, size = _input(processor, data)
                logits, = session.run(["logits"], {"pixel_values": values.numpy()})
                calls += 1
                if calls % 256 == 0:
                    print(f"Replayed {calls} fixed-camera frames.", flush=True)
                return _mask(processor, torch.from_numpy(logits), size)

            scores = score_pairs(stream, images, labels, predict)
        pooled, base = scores["pooled"], recorded["pooled"]
        if (
            scores["fixed_pair_list_sha256"] != recorded["fixed_pair_list_sha256"]
            or calls != pooled["scored_frames"] or calls != base["scored_frames"]
            or any(pooled["rules"][key] != base["rules"][key] for key in base["rules"] if key != "model")
        ):
            raise ValueError("ONNX and PyTorch cohort or fixed-rule support differs")

        report = {
            "evidence_class": "published_model_noncommercial_onnx_reference",
            "recorded_at_utc": datetime.now(UTC).isoformat(),
            "published_reference_sha256": REFERENCE_SHA256,
            "license_sha256": LICENSE_SHA256,
            "model": {"id": CHECKPOINT, "revision": REVISION, "files_sha256": MODEL_FILES},
            "water_classes": WATER_CLASSES,
            "runtime": {"onnx": onnx.__version__, "onnxruntime": ort.__version__,
                        "torch": torch.__version__, "transformers": transformers.__version__, "threads": threads},
            "variants": {variant: {"sha256": sha256_file(path), "bytes": path.stat().st_size,
                                   **summaries[variant]} for variant, path in paths.items()},
            "compacted_initializers": count,
            "probe_policy": "First sorted wet and dry scored pair in each eligible camera/winter group",
            "mask_disagreement_limit": MASK_DISAGREEMENT_LIMIT,
            "parity_probes": probes,
            "compact_onnx_replay": scores,
            "delta_from_pytorch": {key: pooled["rules"]["model"][key] - base["rules"]["model"][key]
                                   for key in METRICS},
            "claim_scope": "Local research reference for the published 150-class checkpoint and fixed St. Moritz cohort.",
        }
        (stage / "LICENSE").write_bytes(license_data)
        (stage / "research-reference.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        copytree(stage, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--pytorch-reference", required=True, type=Path)
    parser.add_argument("--license", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--threads", default=4, type=int)
    args = parser.parse_args()
    run(args.archive, args.model_dir, args.pytorch_reference, args.license, args.output_dir, threads=args.threads)


if __name__ == "__main__":
    main()
