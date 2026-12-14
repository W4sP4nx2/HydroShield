"""Verify a frozen SegFormer export against its checkpoint on calibration frames."""

from __future__ import annotations

import argparse
import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np

from backend.app.vision import OnnxSegmenter
from backend.app.vision.preprocess import PreprocessedFrame, decode_bgr_image, preprocess_bgr_image
from hydroshield.data_contract import resolve_dataset_path
from hydroshield.evaluation.compact_onnx import write_fp16_weight_variant, write_int16_weight_variant
from hydroshield.evaluation.onnx_parity import compare_outputs
from hydroshield.evaluation.vision_preview import (
    COMPACT_REPORT_KEYS,
    read_warm_dossier,
    segmenter_for_artifact,
)
from hydroshield.manifest import (
    manifest_asset_scope_issues,
    read_manifest,
    read_verified_manifest_file,
)
from hydroshield.reviewed_bundle import sha256_file
from hydroshield.training_artifacts import StoredArtifact, read_verified_training_artifact
from hydroshield.vision_metrics import MAX_ONNX_MODEL_BYTES

ABSOLUTE_TOLERANCE = 1e-4
RELATIVE_TOLERANCE = 1e-3
MASK_DISAGREEMENT_LIMIT = 0.001
COMPACT_MODEL_LIMIT_BYTES = MAX_ONNX_MODEL_BYTES


def load_bound_segformer_checkpoint(run_dir: Path, artifacts: dict[str, StoredArtifact]):
    from transformers import AutoModelForSemanticSegmentation

    # Transformers loads by directory. Give it only the two checked files, so
    # it cannot reopen a mutable path after verifying its digest.
    with TemporaryDirectory(prefix="hydroshield-checkpoint-") as temporary:
        snapshot = Path(temporary)
        for artifact_id, filename in (
            ("model_config", "config.json"),
            ("model_weights", "model.safetensors"),
        ):
            entry = artifacts.get(artifact_id)
            if entry is None or entry.relative_path != f"checkpoint/{filename}":
                raise ValueError(f"training dossier does not bind checkpoint/{filename}")
            (snapshot / filename).write_bytes(read_verified_training_artifact(run_dir, entry))
        model = AutoModelForSemanticSegmentation.from_pretrained(
            snapshot, local_files_only=True, use_safetensors=True,
        )
    if model.config.model_type != "segformer" or model.config.id2label != {0: "background", 1: "water"}:
        raise ValueError("checkpoint must use the SegFormer background/water class mapping")
    return model


def _compare_frame(
    segmenter: OnnxSegmenter, sample: PreprocessedFrame,
    expected: dict[str, np.ndarray], actual: dict[str, np.ndarray],
) -> dict[str, Any]:
    parity = compare_outputs(
        expected, actual, absolute_tolerance=ABSOLUTE_TOLERANCE,
        relative_tolerance=RELATIVE_TOLERANCE,
    )
    reference_mask = segmenter.restore_water_probability(
        expected["logits"], sample.transform,
    ) >= segmenter.mask_threshold
    actual_mask = segmenter.restore_water_probability(
        actual["logits"], sample.transform,
    ) >= segmenter.mask_threshold
    different_pixels = int(np.count_nonzero(reference_mask != actual_mask))
    disagreement = different_pixels / reference_mask.size
    return {
        "pixel_count": reference_mask.size,
        "different_mask_pixels": different_pixels,
        "mask_disagreement_fraction": disagreement,
        "output_parity": parity.to_dict(),
        "passed": parity.passed and disagreement <= MASK_DISAGREEMENT_LIMIT,
    }


