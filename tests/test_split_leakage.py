import hashlib
from pathlib import Path

import pandas as pd
import pytest
from PIL import Image

from hydroshield.data_contract import DataContract, MaskMapping, validate_manifest_frame
from hydroshield.manifest import (
    audit_manifest,
    audit_manifest_frame,
    manifest_asset_scope_issues,
)


def row(sample: str, image: str, mask: str, group: str, split: str) -> dict[str, str]:
    return {
        "sample_id": sample,
        "manifest_version": "1",
        "modality": "image",
        "dataset": "binary",
        "source_revision": "fixture-v1",
        "license_id": "test-only",
        "authorization_status": "synthetic_fixture",
        "site_id": "fixture-site",
        "camera_id": "fixture-camera",
        "sequence_id": group,
        "group_id": group,
        "condition_tags": "fixture",
        "file_path": image,
        "mask_path": mask,
        "content_sha256": "a" * 64,
        "mask_sha256": "b" * 64,
        "label_provenance": "synthetic_test_mask",
        "quality_status": "accepted",
        "split": split,
        "split_rationale": "fixture_group_split",
    }


def test_group_cannot_cross_splits() -> None:
    frame = pd.DataFrame(
        [
            row("one", "one.jpg", "one.png", "same-sequence", "train"),
            row("two", "two.jpg", "two.png", "same-sequence", "test"),
        ]
    )
    report = validate_manifest_frame(frame, DataContract(version=1))
    assert not report.ok
    assert "group_split_leakage" in {issue.code for issue in report.errors}


@pytest.mark.parametrize(
    ("second_scope", "split", "expected_error"),
    [
        ({}, "calibration", "target_capture_split_leakage"),
        (
            {"camera_id": "camera-two", "event_id": "flood-01"},
            "test",
            "target_event_split_leakage",
        ),
        ({"site_id": "other-site", "event_id": "flood-01"}, "test", None),
        ({}, "train", None),
        ({"quality_status": "quarantined"}, "excluded", None),
    ],
)
def test_target_dependency_checks_use_capture_and_event_identity(
    second_scope: dict[str, str], split: str, expected_error: str | None
) -> None:
    first = row("one", "one.jpg", "one.png", "group-one", "train")
    second = row("two", "two.jpg", "two.png", "group-two", split)
    for item in (first, second):
        item.update(authorization_status="permissioned_target", sequence_id="sequence-01")
    first["event_id"] = "flood-01"
    second.update(second_scope)

    report = validate_manifest_frame(pd.DataFrame([first, second]), DataContract(version=1))

    assert [issue.code for issue in report.errors] == ([expected_error] if expected_error else [])
    if expected_error:
        assert report.errors[0].rows == (0, 1)


def test_byte_identical_frames_cannot_cross_splits(tmp_path: Path) -> None:
    image_one = tmp_path / "one.jpg"
    image_two = tmp_path / "two.jpg"
    mask_one = tmp_path / "one.png"
    mask_two = tmp_path / "two.png"
    image = Image.new("RGB", (16, 16), (40, 80, 120))
    image.save(image_one)
    image_two.write_bytes(image_one.read_bytes())
    Image.new("L", (16, 16), 1).save(mask_one)
    Image.new("L", (16, 16), 1).save(mask_two)
    manifest = tmp_path / "manifest.csv"
    image_digest = hashlib.sha256(image_one.read_bytes()).hexdigest()
    mask_digest = hashlib.sha256(mask_one.read_bytes()).hexdigest()
    first = row("one", image_one.name, mask_one.name, "group-one", "train")
    second = row("two", image_two.name, mask_two.name, "group-two", "test")
    for item in (first, second):
        item["content_sha256"] = image_digest
        item["mask_sha256"] = mask_digest
    pd.DataFrame(
        [first, second]
    ).to_csv(manifest, index=False)
    contract = DataContract(
        version=1,
        mask_mappings={
            "binary": MaskMapping(background_values=(0,), water_values=(1,))
        },
    )
    report = audit_manifest(
        manifest,
        contract,
        check_files=True,
        check_duplicates=True,
    )
    assert not report.ok
    assert "exact_duplicate_split_leakage" in {
        issue.code for issue in report.errors
    }


def _scoped_contract() -> DataContract:
    return DataContract(
        version=1,
        mask_mappings={
            "binary": MaskMapping(background_values=(0,), water_values=(1,))
        },
    )


def _asset_row(root: Path, split: str, *, descending: bool = False) -> dict[str, str]:
    image = root / f"{split}.jpg"
    mask = root / f"{split}.png"
    intensity = range(255, 0, -17) if descending else range(0, 255, 17)
    Image.frombytes("L", (15, 16), bytes(intensity) * 16).save(image)
    Image.new("L", (15, 16), 1).save(mask)
    result = row(split, image.name, mask.name, f"group-{split}", split)
    result["content_sha256"] = hashlib.sha256(image.read_bytes()).hexdigest()
    result["mask_sha256"] = hashlib.sha256(mask.read_bytes()).hexdigest()
    return result


