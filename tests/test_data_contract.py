from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from hydroshield.data_contract import DataContract, MaskMapping, validate_manifest_frame
from hydroshield.manifest import (
    build_image_manifest,
    build_manifest_from_index,
    load_binary_mask,
    map_mask,
)

DIGEST = "a" * 64


def valid_frame() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "sample_id": "mastr:0001",
                "manifest_version": "1",
                "modality": "image",
                "dataset": "mastr1325",
                "source_revision": "official-release",
                "license_id": "dataset-license-reviewed",
                "authorization_status": "public_data",
                "site_id": "koper",
                "camera_id": "usv-camera",
                "sequence_id": "sequence-01",
                "group_id": "sequence-01",
                "condition_tags": "daylight",
                "calibration_scale": "",
                "file_path": "images/0001.jpg",
                "mask_path": "masks/0001.png",
                "content_sha256": DIGEST,
                "mask_sha256": DIGEST,
                "label_provenance": "publisher_annotation",
                "quality_status": "accepted",
                "split": "train",
                "split_rationale": "sequence_reserved_for_train",
            }
        ]
    )


def test_valid_image_manifest_passes_schema_check() -> None:
    report = validate_manifest_frame(valid_frame(), DataContract(version=1))
    assert report.ok
    assert report.checked_rows == 1


def test_repository_contract_config_loads_declared_public_mappings() -> None:
    root = Path(__file__).parents[1]
    contract = DataContract.from_yaml(root / "configs" / "data_contract.yaml")
    assert {"mastr1325", "floodnet", "binary"} <= set(contract.mask_mappings)
    assert contract.mask_mappings["mastr1325"].water_values == (1,)


def test_missing_condition_tags_warns_without_inventing_metadata() -> None:
    frame = valid_frame()
    frame.loc[0, "condition_tags"] = ""
    report = validate_manifest_frame(frame, DataContract(version=1))
    assert report.ok
    assert [issue.code for issue in report.warnings] == ["missing_condition_tags"]


def test_missing_license_is_an_error() -> None:
    frame = valid_frame()
    frame.loc[0, "license_id"] = ""
    report = validate_manifest_frame(frame, DataContract(version=1))
    assert not report.ok
    assert "missing_license_id" in {issue.code for issue in report.errors}


def test_mask_mapping_produces_only_binary_and_ignore_values() -> None:
    mapping = MaskMapping(
        background_values=(0, 2),
        water_values=(1,),
        ignore_values=(4,),
    )
    source = np.asarray([[0, 1], [2, 4]], dtype=np.uint8)
    mapped = map_mask(source, mapping)
    np.testing.assert_array_equal(mapped, [[0, 1], [0, 255]])


def test_unknown_mask_label_fails_closed() -> None:
    mapping = MaskMapping(background_values=(0,), water_values=(1,))
    with pytest.raises(ValueError, match="unmapped values"):
        map_mask(np.asarray([[0, 9]], dtype=np.uint8), mapping)


def test_overlapping_mask_mapping_is_rejected() -> None:
    with pytest.raises(ValueError, match="must not overlap"):
        MaskMapping(background_values=(0, 1), water_values=(1,))


def test_tabular_rows_can_share_a_file_with_unique_record_locators() -> None:
    base = {
        "modality": "tabular",
        "manifest_version": "1",
        "dataset": "gauge-export",
        "source_revision": "export-v1",
        "license_id": "utility-permission",
        "authorization_status": "permissioned_target",
        "site_id": "site-a",
        "group_id": "site-a-2026-11",
        "condition_tags": "",
        "file_path": "telemetry.csv",
        "content_sha256": DIGEST,
        "label_provenance": "utility_historian_export",
        "quality_status": "accepted",
        "split": "train",
        "split_rationale": "facility_then_time_block",
    }
    frame = pd.DataFrame(
        [
            {**base, "sample_id": "row-1", "record_locator": "1"},
            {**base, "sample_id": "row-2", "record_locator": "2"},
        ]
    )
    report = validate_manifest_frame(frame, DataContract(version=1))
    assert report.ok


