"""Compare model-grid and native-grid scoring on a frozen calibration cohort."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import torch
from torch.nn import functional

from backend.app.vision import OnnxSegmenter
from backend.app.vision.preprocess import (
    IMAGENET_MEAN,
    IMAGENET_STD,
    SpatialTransform,
    decode_bgr_image,
    letterbox_mask,
    preprocess_bgr_image,
    restore_probability_map,
)
from hydroshield.data_contract import DataContract, resolve_dataset_path, validate_manifest_frame
from hydroshield.evaluation.evaluator import EvaluationAccumulator
from hydroshield.evaluation.onnx_parity import ONNX_VARIANTS, OnnxVariant
from hydroshield.evaluation.vision_preview import (
    read_warm_dossier,
    segmenter_for_artifact,
    verified_onnx_artifacts,
)
from hydroshield.manifest import (
    load_binary_mask,
    manifest_asset_scope_issues,
    read_manifest,
    read_verified_manifest_file,
)
from hydroshield.pipelines.train_segformer_mvp import TrainSettings
from hydroshield.reviewed_bundle import sha256_file, verify_reviewed_bundle
from hydroshield.training_artifacts import read_verified_training_artifact


GRID_DESCRIPTIONS = {
    "model_grid": ("padded model canvas", "bilinear logits then softmax"),
    "native_from_model_grid": ("native camera image", "restore model-grid probabilities"),
    "native_serving": ("native camera image", "softmax then serving probability restoration"),
}


def paired_probabilities(
    logits: np.ndarray, transform: SpatialTransform, segmenter: OnnxSegmenter,
) -> dict[str, np.ndarray]:
    """Project one raw output through the training and serving postprocessing."""
    if (
        logits.ndim != 4
        or logits.shape[:2] != (1, 2)
        or not logits.size
        or not np.isfinite(logits).all()
    ):
        raise ValueError("calibration requires finite binary logits shaped [1, 2, H, W]")
    canvas = transform.target_size
    # Match evaluate_model, which resizes logits before converting to probabilities.
    resized = functional.interpolate(
        torch.from_numpy(logits), size=(canvas, canvas), mode="bilinear", align_corners=False,
    )
    model_probability = torch.softmax(resized, dim=1)[0, segmenter.water_class_index].numpy()
    return {
        "model_grid": model_probability,
        "native_from_model_grid": restore_probability_map(model_probability, transform),
        "native_serving": segmenter.restore_water_probability(logits, transform),
    }


def evaluate_calibration_geometry(
    run_dir: Path,
    manifest_path: Path,
    contract_path: Path,
    config_path: Path,
    *,
    variant: OnnxVariant = "fp32",
) -> dict[str, Any]:
    """Score only calibration pairs using a parity-verified frozen graph."""
    import onnxruntime as ort

    dossier_path = run_dir / "artifact_manifest.json"
    dossier_sha256 = sha256_file(dossier_path)
    dossier = read_warm_dossier(run_dir)
    artifacts = {item.artifact_id: item for item in dossier.artifacts}
    report_entry = artifacts.get("training_report")
    if report_entry is None or report_entry.sha256 != dossier.training_report.sha256:
        raise ValueError("candidate dossier does not bind the training report")
    training_report = json.loads(read_verified_training_artifact(run_dir, report_entry))
    contract_sha256 = training_report.get("data_contract_sha256")
    if not isinstance(contract_sha256, str):
        raise ValueError("training report does not bind the data contract")
    config_bytes = read_verified_manifest_file(config_path, dossier.training_config.sha256)
    contract_bytes = read_verified_manifest_file(contract_path, contract_sha256)
    with TemporaryDirectory(prefix="hydroshield-calibration-geometry-") as directory:
        config_snapshot = Path(directory) / "training.yaml"
        contract_snapshot = Path(directory) / "contract.yaml"
        config_snapshot.write_bytes(config_bytes)
        contract_snapshot.write_bytes(contract_bytes)
        settings = TrainSettings.from_yaml(config_snapshot, "warm_training")
        contract = DataContract.from_yaml(contract_snapshot)
    frame = read_manifest(BytesIO(
        read_verified_manifest_file(manifest_path, dossier.source_manifest.sha256)
    ))
    audit = validate_manifest_frame(frame, contract)
    if not audit.ok:
        raise ValueError(f"calibration manifest metadata failed: {audit.to_dict()}")
    scope_issues = manifest_asset_scope_issues(frame, manifest_path, asset_splits={"calibration"})
    if scope_issues:
        raise ValueError(f"calibration asset scope check failed: {scope_issues[0].message}")
    calibration = frame.loc[frame["modality"].eq("image") & frame["split"].eq("calibration")]
    if calibration.empty:
        raise ValueError("candidate manifest has no calibration images")
    refreeze_sha256 = None
    if "mastr1325" in set(calibration["dataset"]):
        refreeze = verify_reviewed_bundle(manifest_path.parent)
        if (
            refreeze.output_manifest_sha256 != dossier.source_manifest.sha256
            or refreeze.receipt_sha256 != training_report.get("post_review_refreeze_receipt_sha256")
        ):
            raise ValueError("reviewed bundle differs from the candidate training inputs")
        refreeze_sha256 = refreeze.receipt_sha256

    verified, parity_sha256 = verified_onnx_artifacts(run_dir, dossier)
    if variant not in verified:
        raise ValueError(f"requested ONNX variant did not pass verification: {variant}")
    model = verified[variant]
    segmenter = segmenter_for_artifact(run_dir, dossier, model)
    preprocessing = dossier.preprocessing_contract
    if (
        preprocessing.image_size != settings.image_size
        or tuple(preprocessing.onnx_output_names) != ("logits", "embedding")
        or not np.array_equal(np.asarray(preprocessing.image_mean, np.float32), IMAGENET_MEAN)
        or not np.array_equal(np.asarray(preprocessing.image_std, np.float32), IMAGENET_STD)
        or settings.boundary_tolerance < 0
    ):
        raise ValueError("candidate preprocessing differs from the supported calibration path")

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(
        read_verified_training_artifact(run_dir, model),
        sess_options=options, providers=["CPUExecutionProvider"],
    )
    accumulators = {
        name: EvaluationAccumulator(boundary_tolerance=settings.boundary_tolerance)
        for name in GRID_DESCRIPTIONS
    }
    frame_geometry = []
    disagree_pixels = valid_native_pixels = 0
    for row in calibration.itertuples(index=False):
        mapping = contract.mask_mappings.get(row.dataset)
        if mapping is None or mapping.output_ignore_value != preprocessing.mask_ignore_value:
            raise ValueError(f"unsupported calibration mask mapping: {row.dataset}")
        image_bytes = read_verified_manifest_file(
            resolve_dataset_path(row.file_path, manifest_path), row.content_sha256,
        )
        mask_bytes = read_verified_manifest_file(
            resolve_dataset_path(row.mask_path, manifest_path), row.mask_sha256,
        )
        prepared = preprocess_bgr_image(decode_bgr_image(image_bytes), segmenter.preprocess_config)
        native_truth = load_binary_mask(BytesIO(mask_bytes), mapping)
        grid_truth = letterbox_mask(native_truth, prepared.transform)
        (logits,) = session.run(["logits"], {preprocessing.onnx_input_name: prepared.tensor})
        probabilities = paired_probabilities(logits, prepared.transform, segmenter)
        predictions = {
            name: (probability >= segmenter.mask_threshold).astype(np.uint8)
            for name, probability in probabilities.items()
        }
        for name, accumulator in accumulators.items():
            accumulator.add(
                row.sample_id,
                grid_truth if name == "model_grid" else native_truth,
                predictions[name],
                water_probability=probabilities[name],
                metadata={"group_id": row.group_id},
            )
        valid_native = native_truth != preprocessing.mask_ignore_value
        changed = int(np.count_nonzero(valid_native & (
            predictions["native_from_model_grid"] != predictions["native_serving"]
        )))
        valid_count = int(np.count_nonzero(valid_native))
        disagree_pixels += changed
        valid_native_pixels += valid_count
        frame_geometry.append({
            "sample_id": row.sample_id,
            "transform": asdict(prepared.transform),
            "native_postprocess_disagree_pixels": changed,
            "native_valid_pixels": valid_count,
        })

    bindings = (
        (dossier_path, dossier_sha256),
        (manifest_path, dossier.source_manifest.sha256),
        (config_path, dossier.training_config.sha256),
        (contract_path, contract_sha256),
        (run_dir / report_entry.relative_path, report_entry.sha256),
        (run_dir / "onnx_verification/report.json", parity_sha256),
        (run_dir / model.relative_path, model.sha256),
    )
    if any(sha256_file(path) != digest for path, digest in bindings):
        raise ValueError("calibration inputs changed during evaluation")
    return {
        "schema_version": 1,
        "split": "calibration",
        "scope": "read-only scoring geometry diagnostic",
        "claim_ceiling": dossier.claim_ceiling,
        "release_permitted": False,
        "manifest_sha256": dossier.source_manifest.sha256,
        "training_config_sha256": dossier.training_config.sha256,
        "data_contract_sha256": contract_sha256,
        "post_review_refreeze_receipt_sha256": refreeze_sha256,
        "training_report_sha256": report_entry.sha256,
        "artifact_manifest_sha256": dossier_sha256,
        "onnx_verification_sha256": parity_sha256,
        "onnx_variant": variant,
        "onnx_sha256": model.sha256,
        "onnxruntime_version": ort.__version__,
        "calibration_samples": len(calibration),
        "calibration_groups": int(calibration["group_id"].nunique()),
        "mask_threshold": segmenter.mask_threshold,
        "boundary_tolerance_pixels": settings.boundary_tolerance,
        "frame_geometry": frame_geometry,
        "native_postprocess_disagreement": {
            "different_valid_pixels": disagree_pixels,
            "valid_pixels": valid_native_pixels,
            "fraction": disagree_pixels / valid_native_pixels if valid_native_pixels else None,
        },
        "grids": {
            name: {
                "pixel_grid": GRID_DESCRIPTIONS[name][0],
                "probability_projection": GRID_DESCRIPTIONS[name][1],
                **accumulator.to_dict(),
            }
            for name, accumulator in accumulators.items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--variant", choices=ONNX_VARIANTS, default="fp32")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    candidate = args.run_dir.resolve()
    bundle = args.manifest.parent.resolve()
    if output.is_relative_to(candidate) or (
        (bundle / "POST_REVIEW_REFREEZE.json").is_file() and output.is_relative_to(bundle)
    ):
        parser.error("output must be outside the candidate run and reviewed bundle")
    if args.output.exists():
        parser.error("output already exists")
    try:
        report = evaluate_calibration_geometry(
            args.run_dir, args.manifest, args.contract, args.config, variant=args.variant,
        )
        payload = json.dumps(report, indent=2, allow_nan=False) + "\n"
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(payload)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
