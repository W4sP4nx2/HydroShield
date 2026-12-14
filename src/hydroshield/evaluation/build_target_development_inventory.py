"""Fingerprint every reviewed MaSTr frame used by a locked camera candidate."""

import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from PIL import Image

from backend.app.vision.preprocess import PreprocessConfig
from hydroshield.evaluation.camera_fingerprints import native_rgb_sha256, serving_rgb_sha256
from hydroshield.evaluation.evaluate_target_camera import DevelopmentFrame, DevelopmentInventory
from hydroshield.evaluation.onnx_parity import ONNX_VARIANTS, OnnxVariant
from hydroshield.evaluation.vision_preview import open_candidate, read_warm_dossier
from hydroshield.manifest import read_manifest, read_verified_manifest_file
from hydroshield.reviewed_bundle import sha256_file, verify_reviewed_bundle
from hydroshield.vision_target_sources import FrozenCalibration


INVENTORY_NAME = "development_inventory.json"
PROVENANCE_NAME = "development_inventory_provenance.json"
SOURCE_ROLES = {"train": "train", "calibration": "calibration", "test": "development"}
MISSING_IDS = {"", "not_available"}


def _fingerprint_frames(root: Path, rows: pd.DataFrame) -> tuple[DevelopmentFrame, ...]:
    frames = []
    for row in rows.itertuples(index=False):
        relative = Path(row.file_path)
        path = root / relative
        if (
            not relative.parts or relative.is_absolute() or relative.as_posix() != row.file_path
            or ".." in relative.parts or path.resolve(strict=True) != path
        ):
            raise ValueError("reviewed MaSTr image path must stay inside the bundle")
        data = read_verified_manifest_file(path, row.content_sha256)
        with Image.open(BytesIO(data)) as image:
            native_digest = native_rgb_sha256(image.convert("RGB"))
        event_id = getattr(row, "event_id", "")
        frames.append(DevelopmentFrame(
            role=SOURCE_ROLES[row.split],
            frame_sha256=row.content_sha256,
            native_rgb_sha256=native_digest,
            serving_rgb_sha256=serving_rgb_sha256(data),
            event_id=event_id if event_id not in MISSING_IDS else None,
            capture_sequence_id=row.sequence_id if row.sequence_id not in MISSING_IDS else None,
            duplicate_group_id=f"mastr1325:{row.group_id}",
        ))
    return tuple(frames)


def _publish(output_dir: Path, inventory: bytes, provenance: dict) -> None:
    with TemporaryDirectory(prefix=".target-development-inventory-", dir=output_dir.parent) as directory:
        staged = Path(directory) / "reports"
        staged.mkdir()
        (staged / INVENTORY_NAME).write_bytes(inventory)
        (staged / PROVENANCE_NAME).write_text(
            json.dumps(provenance, indent=2, allow_nan=False) + "\n", encoding="utf-8",
        )
        output_dir.mkdir()
        try:
            staged.rename(output_dir)
        except OSError:
            output_dir.rmdir()
            raise