def verify_export(run_dir: Path, manifest_path: Path) -> tuple[Path, bool]:
    import onnx
    import onnxruntime as ort
    import torch

    from hydroshield.pipelines.train_segformer_mvp import SegformerEdgeExport

    output = run_dir / "onnx_verification"
    if output.exists():
        raise FileExistsError(f"ONNX verification already recorded: {output}")
    locked_report = run_dir / "locked_test_report.json"
    if locked_report.exists():
        raise FileExistsError("ONNX verification must precede the locked test attempt")
    dossier = read_warm_dossier(run_dir)
    try:
        manifest_bytes = read_verified_manifest_file(manifest_path, dossier.source_manifest.sha256)
    except ValueError as error:
        raise ValueError("verification manifest differs from the frozen source manifest") from error
    dossier_path = run_dir / "artifact_manifest.json"
    files = {artifact.artifact_id: artifact for artifact in dossier.artifacts}
    if "onnx_fp32" not in files:
        raise ValueError("dossier does not bind the FP32 ONNX export")
    segmenter = segmenter_for_artifact(run_dir, dossier, files["onnx_fp32"])
    frame = read_manifest(BytesIO(manifest_bytes))
    scope_issues = manifest_asset_scope_issues(frame, manifest_path, asset_splits={"calibration"})
    if scope_issues:
        raise ValueError(f"calibration asset scope check failed: {scope_issues[0].message}")
    calibration = frame.loc[frame["modality"].eq("image") & frame["split"].eq("calibration")]
    examples = (
        calibration.sort_values(["sample_id", "group_id"])
        .drop_duplicates("group_id")
        .head(3)
    )
    if examples.empty:
        raise ValueError("verification manifest has no calibration frames")

    onnx_bytes = read_verified_training_artifact(run_dir, files["onnx_fp32"])
    graph = onnx.load_model_from_string(onnx_bytes)
    if any(tensor.data_location == onnx.TensorProto.EXTERNAL for tensor in graph.graph.initializer):
        raise ValueError("ONNX verification requires a self-contained graph")
    onnx.checker.check_model(graph)
    settings = ort.SessionOptions()
    settings.intra_op_num_threads = 1
    settings.inter_op_num_threads = 1
    session = ort.InferenceSession(onnx_bytes, settings, providers=["CPUExecutionProvider"])
    names = ["logits", "embedding"]
    if (
        [item.name for item in session.get_inputs()] != ["pixel_values"]
        or [item.name for item in session.get_outputs()] != names
    ):
        raise ValueError("ONNX signature must expose pixel_values, logits and embedding")
    checkpoint = load_bound_segformer_checkpoint(run_dir, files).eval()
    reference = SegformerEdgeExport(checkpoint)

    reports: list[dict[str, Any]] = []
    with TemporaryDirectory(prefix="onnx-verification-", dir=run_dir) as temporary:
        staging = Path(temporary)
        probe = staging / "benchmark_input.npy"
        verified_fp32 = staging / "verified-fp32.onnx"
        verified_fp32.write_bytes(onnx_bytes)
        compact_paths: dict[str, Path] = {}
        compact_reports: dict[str, dict[str, Any]] = {}
        compact_sessions: dict[str, ort.InferenceSession] = {}
        for variant, storage, write_variant in (
            ("fp16_weights", "fp16", write_fp16_weight_variant),
            ("int16_weights", "int16_per_output_channel", write_int16_weight_variant),
        ):
            key = COMPACT_REPORT_KEYS[variant]
            path = staging / f"model_{variant}.onnx"
            compact_paths[key] = path
            compact = {
                "weight_storage": storage,
                "compute": "fp32",
                "exclusive_size_limit_bytes": COMPACT_MODEL_LIMIT_BYTES,
            }
            compact_reports[key] = compact
            try:
                compact["converted_initializers"] = write_variant(verified_fp32, path)
                compact["onnx_sha256"] = sha256_file(path)
                compact["model_bytes"] = path.stat().st_size
                compact_sessions[key] = ort.InferenceSession(
                    str(path), settings, providers=["CPUExecutionProvider"],
                )
            except Exception as error:
                compact["error"] = str(error)

        verified_fp32.unlink()
        for row in examples.itertuples(index=False):
            image_path = resolve_dataset_path(row.file_path, manifest_path)
            image_bytes = read_verified_manifest_file(image_path, row.content_sha256)
            sample = preprocess_bgr_image(decode_bgr_image(image_bytes), segmenter.preprocess_config)
            actual = dict(zip(names, session.run(names, {"pixel_values": sample.tensor}), strict=True))
            with torch.inference_mode():
                torch_outputs = reference(torch.from_numpy(sample.tensor))
            expected = dict(zip(names, (tensor.numpy() for tensor in torch_outputs), strict=True))
            side = (segmenter.image_size + 3) // 4
            if [actual[name].shape for name in names] != [(1, 2, side, side), (1, 256)]:
                raise ValueError("ONNX export returned unexpected SegFormer-B0 output shapes")
            result = {
                "sample_id": row.sample_id,
                "group_id": row.group_id,
                "image_sha256": row.content_sha256,
                **_compare_frame(segmenter, sample, expected, actual),
            }
            for key, compact_session in list(compact_sessions.items()):
                try:
                    variant_outputs = dict(zip(names, compact_session.run(
                        names, {"pixel_values": sample.tensor},
                    ), strict=True))
                    result[key] = _compare_frame(segmenter, sample, expected, variant_outputs)
                except Exception as error:
                    del compact_sessions[key]
                    compact_reports[key]["error"] = str(error)
            reports.append(result)
            if len(reports) == 1:
                np.save(probe, sample.tensor, allow_pickle=False)

        passed = all(report["passed"] for report in reports)
        if not passed:
            probe.unlink()
        for key, compact in compact_reports.items():
            path = compact_paths[key]
            available = key in compact_sessions
            compact_passed = (
                passed and available and compact["model_bytes"] < COMPACT_MODEL_LIMIT_BYTES
                and all(sample[key]["passed"] for sample in reports)
            )
            if compact_passed:
                compact["status"] = "PASS"
                compact["file"] = path.name
            else:
                compact["status"] = "FAIL" if available else "UNAVAILABLE"
                path.unlink(missing_ok=True)
        report = {
            "schema_version": 1,
            "status": "PASS" if passed else "FAIL",
            "artifact_manifest_sha256": sha256_file(dossier_path),
            "phase": "before_locked_test",
            "checkpoint_sha256": files["model_weights"].sha256,
            "onnx_sha256": files["onnx_fp32"].sha256,
            "source_manifest_sha256": dossier.source_manifest.sha256,
            "calibration_sample_count": len(reports),
            "claim_ceiling": dossier.claim_ceiling,
            "mask_threshold": segmenter.mask_threshold,
            "mask_disagreement_fraction_limit": MASK_DISAGREEMENT_LIMIT,
            "reference_provider": f"PyTorch {torch.__version__} CPU",
            "candidate_provider": f"ONNX Runtime {ort.__version__} CPUExecutionProvider",
            "benchmark_input_sha256": sha256_file(probe) if passed else None,
            **compact_reports,
            "samples": reports,
            "release_permitted": False,
        }
        (staging / "report.json").write_text(
            json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8",
        )
        if locked_report.exists():
            raise FileExistsError("locked test was reserved during attempted export verification")
        staging.rename(output)
    return output / "report.json", passed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    report, passed = verify_export(args.run_dir, args.manifest)
    print(f"ONNX export verification {'passed' if passed else 'failed'}: {report}")
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
