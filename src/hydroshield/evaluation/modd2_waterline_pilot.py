"""Freeze the MaSTr1325 flat-row comparator and score admitted MODD2 columns."""

from __future__ import annotations

import argparse
from io import BytesIO
import json
from math import floor, isfinite, sqrt
import re
from pathlib import Path
from statistics import fmean, median

import numpy as np

from hydroshield.data_contract import DataContract, resolve_dataset_path
from hydroshield.evaluation.waterline_columns import first_water_rows, waterline_counts
from hydroshield.manifest import load_binary_mask, read_manifest, read_verified_manifest_file
from hydroshield.reviewed_bundle import sha256_file, verify_reviewed_bundle


HEIGHT, WIDTH = 958, 1278
STUDY = "modd2-rectified-water-edge-pilot"
INPUTS = {"ASSET_TERMS.json", "CAPTURE_OVERLAP_AUDIT.json", "REFERENCE_COLUMNS.json", "columns.npz"}
SHA256 = re.compile(r"[0-9a-f]{64}")


def freeze_baseline(bundle: Path, data_contract: Path, run_dir: Path) -> dict:
    """Use only signed-refreeze calibration masks and a parity-verified ONNX."""
    from hydroshield.evaluation.vision_preview import read_warm_dossier, verified_onnx_artifacts

    bundle = bundle.resolve()
    refreeze = verify_reviewed_bundle(bundle)
    dossier = read_warm_dossier(run_dir)
    candidates, parity_sha = verified_onnx_artifacts(run_dir, dossier)
    if dossier.source_manifest.sha256 != refreeze.output_manifest_sha256:
        raise ValueError("trained candidate and reviewed calibration bundle differ")
    training_report = json.loads((run_dir / "training_report.json").read_bytes())
    contract_sha = sha256_file(data_contract)
    if training_report["data_contract_sha256"] != contract_sha:
        raise ValueError("calibration mapping differs from the training data contract")

    manifest = bundle / "manifest.csv"
    frame = read_manifest(manifest)
    calibration = frame.loc[frame["modality"].eq("image") & frame["split"].eq("calibration")]
    if calibration.empty or set(calibration["dataset"]) != {"mastr1325"}:
        raise ValueError("expected a reviewed MaSTr1325 calibration split")
    mapping = DataContract.from_yaml(data_contract).mask_mappings["mastr1325"]
    rows = {}
    for row in calibration.itertuples(index=False):
        mask_path = resolve_dataset_path(row.mask_path, manifest).resolve()
        if not mask_path.is_relative_to(bundle):
            raise ValueError(f"calibration mask escapes the reviewed bundle: {row.sample_id}")
        mask = load_binary_mask(BytesIO(read_verified_manifest_file(mask_path, row.mask_sha256)), mapping)
        water_rows = first_water_rows(mask)
        visible = water_rows[water_rows >= 0]
        rows[str(row.sample_id)] = float(np.median(visible) / mask.shape[0]) if visible.size else None
    eligible = [row for row in rows.values() if row is not None]
    if not eligible:
        raise ValueError("no calibration masks contain a visible water boundary")
    return {
        "schema_version": 1, "study_id": STUDY, "dataset": "mastr1325", "split": "calibration",
        "method": "median across frames of each native mask's median visible water row divided by height",
        "calibration_samples": len(rows), "supported_samples": len(eligible),
        "calibration_row_fractions": rows, "row_fraction": median(eligible),
        "onnx_sha256": candidates["fp32"].sha256, "verification_sha256": parity_sha,
        "bundle_manifest_sha256": refreeze.output_manifest_sha256,
        "refreeze_receipt_sha256": refreeze.receipt_sha256, "data_contract_sha256": contract_sha,
        "artifact_manifest_sha256": sha256_file(run_dir / "artifact_manifest.json"),
    }


def score_columns(
    inventory: dict, ids: list[str], reference: np.ndarray, prediction: np.ndarray, row_fraction: float,
) -> dict:
    pilot = inventory["pilot"]
    groups = pilot["selected_groups"]
    roster = [key for group in groups.values() for key in group["pair_ids"]]
    if (
        inventory["study_id"] != STUDY or len(groups) != 5 or len(roster) != 60
        or any(len(group["pair_ids"]) != 12 for group in groups.values())
        or len(set(roster)) != len(roster) or len(ids) != len(roster) or set(ids) != set(roster)
    ):
        raise ValueError("column evidence must include the exact frozen 60-frame MODD2 selection")
    if reference.shape != (len(roster), WIDTH) or prediction.shape != reference.shape:
        raise ValueError("expected native-width rectified MODD2 column arrays")
    if not isfinite(row_fraction) or not 0 <= row_fraction < 1:
        raise ValueError("invalid frozen MaSTr1325 calibration row")
    positions = {key: index for index, key in enumerate(ids)}
    baseline_row = min(floor(row_fraction * HEIGHT + 0.5), HEIGHT - 1)
    results = {}
    for name, group in groups.items():
        indexes = [positions[key] for key in group["pair_ids"]]
        truth = reference[indexes]
        columns, found, err = waterline_counts(truth, prediction[indexes], height=HEIGHT)
        if not columns:
            raise ValueError(f"no eligible reference columns: {name}")
        _, _, baseline_err = waterline_counts(truth, np.full(truth.shape, baseline_row), height=HEIGHT)
        results[name] = {
            "frames": len(indexes), "frames_with_reference": int((truth >= 0).any(axis=1).sum()),
            "reference_columns": columns, "predicted_columns": found, "coverage": found / columns,
            "candidate_rmse": sqrt(err / columns), "flat_row_rmse": sqrt(baseline_err / columns),
        }
    candidate = fmean(group["candidate_rmse"] for group in results.values())
    flat = fmean(group["flat_row_rmse"] for group in results.values())
    improvement = (flat - candidate) / flat if flat > 0 else None
    improved_groups = sum(group["candidate_rmse"] < group["flat_row_rmse"] for group in results.values())
    criteria = pilot["advance_to_broader_offline_camera_evaluation"]
    passes = (
        len(results) == criteria["required_group_count"] and improvement is not None
        and candidate <= flat * (1 - criteria["minimum_mean_relative_error_reduction"])
        and improved_groups >= criteria["minimum_improved_groups"]
        and all(group["coverage"] >= criteria["minimum_prediction_coverage_each_group"] for group in results.values())
    )
    return {
        "native_image_height": HEIGHT, "native_image_width": WIDTH, "flat_row": baseline_row,
        "group_scores": results, "mean_candidate_rmse": candidate, "mean_flat_row_rmse": flat,
        "relative_rmse_reduction": improvement, "improved_groups": improved_groups,
        "decision": "ADVANCE_TO_BROADER_OFFLINE_CAMERA_EVALUATION" if passes else "HOLD_ADVANCEMENT",
    }


