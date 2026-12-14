from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image
import pytest

from hydroshield.evaluation import train_mask_geometry


CONTRACT = Path("configs/data_contract.yaml")


@pytest.fixture
def manifest_and_train_mask(tmp_path):
    mask = np.full((6, 8), 2, dtype=np.uint8)
    mask[:, 1] = 1
    mask[:, 4:] = 1
    mask[0, 0] = 4
    mask[0, 7] = 255
    train_mask = tmp_path / "train-mask.png"
    Image.fromarray(mask).save(train_mask)
    train_sha256 = sha256(train_mask.read_bytes()).hexdigest()
    rows = []
    for split in ("train", "calibration", "test"):
        rows.append({
            "sample_id": split,
            "manifest_version": "1",
            "modality": "image",
            "dataset": "mastr1325",
            "source_revision": "synthetic-geometry",
            "license_id": "test-only",
            "authorization_status": "synthetic_fixture",
            "site_id": f"site-{split}",
            "camera_id": f"camera-{split}",
            "sequence_id": f"sequence-{split}",
            "group_id": f"geometry-{split}",
            "condition_tags": "fixture",
            "file_path": f"{split}-image.png",
            "content_sha256": sha256(f"{split}-unused-rgb".encode()).hexdigest(),
            "mask_path": f"{split}-mask.png",
            "mask_sha256": (
                train_sha256 if split == "train" else sha256(f"{split}-unused-mask".encode()).hexdigest()
            ),
            "label_provenance": "generated labels",
            "quality_status": "accepted",
            "split": split,
            "split_rationale": "fixture geometry roles",
        })
    manifest = tmp_path / "manifest.csv"
    pd.DataFrame(rows).to_csv(manifest, index=False)
    return manifest, train_mask


@pytest.mark.parametrize("image_size", [8, 4])
def test_geometry_reads_only_the_training_mask(
    manifest_and_train_mask, monkeypatch, image_size,
):
    manifest, train_mask = manifest_and_train_mask
    expected = sha256(manifest.read_bytes()).hexdigest()
    verified_read = train_mask_geometry.read_verified_manifest_file
    observed = []

    def read_selected(path, digest):
        observed.append(path)
        return verified_read(path, digest)

    monkeypatch.setattr(train_mask_geometry, "read_verified_manifest_file", read_selected)
    report = train_mask_geometry.audit_training_masks(
        manifest, CONTRACT, expected_manifest_sha256=expected, image_size=image_size,
    )

    assert observed == [manifest, train_mask]
    assert report["mask_reads_by_split"] == {"train": 1, "calibration": 0, "test": 0}
    assert report["rgb_image_reads"] == 0
    assert report["training_permitted"] is False
    assert report["evidence_class"] == "synthetic_fixture"
    assert report["samples"][0]["native_width_height"] == [8, 6]
    summary = report["summary"]
    assert summary == report["groups"]["geometry-train"]
    assert summary["native_valid_pixels"] == 46
    if image_size == 8:
        assert summary["changed_native_valid_pixels"] == 0
        assert summary["native_boundary_f1_mean"] == 1.0
        assert summary["native_ignore_restored_as_valid"] == 0
    else:
        assert summary["changed_native_valid_pixels"] > 0
        assert summary["native_water_lost"] > 0


def test_geometry_rejects_a_training_mask_shared_with_a_held_role(
    manifest_and_train_mask, monkeypatch,
):
    manifest, train_mask = manifest_and_train_mask
    (train_mask.parent / "calibration-mask.png").hardlink_to(train_mask)
    expected = sha256(manifest.read_bytes()).hexdigest()
    verified_read = train_mask_geometry.read_verified_manifest_file

    def read_manifest_without_assets(path, digest):
        assert path == manifest
        return verified_read(path, digest)

    monkeypatch.setattr(
        train_mask_geometry, "read_verified_manifest_file", read_manifest_without_assets,
    )
    with pytest.raises(ValueError, match="share a physical file"):
        train_mask_geometry.audit_training_masks(
            manifest, CONTRACT, expected_manifest_sha256=expected,
        )


@pytest.mark.parametrize(
    ("truth", "expected"),
    [
        ([[0, 255, 1]] * 4, "water_and_background_separated_by_ignored_pixels"),
        ([[1, 255, 1]] * 4, "valid_water_only"),
        ([[0, 255, 0]] * 4, "valid_background_only"),
        ([[255, 255, 255]] * 4, "all_pixels_ignored"),
        (
            [[0, 1, 1], [255, 255, 255], [255, 255, 255], [255, 255, 255]],
            "valid_transitions_only_on_excluded_image_border",
        ),
    ],
)
def test_undefined_boundary_geometry_reports_the_scored_label_support(truth, expected):
    result = train_mask_geometry._measure_mask(
        np.asarray(truth, dtype=np.uint8), image_size=4, ignore_value=255, tolerance=3,
    )
    assert result["native_boundary_f1"] is None
    assert result["native_boundary_undefined_reason"] == expected
    assert train_mask_geometry._summarize([result])["native_boundary_f1_undefined_reasons"] == {
        expected: 1,
    }