def _deny_content_opens(monkeypatch: pytest.MonkeyPatch, paths: set[Path]) -> None:
    file_open = Path.open
    image_open = Image.open

    def guarded_file(path, *args, **kwargs):
        assert path not in paths, f"opened a sealed asset or manifest: {path}"
        return file_open(path, *args, **kwargs)

    def guarded_image(path, *args, **kwargs):
        assert not isinstance(path, Path) or path not in paths, f"decoded a sealed asset: {path}"
        return image_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_file)
    monkeypatch.setattr(Image, "open", guarded_image)


@pytest.mark.parametrize("held_out_present", [True, False])
def test_scoped_audit_uses_snapshot_and_never_opens_held_out_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, held_out_present: bool,
) -> None:
    sealed = row("test", "sealed.jpg", "sealed.png", "group-test", "test")
    sealed_paths = {tmp_path / name for name in ("sealed.jpg", "sealed.png")}
    if held_out_present:
        for path in sealed_paths:
            path.write_bytes(b"an intentionally non-image held-out fixture")
    frame = pd.DataFrame([
        _asset_row(tmp_path, "train"),
        _asset_row(tmp_path, "calibration", descending=True),
        sealed,
    ])
    manifest_path = tmp_path / "unopened.csv"
    _deny_content_opens(monkeypatch, sealed_paths | {manifest_path})

    report = audit_manifest_frame(
        frame, manifest_path, _scoped_contract(),
        check_duplicates=True, asset_splits={"train", "calibration"},
    )

    assert report.ok, report.to_dict()
    assert report.checked_rows == 3


def test_scoped_audit_still_checks_cross_role_structure(tmp_path: Path) -> None:
    frame = pd.DataFrame([
        row("train", "train.jpg", "train.png", "leaking-group", "train"),
        row("test", "test.jpg", "test.png", "leaking-group", "test"),
    ])

    report = audit_manifest_frame(
        frame, tmp_path / "manifest.csv", _scoped_contract(),
        check_duplicates=True, asset_splits={"train"},
    )

    assert report.checked_rows == 2
    assert [issue.code for issue in report.errors] == ["group_split_leakage"]


def test_scoped_audit_detects_declared_exact_duplicate_without_holdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    train = _asset_row(tmp_path, "train")
    held = row("test", "sealed.jpg", "sealed.png", "group-test", "test")
    held["content_sha256"] = train["content_sha256"]
    manifest = tmp_path / "manifest.csv"
    pd.DataFrame([train, held]).to_csv(manifest, index=False)
    _deny_content_opens(monkeypatch, {tmp_path / "sealed.jpg", tmp_path / "sealed.png"})

    report = audit_manifest(
        manifest, _scoped_contract(), check_duplicates=True, asset_splits={"train"},
    )

    assert [issue.code for issue in report.errors] == ["exact_duplicate_split_leakage"]
    assert set(report.errors[0].rows) == {0, 1}


def test_scoped_audit_keeps_visual_duplicate_checks_for_selected_splits(
    tmp_path: Path,
) -> None:
    train = _asset_row(tmp_path, "train")
    calibration = _asset_row(tmp_path, "calibration")
    image = tmp_path / calibration["file_path"]
    Image.frombytes("L", (15, 16), bytes(range(10, 250, 16)) * 16).save(image)
    calibration["content_sha256"] = hashlib.sha256(image.read_bytes()).hexdigest()
    sealed = row("test", "sealed.jpg", "sealed.png", "group-test", "test")
    frame = pd.DataFrame([train, calibration, sealed])

    report = audit_manifest_frame(
        frame, tmp_path / "manifest.csv", _scoped_contract(),
        check_duplicates=True, asset_splits={"train", "calibration"},
    )

    assert [issue.code for issue in report.errors] == ["visual_duplicate_split_leakage"]
    assert report.errors[0].rows == (0, 1)


@pytest.mark.parametrize("alias_kind", ["lexical", "symlink", "hardlink"])
def test_scoped_audit_rejects_shared_assets_before_content_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, alias_kind: str,
) -> None:
    sealed = tmp_path / "held.png"
    selected = tmp_path / "train.png"
    sealed.write_bytes(b"sealed fixture")
    if alias_kind == "lexical":
        selected = tmp_path / "nonexistent-directory" / ".." / sealed.name
    elif alias_kind == "symlink":
        selected.symlink_to(sealed)
    else:
        selected.hardlink_to(sealed)
    frame = pd.DataFrame([
        row("train", "train.jpg", str(selected), "group-train", "train"),
        row("test", "test.jpg", sealed.name, "group-test", "test"),
    ])
    _deny_content_opens(monkeypatch, {selected, sealed})

    manifest = tmp_path / "manifest.csv"
    issues = manifest_asset_scope_issues(frame, manifest, asset_splits={"train"})
    report = audit_manifest_frame(
        frame, manifest, _scoped_contract(), check_duplicates=True, asset_splits={"train"},
    )

    for errors in (issues, report.errors):
        assert [(issue.code, issue.rows) for issue in errors] == [
            ("asset_path_crosses_audit_scope", (0, 1)),
        ]


def test_scope_check_skips_file_probes_when_only_selected_rows_exist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    frame = pd.DataFrame([row("train", "train.jpg", "train.png", "group-train", "train")])

    def deny_stat(*args, **kwargs):
        raise AssertionError("scope check does not probe when all rows are selected")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "stat", deny_stat)
        assert manifest_asset_scope_issues(
            frame, tmp_path / "manifest.csv", asset_splits={"train"},
        ) == []