def evaluate(snapshot: Path, inventory_path: Path, baseline_path: Path) -> dict:
    """Read a reviewed input packet before opening its normalized column arrays."""
    authority = snapshot / "MODD2_ADMISSION.v1.json"
    admission = json.loads(authority.read_bytes())
    inventory = json.loads(inventory_path.read_bytes())
    baseline = json.loads(baseline_path.read_bytes())
    reviewer = admission.get("reviewer")
    if (
        admission.get("status") != "APPROVED_FOR_OFFLINE_RESEARCH"
        or admission.get("schema_version") != 1
        or not isinstance(reviewer, str) or not reviewer.strip()
        or admission.get("inventory_sha256") != sha256_file(inventory_path)
        or admission.get("baseline_sha256") != sha256_file(baseline_path)
        or admission.get("onnx_sha256") != baseline["onnx_sha256"]
        or baseline.get("study_id") != STUDY or baseline.get("dataset") != "mastr1325"
        or baseline.get("split") != "calibration" or baseline.get("supported_samples", 0) < 1
        or set(admission.get("files", {})) != INPUTS
    ):
        raise ValueError("MODD2 source, calibration and candidate admission is required")
    for name, expected in admission["files"].items():
        if sha256_file(snapshot / name) != expected:
            raise ValueError(f"input bytes differ from admitted MODD2 evidence: {name}")
    terms = json.loads((snapshot / "ASSET_TERMS.json").read_bytes())
    overlap = json.loads((snapshot / "CAPTURE_OVERLAP_AUDIT.json").read_bytes())
    reference = json.loads((snapshot / "REFERENCE_COLUMNS.json").read_bytes())
    pairs = {key for group in inventory["pilot"]["selected_groups"].values() for key in group["pair_ids"]}
    asset_hashes = reference["asset_hashes_by_pair"]
    if (
        terms.get("status") != "APPROVED_FOR_OFFLINE_RESEARCH"
        or terms.get("source_repository_commit") != inventory["source_repository_commit"]
        or overlap.get("status") != "CLEARED"
        or overlap.get("mastr_manifest_sha256") != baseline["bundle_manifest_sha256"]
        or set(overlap.get("checked_pair_ids", ())) != pairs
        or reference.get("columns_sha256") != admission["files"]["columns.npz"]
        or set(asset_hashes) != pairs
        or any(
            set(assets) != {"image_sha256", "annotation_sha256"}
            or any(not isinstance(digest, str) or not SHA256.fullmatch(digest) for digest in assets.values())
            for assets in asset_hashes.values()
        )
    ):
        raise ValueError("asset terms, overlap or original image and annotation lineage are incomplete")
    columns_path = snapshot / "columns.npz"
    with np.load(columns_path, allow_pickle=False) as data:
        if set(data.files) != {"pair_ids", "reference_rows", "prediction_rows"} or data["pair_ids"].ndim != 1:
            raise ValueError("expected pair IDs and aligned reference and prediction columns")
        scores = score_columns(
            inventory, data["pair_ids"].tolist(), data["reference_rows"],
            data["prediction_rows"], baseline["row_fraction"],
        )
    return {
        "schema_version": 1, "study_id": STUDY, "claim_scope": "same-gulf offline camera transfer",
        "admission_sha256": sha256_file(authority), "column_receipt_sha256": sha256_file(columns_path),
        "baseline_sha256": sha256_file(baseline_path), "inventory_sha256": sha256_file(inventory_path),
        "onnx_sha256": baseline["onnx_sha256"], **scores,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    freeze = modes.add_parser("freeze-baseline")
    score = modes.add_parser("score")
    for command, options in (
        (freeze, ("bundle", "contract", "run-dir", "output")),
        (score, ("snapshot", "inventory", "baseline", "output")),
    ):
        for option in options:
            command.add_argument(f"--{option}", type=Path, required=True)
    args = parser.parse_args()
    result = (
        freeze_baseline(args.bundle, args.contract, args.run_dir) if args.mode == "freeze-baseline"
        else evaluate(args.snapshot, args.inventory, args.baseline)
    )
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
