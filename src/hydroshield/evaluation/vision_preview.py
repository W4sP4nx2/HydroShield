"""Prepare local ONNX previews and extract metrics from the locked test."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from backend.app.vision import OnnxSegmenter
from hydroshield.evaluation.onnx_parity import COMPACT_REPORT_KEYS, ONNX_VARIANTS, OnnxVariant
from hydroshield.reviewed_bundle import sha256_file
from hydroshield.training_artifacts import (
    StoredArtifact,
    TrainingArtifactManifest,
    verify_training_artifact_manifest,
)
from hydroshield.vision_metrics import VisionLockedTestMetrics
from hydroshield.vision_target_sources import PretestParity


def read_warm_dossier(run_dir: Path) -> TrainingArtifactManifest:
    dossier = TrainingArtifactManifest.model_validate_json(
        (run_dir / "artifact_manifest.json").read_bytes()
    )
    if dossier.run_mode != "train" or dossier.test_role_status != "sealed_during_training":
        raise ValueError("expected a warm-trained candidate with a sealed test role")
    verify_training_artifact_manifest(dossier, run_dir)
    return dossier


def segmenter_for_artifact(
    run_dir: Path, dossier: TrainingArtifactManifest, artifact: StoredArtifact,
) -> OnnxSegmenter:
    preprocessing = dossier.preprocessing_contract
    if preprocessing.label_mapping != {"background": 0, "water": 1, "ignore": 255}:
        raise ValueError("candidate has an unexpected segmentation label mapping")
    return OnnxSegmenter(
        run_dir / artifact.relative_path,
        conformal_qhat=None,
        image_size=preprocessing.image_size,
        mask_threshold=preprocessing.water_probability_threshold,
        model_sha256=artifact.sha256,
    )


def verified_onnx_artifacts(
    run_dir: Path, dossier: TrainingArtifactManifest,
) -> tuple[dict[OnnxVariant, StoredArtifact], str]:
    """Resolve only the artifacts that passed verification before test scoring."""
    artifacts = {artifact.artifact_id: artifact for artifact in dossier.artifacts}
    fp32 = artifacts.get("onnx_fp32")
    checkpoint = artifacts.get("model_weights")
    if fp32 is None or checkpoint is None:
        raise ValueError("dossier must bind both the ONNX export and checkpoint weights")
    parity_path = run_dir / "onnx_verification/report.json"
    parity_bytes = parity_path.read_bytes()
    parity = PretestParity.model_validate_json(parity_bytes)
    mask_threshold = dossier.preprocessing_contract.water_probability_threshold
    if (
        parity.artifact_manifest_sha256 != sha256_file(run_dir / "artifact_manifest.json")
        or parity.checkpoint_sha256 != checkpoint.sha256
        or parity.source_manifest_sha256 != dossier.source_manifest.sha256
        or parity.onnx_sha256 != fp32.sha256
    ):
        raise ValueError("invalid pre-test ONNX verification for this training dossier")
    if not parity.summarize(fp32.sha256, mask_threshold)[0]:
        raise ValueError("pre-test FP32 ONNX verification did not pass its measured probes")
    models: dict[OnnxVariant, StoredArtifact] = {"fp32": fp32}
    for variant, report_key in COMPACT_REPORT_KEYS.items():
        compact = getattr(parity, report_key)
        if compact is None or compact.status != "PASS":
            continue
        filename = f"model_{variant}.onnx"
        if compact.file != filename:
            raise ValueError("unexpected compact ONNX filename in verification report")
        if compact.onnx_sha256 is None or compact.model_bytes is None or compact.onnx_sha256 == fp32.sha256:
            raise ValueError("compact ONNX verification must identify a distinct artifact")
        parity.summarize(compact.onnx_sha256, mask_threshold)
        path = (parity_path.parent / filename).resolve()
        if (
            not path.is_relative_to(run_dir.resolve())
            or path.stat().st_size != compact.model_bytes
            or sha256_file(path) != compact.onnx_sha256
        ):
            raise ValueError("compact ONNX differs from the verified artifact")
        models[variant] = StoredArtifact(
            artifact_id=f"onnx_{variant}",
            relative_path=f"onnx_verification/{filename}",
            sha256=compact.onnx_sha256,
            size_bytes=compact.model_bytes,
            media_type="application/onnx",
        )
    return models, sha256(parity_bytes).hexdigest()


def open_candidate(
    run_dir: Path, *, variant: OnnxVariant = "fp32",
) -> tuple[OnnxSegmenter, VisionLockedTestMetrics | None]:
    dossier = read_warm_dossier(run_dir)
    artifacts = {artifact.artifact_id: artifact for artifact in dossier.artifacts}
    if "onnx_fp32" not in artifacts or "model_weights" not in artifacts:
        raise ValueError("dossier must bind both the ONNX export and checkpoint weights")
    if variant == "fp32":
        candidate = artifacts["onnx_fp32"]
    else:
        verified, _ = verified_onnx_artifacts(run_dir, dossier)
        if variant not in verified:
            raise ValueError(f"requested ONNX variant did not pass verification: {variant}")
        candidate = verified[variant]
    segmenter = segmenter_for_artifact(run_dir, dossier, candidate)

    report_path = run_dir / "locked_test_report.json"
    if not report_path.is_file():
        return segmenter, None
    report_bytes = report_path.read_bytes()
    report = json.loads(report_bytes)
    if report.get("status") == "STARTED":
        return segmenter, None
    if (
        report.get("schema_version") != 1
        or report.get("status") != "COMPLETE"
        or report.get("artifact_manifest_sha256") != sha256_file(run_dir / "artifact_manifest.json")
        or report.get("checkpoint_sha256") != artifacts["model_weights"].sha256
        or report.get("manifest_sha256") != dossier.source_manifest.sha256
    ):
        raise ValueError("locked test report does not match this training dossier")
    evaluation_scope = "public_camera_grouped_checkpoint_test"
    if "onnx_models" in report:
        verified, verification_sha256 = verified_onnx_artifacts(run_dir, dossier)
        if (
            report.get("onnx_verification_sha256") != verification_sha256
            or report["onnx_models"] != {key: artifact.sha256 for key, artifact in verified.items()}
            or report["onnx_models"].get(variant) != candidate.sha256
            or set(report.get("onnx_evaluations", {})) != set(verified)
        ):
            raise ValueError("locked ONNX test report does not match the verified exports")
        summary = report["onnx_evaluations"][variant]["summary"]
        evaluation_scope = "public_camera_grouped_onnx_test"
    elif variant == "fp32":
        summary = report["evaluation"]["summary"]
    else:
        return segmenter, None

    if summary["sample_count"] != report["test_samples"]:
        raise ValueError("locked test counts disagree")
    pooled, macro = summary["pooled"], summary["macro"]
    metrics = VisionLockedTestMetrics(
        evaluation_scope=evaluation_scope,
        model_sha256=candidate.sha256,
        checkpoint_sha256=report["checkpoint_sha256"],
        source_manifest_sha256=report["manifest_sha256"],
        locked_report_sha256=sha256(report_bytes).hexdigest(),
        training_receipt_generated_at_utc=dossier.generated_at_utc,
        mask_threshold=segmenter.mask_threshold,
        test_samples=report["test_samples"],
        test_groups=report["test_groups"],
        water_iou=pooled["water_iou"],
        water_dice=pooled["water_dice"],
        water_precision=pooled["water_precision"],
        water_recall=pooled["water_recall"],
        mean_boundary_f1=macro["mean_boundary_f1"],
        mean_expected_calibration_error=macro["mean_expected_calibration_error"],
        mean_brier_score=macro["mean_brier_score"],
    )
    return segmenter, metrics


def create_fixture(directory: Path) -> tuple[OnnxSegmenter, Path, np.ndarray]:
    """Generate a deterministic image, labelled mask and executable toy ONNX graph."""
    import onnx
    from onnx import TensorProto, helper, numpy_helper
    from PIL import Image

    rows, cols = np.indices((128, 128))
    truth = rows >= 64 + (cols // 16 - 4)
    texture = ((3 * rows + 5 * cols) % 29).astype(np.uint8)[..., None]
    rgb = np.where(truth[..., None], [22, 64, 98], [121, 98, 62])
    image_path = directory / "synthetic_frame.png"
    Image.fromarray((rgb + texture).astype(np.uint8)).save(image_path)

    # The toy graph emits a fixed transition, offset from the labelled shore.
    # Sending the image through Runtime exercises the shared serving code.
    water = np.broadcast_to(
        np.array([-3.0, -2.0, 1.0, 3.0], dtype=np.float32).reshape(4, 1), (4, 4)
    )
    logits = np.stack((np.zeros_like(water), water))[None, ...]
    graph = helper.make_graph(
        [helper.make_node("Constant", [], ["logits"], value=numpy_helper.from_array(logits))],
        "synthetic_shoreline",
        [helper.make_tensor_value_info("pixel_values", TensorProto.FLOAT, [1, 3, 512, 512])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 2, 4, 4])],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 18)], ir_version=9)
    onnx.checker.check_model(model)
    model_path = directory / "synthetic_shoreline.onnx"
    onnx.save_model(model, model_path)
    return OnnxSegmenter(model_path, conformal_qhat=None), image_path, truth


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--variant", choices=ONNX_VARIANTS, default="fp32")
    args = parser.parse_args()
    _, metrics = open_candidate(args.run_dir, variant=args.variant)
    if metrics is None:
        parser.error("a complete locked test report is required")
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(metrics.model_dump_json(indent=2) + "\n")
    print(f"Wrote grouped {args.variant} test metrics to {args.output}")


if __name__ == "__main__":
    main()