def build_development_inventory(
    run_dir: Path,
    reviewed_bundle: Path,
    calibration_path: Path,
    output_dir: Path,
    *,
    variant: OnnxVariant = "fp32",
) -> Path:
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError(f"development inventory directory already exists: {output_dir}")
    root = reviewed_bundle.resolve(strict=True)
    refreeze = verify_reviewed_bundle(root)
    dossier = read_warm_dossier(run_dir)
    segmenter, locked = open_candidate(run_dir, variant=variant)
    if locked is None or locked.evaluation_scope != "public_camera_grouped_onnx_test":
        raise ValueError("development inventory requires the selected ONNX's completed locked test")
    if not locked.source_manifest_sha256 == dossier.source_manifest.sha256 == refreeze.output_manifest_sha256:
        raise ValueError("selected ONNX, training run and refreeze bind different manifests")
    training_path = run_dir / "training_report.json"
    training = json.loads(read_verified_manifest_file(training_path, dossier.training_report.sha256))
    if (
        training.get("mode") != "warm_train"
        or training.get("test_role_status") != "sealed_during_training"
        or training.get("test_evaluation") is not None
        or training.get("manifest_sha256") != refreeze.output_manifest_sha256
        or training.get("post_review_refreeze_receipt_sha256") != refreeze.receipt_sha256
    ):
        raise ValueError("warm training report is not bound to this reviewed MaSTr refreeze")

    locked_path = run_dir / "locked_test_report.json"
    locked_report = json.loads(read_verified_manifest_file(locked_path, locked.locked_report_sha256))
    artifact_manifest_sha = locked_report["artifact_manifest_sha256"]
    parity_sha = locked_report["onnx_verification_sha256"]
    checked_paths = {
        segmenter.model_path: locked.model_sha256,
        training_path: dossier.training_report.sha256,
        locked_path: locked.locked_report_sha256,
        run_dir / "artifact_manifest.json": artifact_manifest_sha,
        run_dir / "onnx_verification/report.json": parity_sha,
        root / "manifest.csv": refreeze.output_manifest_sha256,
    }

    calibration_bytes = calibration_path.read_bytes()
    calibration = FrozenCalibration.model_validate_json(calibration_bytes)
    calibration_sha = sha256(calibration_bytes).hexdigest()
    checked_paths[calibration_path] = calibration_sha
    if calibration.mask_threshold != locked.mask_threshold:
        raise ValueError("serving calibration threshold differs from the locked ONNX threshold")
    if segmenter.image_size != PreprocessConfig().image_size:
        raise ValueError("locked ONNX preprocessing size differs from the serving profile")

    manifest = read_manifest(BytesIO(read_verified_manifest_file(
        root / "manifest.csv", refreeze.output_manifest_sha256,
    )))
    if (
        set(manifest["dataset"]) != {"mastr1325"}
        or set(manifest["modality"]) != {"image"}
        or set(manifest["quality_status"]) != {"accepted"}
        or set(manifest["authorization_status"]) != {"public_data"}
        or not manifest["sample_id"].is_unique
        or not manifest["content_sha256"].is_unique
        or not manifest["file_path"].is_unique
        or manifest[["sample_id", "group_id", "source_revision"]].eq("").any().any()
        or len(set(manifest["source_revision"])) != 1
    ):
        raise ValueError("reviewed manifest must contain unique accepted public MaSTr image rows")
    split_counts = dict(sorted(Counter(manifest["split"]).items()))
    if (
        set(split_counts) != set(SOURCE_ROLES)
        or split_counts != refreeze.split_counts
        or len(manifest) != refreeze.output_sample_count
        or split_counts != {
            "train": training.get("training_samples"),
            "calibration": training.get("validation_samples"),
            "test": training.get("test_samples"),
        }
    ):
        raise ValueError("reviewed manifest split counts disagree with refreeze or warm training")
    train = manifest[manifest["split"].eq("train")]
    trained_ids = training["training_sample_ids"]
    trained_groups = training["training_group_ids"]
    expected_train = dict(zip(train["sample_id"], train["group_id"], strict=True))
    if len(trained_ids) != len(expected_train):
        raise ValueError("warm training sample count disagrees with the reviewed train split")
    if dict(zip(trained_ids, trained_groups, strict=True)) != expected_train:
        raise ValueError("warm training sample IDs or groups disagree with the reviewed train split")
    evaluated_calibration = training["final_evaluation"]
    calibration_ids = manifest.loc[manifest["split"].eq("calibration"), "sample_id"].tolist()
    if (
        evaluated_calibration["summary"]["sample_count"] != len(calibration_ids)
        or [row["sample_id"] for row in evaluated_calibration["samples"]] != calibration_ids
    ):
        raise ValueError("warm run calibration sample IDs disagree with the reviewed calibration split")
    test = manifest[manifest["split"].eq("test")]
    expected_test = dict(zip(test["sample_id"], test["group_id"], strict=True))
    test_rows = locked_report["onnx_evaluations"][variant]["samples"]
    if (
        len(test_rows) != locked.test_samples
        or len(test_rows) != len(expected_test)
        or locked.test_groups != len(set(expected_test.values()))
        or {row["sample_id"]: row["group_id"] for row in test_rows} != expected_test
    ):
        raise ValueError("locked ONNX sample IDs or groups disagree with the reviewed test split")

    frames = _fingerprint_frames(root, manifest.sort_values("sample_id"))
    for path, digest in checked_paths.items():
        if sha256_file(path) != digest:
            raise ValueError(f"candidate input changed while building the development inventory: {path.name}")
    inventory = DevelopmentInventory(
        schema_version=2,
        evidence_class="vision_development_inventory",
        model_sha256=locked.model_sha256,
        calibration_sha256=calibration_sha,
        frames=frames,
    )
    inventory_bytes = (inventory.model_dump_json(indent=2) + "\n").encode()
    _publish(output_dir, inventory_bytes, {
        "schema_version": 1,
        "evidence_class": "reviewed_mastr_development_inventory_provenance",
        "onnx_variant": variant,
        "base_checkpoint": dossier.training_contract.checkpoint,
        "base_checkpoint_revision": dossier.training_contract.checkpoint_revision,
        "model_sha256": locked.model_sha256,
        "calibration_sha256": calibration_sha,
        "artifact_manifest_sha256": artifact_manifest_sha,
        "training_report_sha256": dossier.training_report.sha256,
        "locked_test_report_sha256": locked.locked_report_sha256,
        "onnx_verification_sha256": parity_sha,
        "pre_review_manifest_sha256": refreeze.source_manifest_sha256,
        "reviewed_manifest_sha256": refreeze.output_manifest_sha256,
        "post_review_refreeze_receipt_sha256": refreeze.receipt_sha256,
        "development_inventory_sha256": sha256(inventory_bytes).hexdigest(),
        "source_revision": manifest["source_revision"].iloc[0],
        "source_split_counts": split_counts,
        "inventory_role_counts": dict(sorted(Counter(frame.role for frame in frames).items())),
        "scope": (
            "Fingerprints cover every executable reviewed MaSTr image row. Public test rows count as "
            "development for target evaluation. Unavailable capture and event identifiers remain null. "
            "Source images excluded by review, other development datasets and foundation checkpoint "
            "training imagery are outside this inventory."
        ),
    })
    return output_dir / INVENTORY_NAME


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--reviewed-bundle", type=Path, required=True)
    parser.add_argument("--variant", choices=ONNX_VARIANTS, default="fp32")
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = build_development_inventory(
            args.run_dir, args.reviewed_bundle, args.calibration, args.output_dir, variant=args.variant,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(result)


if __name__ == "__main__":
    main()