def test_rgb_mask_requires_declared_color_conversion(tmp_path: Path) -> None:
    path = tmp_path / "rgb-mask.png"
    Image.new("RGB", (2, 2), (0, 0, 255)).save(path)
    mapping = MaskMapping(background_values=(0,), water_values=(1,))
    with pytest.raises(ValueError, match="declared color map"):
        load_binary_mask(path, mapping)


def test_manifest_builder_emits_resolvable_paths_for_sibling_output_dirs(
    tmp_path: Path,
) -> None:
    dataset_root = tmp_path / "input" / "dataset"
    image_path = dataset_root / "images" / "one.jpg"
    mask_path = dataset_root / "masks" / "one.png"
    image_path.parent.mkdir(parents=True)
    mask_path.parent.mkdir(parents=True)
    Image.new("RGB", (2, 2)).save(image_path)
    Image.new("L", (2, 2)).save(mask_path)
    frame = build_image_manifest(
        [(image_path, mask_path)],
        root=dataset_root,
        dataset="binary",
        source_revision="fixture-v1",
        license_id="test-only",
        site_id="site",
        camera_id="camera",
        sequence_id="sequence",
        group_id="sequence",
        split="train",
        authorization_status="synthetic_fixture",
        label_provenance="synthetic_test_mask",
        split_rationale="fixture_group_reserved_for_train",
    )
    assert Path(frame.loc[0, "file_path"]).is_file()
    assert Path(frame.loc[0, "mask_path"]).is_file()
    assert len(frame.loc[0, "content_sha256"]) == 64


def test_indexed_manifest_builder_emits_portable_paths_and_preserves_groups(
    tmp_path: Path,
) -> None:
    image_path = tmp_path / "images" / "sequence-01" / "one.jpg"
    mask_path = tmp_path / "masks" / "sequence-01" / "one.png"
    image_path.parent.mkdir(parents=True)
    mask_path.parent.mkdir(parents=True)
    Image.new("RGB", (4, 4), (10, 20, 30)).save(image_path)
    Image.new("L", (4, 4), 1).save(mask_path)
    index = pd.DataFrame(
        [
            {
                "sample_id": "publisher:one",
                "site_id": "site-01",
                "camera_id": "camera-01",
                "sequence_id": "sequence-01",
                "group_id": "sequence-01",
                "event_id": " event-01 ",
                "condition_tags": "daylight",
                "file_path": "images/sequence-01/one.jpg",
                "mask_path": "masks/sequence-01/one.png",
                "label_provenance": "publisher_annotation",
                "quality_status": "accepted",
                "split": "test",
                "split_rationale": "sequence_reserved_before_training",
            }
        ]
    )
    frame = build_manifest_from_index(
        index,
        bundle_root=tmp_path,
        receipt={
            "dataset": "binary",
            "source_revision": "release-1",
            "license_id": "reviewed-license",
            "authorization_status": "public_data",
        },
    )
    assert frame.loc[0, "file_path"] == "images/sequence-01/one.jpg"
    assert frame.loc[0, "mask_path"] == "masks/sequence-01/one.png"
    assert frame.loc[0, "group_id"] == "sequence-01"
    assert frame.loc[0, "event_id"] == "event-01"
    assert frame.loc[0, "split"] == "test"
    assert len(frame.loc[0, "content_sha256"]) == 64


def test_indexed_manifest_builder_rejects_absolute_data_paths(tmp_path: Path) -> None:
    image_path = tmp_path / "one.jpg"
    mask_path = tmp_path / "one.png"
    Image.new("RGB", (2, 2)).save(image_path)
    Image.new("L", (2, 2)).save(mask_path)
    index = pd.DataFrame(
        [
            {
                "sample_id": "one",
                "site_id": "site",
                "camera_id": "camera",
                "sequence_id": "sequence",
                "group_id": "sequence",
                "condition_tags": "fixture",
                "file_path": str(image_path),
                "mask_path": "one.png",
                "label_provenance": "synthetic_test_mask",
                "quality_status": "accepted",
                "split": "train",
                "split_rationale": "fixture",
            }
        ]
    )
    with pytest.raises(ValueError, match="bundle-relative paths"):
        build_manifest_from_index(
            index,
            bundle_root=tmp_path,
            receipt={
                "dataset": "binary",
                "source_revision": "fixture-v1",
                "license_id": "test-only",
                "authorization_status": "synthetic_fixture",
            },
        )
