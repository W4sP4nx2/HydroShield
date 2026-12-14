"""Evaluate one frozen SegFormer candidate against its sealed test role."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import pandas as pd

from backend.app.vision import OnnxSegmenter
from hydroshield.data_contract import DataContract, resolve_dataset_path, validate_manifest_frame
from hydroshield.device import choose_device
from hydroshield.evaluation.evaluator import EvaluationAccumulator
from hydroshield.evaluation.fixed_water_masks import FIXED_WATER_MASK_RULES, fixed_water_masks
from hydroshield.evaluation.metrics import metrics_from_counts
from hydroshield.evaluation.vision_preview import (
    read_warm_dossier,
    segmenter_for_artifact,
    verified_onnx_artifacts,
)
from hydroshield.manifest import (
    audit_manifest_frame,
    load_binary_mask,
    read_manifest,
    read_verified_manifest_file,
)
from hydroshield.pipelines.train_segformer_mvp import (
    TrainSettings,
    _make_loader,
    _sha256,
    evaluate_model,
)
from hydroshield.pipelines.verify_segformer_export import (
    load_bound_segformer_checkpoint,
    verify_export,
)
from hydroshield.training_artifacts import read_verified_training_artifact


def _evaluate_onnx(
    segmenter: OnnxSegmenter, rows: pd.DataFrame, manifest_path: Path,
    contract: DataContract, *, boundary_tolerance: int,
    baselines: dict[str, EvaluationAccumulator] | None = None,
) -> dict[str, Any]:
    accumulator = EvaluationAccumulator(boundary_tolerance=boundary_tolerance)
    for row in rows.itertuples(index=False):
        image_path = resolve_dataset_path(row.file_path, manifest_path)
        mask_path = resolve_dataset_path(row.mask_path, manifest_path)
        image_bytes = read_verified_manifest_file(image_path, row.content_sha256)
        mask_bytes = read_verified_manifest_file(mask_path, row.mask_sha256)
        truth = load_binary_mask(BytesIO(mask_bytes), contract.mask_mappings[str(row.dataset)])
        frame = segmenter.inspect_frame_bytes(image_bytes)
        sample_id = str(row.sample_id)
        metadata = {"group_id": str(row.group_id)}
        accumulator.add(
            sample_id, truth, frame.water_mask, water_probability=frame.water_probability_map,
            metadata=metadata,
        )
        if baselines is not None:
            for name, prediction in fixed_water_masks(frame.image_bgr[..., ::-1]):
                baselines[name].add(sample_id, truth, prediction, metadata=metadata)
    return accumulator.to_dict()


def _baseline_deltas(
    candidate: dict[str, Any], baseline: dict[str, Any],
) -> dict[str, float | None]:
    if candidate["pooled"]["valid_pixels"] != baseline["pooled"]["valid_pixels"]:
        raise ValueError("fixed baseline pixel count differs from the held-out candidate")
    deltas = {}
    for section, metric in (("pooled", "water_iou"), ("macro", "mean_boundary_f1")):
        before, after = baseline[section][metric], candidate[section][metric]
        deltas[metric] = after - before if before is not None and after is not None else None
    return deltas


def evaluate_candidate(
    run_dir: Path,
    manifest_path: Path,
    contract_path: Path,
    config_path: Path,
    authorization_path: Path,
    *,
    device_name: str,
) -> Path:
    report = run_dir / "locked_test_report.json"
    if report.exists():
        raise FileExistsError(f"locked test attempt already exists: {report}")
    dossier_path = run_dir / "artifact_manifest.json"
    dossier = read_warm_dossier(run_dir)
    for name, path, expected in (
        ("manifest", manifest_path, dossier.source_manifest.sha256),
        ("training configuration", config_path, dossier.training_config.sha256),
        ("authorization", authorization_path, dossier.run_authorization.sha256),
    ):
        if _sha256(path) != expected:
            raise ValueError(f"{name} hash differs from the training dossier")
    artifacts = {artifact.artifact_id: artifact for artifact in dossier.artifacts}
    expected_paths = {
        "training_report": "training_report.json",
        "model_config": "checkpoint/config.json",
        "model_weights": "checkpoint/model.safetensors",
    }
    for key, expected_path in expected_paths.items():
        if key not in artifacts or artifacts[key].relative_path != expected_path:
            raise ValueError(f"training dossier does not bind {expected_path}")
    contract_sha256 = _sha256(contract_path)
    training_report = json.loads(read_verified_training_artifact(run_dir, artifacts["training_report"]))
    if training_report.get("data_contract_sha256") != contract_sha256:
        raise ValueError("data contract hash differs from the training report")
    if training_report.get("gate_checks", {}).get("finite_nonzero_gradients") is not True:
        raise ValueError("training report does not attest finite nonzero gradients")
    settings = TrainSettings.from_yaml(config_path, "warm_training")
    contract = DataContract.from_yaml(contract_path)
    frame = read_manifest(BytesIO(
        read_verified_manifest_file(manifest_path, dossier.source_manifest.sha256)
    ))
    metadata_audit = validate_manifest_frame(frame, contract)
    if not metadata_audit.ok:
        raise ValueError(f"locked test manifest audit failed: {metadata_audit.to_dict()}")
    test = frame.loc[frame["modality"].eq("image") & frame["split"].eq("test")]
    if test.empty or len(test) != training_report.get("test_samples"):
        raise ValueError("locked test sample count differs from the training report")
    onnx_models = {}
    onnx_binding = {}
    if "onnx_fp32" in artifacts:
        verification_path = run_dir / "onnx_verification/report.json"
        if not verification_path.exists():
            verify_export(run_dir, manifest_path)
        onnx_models, verification_sha256 = verified_onnx_artifacts(run_dir, dossier)
        onnx_binding = {
            "onnx_verification_sha256": verification_sha256,
            "onnx_models": {key: artifact.sha256 for key, artifact in onnx_models.items()},
        }
    device = choose_device(device_name)
    model = load_bound_segformer_checkpoint(run_dir, artifacts).to(device)
    # Reserve the single attempt and model identities before opening any test
    # image or mask. A failed asset audit consumes the attempt.
    record = {
        "schema_version": 1,
        "started_at_utc": datetime.now(UTC).isoformat(),
        "artifact_manifest_sha256": _sha256(dossier_path),
        "checkpoint_sha256": artifacts["model_weights"].sha256,
        "manifest_sha256": dossier.source_manifest.sha256,
        "data_contract_sha256": contract_sha256,
        "test_samples": len(test),
        "test_groups": int(test["group_id"].nunique()),
        "device": str(device),
        "claim_ceiling": dossier.claim_ceiling,
        "generalization_claim_allowed": training_report.get("generalization_claim_allowed") is True,
        **onnx_binding,
    }
    if onnx_models:
        record["onnx_baseline_protocol"] = {
            "image_grid": "original",
            "fixed_rules": FIXED_WATER_MASK_RULES,
            "boundary_tolerance_pixels": settings.boundary_tolerance,
        }
    with report.open("x", encoding="utf-8") as stream:
        json.dump({**record, "status": "STARTED"}, stream, indent=2)
        stream.write("\n")
    audit = audit_manifest_frame(frame, manifest_path, contract, check_duplicates=True)
    if not audit.ok:
        raise ValueError(f"locked test manifest audit failed: {audit.to_dict()}")
    loader = _make_loader(
        test, manifest_path, contract, settings, augment=False, shuffle=False,
        verify_sample_hashes=True,
    )
    evaluation = evaluate_model(
        model, loader, device, boundary_tolerance=settings.boundary_tolerance
    )
    pooled = evaluation["summary"]["pooled"]
    positives = pooled["true_positive"] + pooled["false_negative"]
    negatives = pooled["true_negative"] + pooled["false_positive"]
    evaluation["summary"]["trivial_baselines"] = {
        "all_background": metrics_from_counts({
            "true_positive": 0, "true_negative": negatives, "false_positive": 0,
            "false_negative": positives, "valid_pixels": positives + negatives,
        }),
        "all_water": metrics_from_counts({
            "true_positive": positives, "true_negative": 0, "false_positive": negatives,
            "false_negative": 0, "valid_pixels": positives + negatives,
        }),
    }
    onnx_evaluations = {}
    baselines = {
        name: EvaluationAccumulator(boundary_tolerance=settings.boundary_tolerance)
        for name in FIXED_WATER_MASK_RULES
    } if onnx_models else {}
    for variant, artifact in onnx_models.items():
        segmenter = segmenter_for_artifact(run_dir, dossier, artifact)
        if _sha256(segmenter.model_path) != artifact.sha256:
            raise ValueError(f"{variant} model changed after the test reservation")
        onnx_evaluations[variant] = _evaluate_onnx(
            segmenter, test, manifest_path, contract,
            boundary_tolerance=settings.boundary_tolerance,
            baselines=baselines if variant == "fp32" else None,
        )
        if _sha256(segmenter.model_path) != artifact.sha256:
            raise ValueError(f"{variant} model changed during test evaluation")
        del segmenter
    for path, expected in (
        (manifest_path, record["manifest_sha256"]),
        (config_path, dossier.training_config.sha256),
        (contract_path, contract_sha256),
        (authorization_path, dossier.run_authorization.sha256),
        (dossier_path, record["artifact_manifest_sha256"]),
    ):
        if _sha256(path) != expected:
            raise ValueError(f"locked test input changed during evaluation: {path.name}")
    completed = {**record, "status": "COMPLETE", "evaluation": evaluation}
    if onnx_evaluations:
        completed["onnx_evaluations"] = onnx_evaluations
        completed["onnx_baselines"] = {
            name: baseline.to_dict() for name, baseline in baselines.items()
        }
        completed["onnx_baseline_deltas"] = {
            variant: {
                name: _baseline_deltas(candidate["summary"], baseline["summary"])
                for name, baseline in completed["onnx_baselines"].items()
            }
            for variant, candidate in onnx_evaluations.items()
        }
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=run_dir, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(
                completed,
                stream,
                indent=2,
                allow_nan=False,
            )
            stream.write("\n")
        temporary.replace(report)
    finally:
        temporary.unlink(missing_ok=True)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--authorization", type=Path, required=True)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    args = parser.parse_args()
    path = evaluate_candidate(
        args.run_dir,
        args.manifest,
        args.contract,
        args.config,
        args.authorization,
        device_name=args.device,
    )
    print(f"Wrote locked test diagnostics to {path}")


if __name__ == "__main__":
    main()
