"""Compare fixed water masks with a reviewed MaSTr1325 calibration cohort."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path
from typing import Any

import numpy as np

from backend.app.vision.preprocess import IMAGENET_MEAN, IMAGENET_STD
from hydroshield.data_contract import DataContract, resolve_dataset_path, validate_manifest_frame
from hydroshield.evaluation.evaluator import EvaluationAccumulator, target_boundary_summary
from hydroshield.evaluation.fixed_water_masks import FIXED_WATER_MASK_RULES, fixed_water_masks
from hydroshield.evaluation.vision_preview import read_warm_dossier
from hydroshield.manifest import read_manifest
from hydroshield.pipelines.train_segformer_mvp import ManifestSegmentationDataset, TrainSettings
from hydroshield.reviewed_bundle import sha256_file, verify_reviewed_bundle

def _check_sample_bytes(row: Any, manifest: Path) -> None:
    for file_key, digest_key in (
        ("file_path", "content_sha256"), ("mask_path", "mask_sha256"),
    ):
        path = resolve_dataset_path(row[file_key], manifest).resolve()
        if not path.is_relative_to(manifest.parent) or sha256_file(path) != row[digest_key]:
            raise ValueError(f"calibration sample bytes do not match the refreeze: {row['sample_id']}")


def _candidate_summary(
    run_dir: Path,
    *,
    bindings: dict[str, str],
    image_size: int,
    boundary_tolerance: int,
    sample_ids: list[str],
) -> dict[str, Any]:
    dossier = read_warm_dossier(run_dir)
    report_bytes = (run_dir / "training_report.json").read_bytes()
    if (
        sha256(report_bytes).hexdigest() != dossier.training_report.sha256
        or dossier.source_manifest.sha256 != bindings["manifest_sha256"]
        or dossier.training_config.sha256 != bindings["training_config_sha256"]
        or dossier.preprocessing_contract.image_size != image_size
    ):
        raise ValueError("candidate dossier does not match the calibration inputs")
    training = json.loads(report_bytes)
    evaluation = training["final_evaluation"]
    summary = evaluation["summary"]
    if (
        training.get("mode") != "warm_train"
        or training.get("data_contract_sha256") != bindings["data_contract_sha256"]
        or training.get("post_review_refreeze_receipt_sha256") != bindings["refreeze_receipt_sha256"]
        or training.get("test_role_status") != "sealed_during_training"
        or training.get("test_evaluation") is not None
        or summary["sample_count"] != len(sample_ids)
        or summary["boundary_tolerance_pixels"] != boundary_tolerance
        or [row["sample_id"] for row in evaluation["samples"]] != sample_ids
    ):
        raise ValueError("candidate evaluation does not match this reviewed calibration cohort")
    samples = evaluation["samples"]
    boundary_fields = {"valid_pixels", "target_boundary_pixels", "predicted_boundary_pixels", "boundary_f1"}
    target_boundary = (
        target_boundary_summary(samples) if all(boundary_fields <= row.keys() for row in samples)
        else None
    )
    return {
        "training_report_sha256": dossier.training_report.sha256,
        "base_checkpoint_revision": dossier.training_contract.checkpoint_revision,
        "lora_rank": training["lora_rank"],
        "summary": summary,
        "target_boundary": target_boundary,
    }


def compare_calibration(
    bundle: Path,
    contract_path: Path,
    training_config: Path,
    *,
    candidate_run: Path | None = None,
) -> dict[str, Any]:
    root = bundle.resolve()
    manifest = root / "manifest.csv"
    refreeze = verify_reviewed_bundle(root)
    bindings = {
        "manifest_sha256": refreeze.output_manifest_sha256,
        "refreeze_receipt_sha256": refreeze.receipt_sha256,
        "data_contract_sha256": sha256_file(contract_path),
        "training_config_sha256": sha256_file(training_config),
    }
    contract = DataContract.from_yaml(contract_path)
    settings = TrainSettings.from_yaml(training_config, "warm_training")
    frame = read_manifest(manifest)
    audit = validate_manifest_frame(frame, contract)
    if not audit.ok:
        raise ValueError(f"reviewed manifest metadata audit failed: {audit.to_dict()}")
    images = frame.loc[frame["modality"].eq("image")]
    calibration = images.loc[images["split"].eq("calibration")].reset_index(drop=True)
    if calibration.empty or set(images["dataset"]) != {"mastr1325"}:
        raise ValueError("expected a reviewed MaSTr1325 bundle with a non-empty calibration split")
    sample_ids = calibration["sample_id"].astype(str).tolist()
    candidate = None
    if candidate_run is not None:
        candidate = _candidate_summary(
            candidate_run, bindings=bindings, image_size=settings.image_size,
            boundary_tolerance=settings.boundary_tolerance, sample_ids=sample_ids,
        )
    dataset = ManifestSegmentationDataset(
        calibration, manifest, contract, image_size=settings.image_size, augment=False,
    )
    accumulators = {
        name: EvaluationAccumulator(boundary_tolerance=settings.boundary_tolerance)
        for name in FIXED_WATER_MASK_RULES
    }
    for index, row in calibration.iterrows():
        _check_sample_bytes(row, manifest)
        sample = dataset[index]
        _check_sample_bytes(row, manifest)
        truth = sample["labels"].numpy()
        pixels = sample["pixel_values"].numpy()
        rgb = np.rint(255 * (pixels * IMAGENET_STD[:, None, None] + IMAGENET_MEAN[:, None, None]))
        for name, mask in fixed_water_masks(rgb.transpose(1, 2, 0)):
            accumulators[name].add(str(row["sample_id"]), truth, mask)
    if (
        sha256_file(manifest) != bindings["manifest_sha256"]
        or sha256_file(contract_path) != bindings["data_contract_sha256"]
        or sha256_file(training_config) != bindings["training_config_sha256"]
    ):
        raise ValueError("calibration inputs changed during evaluation")
    baselines = {
        name: {
            "rule": FIXED_WATER_MASK_RULES[name],
            "summary": acc.summary(),
            "target_boundary": target_boundary_summary(acc.samples),
        }
        for name, acc in accumulators.items()
    }
    if candidate is not None:
        candidate_summary = candidate["summary"]
        candidate_pixels = candidate_summary["pooled"]["valid_pixels"]
        candidate_iou = candidate_summary["pooled"]["water_iou"]
        candidate_boundary = candidate_summary["macro"]["mean_boundary_f1"]
        candidate_target = candidate["target_boundary"]
        for result in baselines.values():
            summary = result["summary"]
            if summary["pooled"]["valid_pixels"] != candidate_pixels:
                raise ValueError("candidate valid-pixel count does not match calibration masks")
            baseline_iou = summary["pooled"]["water_iou"]
            baseline_boundary = summary["macro"]["mean_boundary_f1"]
            baseline_target = result["target_boundary"]
            target_boundary_delta = None
            if candidate_target is not None:
                if candidate_target["sample_ids"] != baseline_target["sample_ids"]:
                    raise ValueError("candidate reference boundary support does not match calibration masks")
                candidate_target_f1 = candidate_target["mean_boundary_f1"]
                baseline_target_f1 = baseline_target["mean_boundary_f1"]
                if candidate_target_f1 is not None and baseline_target_f1 is not None:
                    target_boundary_delta = candidate_target_f1 - baseline_target_f1
            result["candidate_minus_baseline"] = {
                "water_iou": (
                    candidate_iou - baseline_iou
                    if candidate_iou is not None and baseline_iou is not None else None
                ),
                "mean_boundary_f1": (
                    candidate_boundary - baseline_boundary
                    if candidate_boundary is not None and baseline_boundary is not None else None
                ),
                "mean_target_boundary_f1": target_boundary_delta,
            }
    return {
        "schema_version": 1,
        "dataset": "mastr1325",
        "split": "calibration",
        **bindings,
        "image_size": settings.image_size,
        "calibration_samples": len(calibration),
        "calibration_groups": int(calibration["group_id"].nunique()),
        "sample_ids": sample_ids,
        "baselines": baselines,
        "candidate": candidate,
        "claim_ceiling": refreeze.claim_ceiling,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--training-config", type=Path, required=True)
    parser.add_argument("--candidate-run", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    try:
        report = compare_calibration(
            args.bundle, args.contract, args.training_config, candidate_run=args.candidate_run,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    payload = json.dumps(report, indent=2, allow_nan=False) + "\n"
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main()
