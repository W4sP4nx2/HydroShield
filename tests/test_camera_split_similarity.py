from io import BytesIO
from hashlib import sha256
from pathlib import Path

import pandas as pd
import pytest
from PIL import Image

from hydroshield.evaluation.camera_split_pair_evidence import native_split_evidence
from hydroshield.evaluation.camera_split_similarity import review_contact_sheet, screen_split_similarity


def write_fixture(root: Path) -> Path:
    rows = []
    for sample_id, split in (
        ("01", "train"), ("02", "train"), ("03", "test"), ("04", "excluded"),
    ):
        path = root / f"{sample_id}.png"
        Image.new("RGB", (24, 18), (65, 100, 110)).save(path)
        rows.append({
            "sample_id": sample_id, "split": split, "modality": "image", "dataset": "mastr1325",
            "group_id": sample_id, "file_path": path.name, "content_sha256": sha256(path.read_bytes()).hexdigest(),
        })
    manifest = root / "manifest.csv"
    pd.DataFrame(rows).to_csv(manifest, index=False)
    return manifest


def test_similarity_reports_only_cross_split_candidates_from_verified_frames(tmp_path):
    manifest = write_fixture(tmp_path)
    original = manifest.read_bytes()
    report, frames = screen_split_similarity(manifest)
    assert manifest.read_bytes() == original
    assert report["manifest_sha256"] == sha256(original).hexdigest()
    assert report["camera_frame_count"] == 3
    assert report["cross_split_candidate_pairs"] == 2
    assert [(pair["left_id"], pair["right_id"]) for pair in report["pairs"]] == [
        ("01", "03"), ("02", "03"),
    ]
    assert all(pair["thumbnail_rgb_mae"] == 0 and pair["dhash_distance"] == 0 for pair in report["pairs"])
    assert report["candidate_sample_counts_by_split"] == {"test": 1, "train": 2}
    with Image.open(BytesIO(review_contact_sheet(report, frames))) as sheet:
        assert sheet.format == "PNG" and sheet.height > 400


def test_similarity_checks_source_bytes_on_each_read(tmp_path):
    manifest = write_fixture(tmp_path)
    report, frames = screen_split_similarity(manifest)
    Image.new("RGB", (24, 18)).save(tmp_path / "03.png")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        review_contact_sheet(report, frames)
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        screen_split_similarity(manifest)


def test_native_pair_evidence_keeps_water_disagreement_separate_from_ignored_pixels(tmp_path):
    manifest = write_fixture(tmp_path)
    rows = pd.read_csv(manifest, dtype=str)
    rows["mask_path"] = ""
    rows["mask_sha256"] = ""
    for sample_id in ("01", "02", "03"):
        path = tmp_path / f"mask-{sample_id}.png"
        mask = Image.new("L", (24, 18), 2)
        if sample_id == "03":
            mask.putpixel((0, 0), 1)
            mask.putpixel((1, 0), 4)
        mask.save(path)
        rows.loc[rows["sample_id"].eq(sample_id), ["mask_path", "mask_sha256"]] = (
            path.name, sha256(path.read_bytes()).hexdigest(),
        )
    rows.to_csv(manifest, index=False)
    contract = Path(__file__).resolve().parents[1] / "configs/data_contract.yaml"
    report = native_split_evidence(manifest, contract)
    assert report["source_manifest_sha256"] == sha256(manifest.read_bytes()).hexdigest()
    assert report["component_count"] == 1
    assert report["candidate_pairs_by_split"] == {"test/train": 2}
    for pair in report["components"][0]["pairs"]:
        assert pair["rgb_mean_absolute_difference"] == 0.0
        assert pair["jointly_valid_pixels"] == 431
        assert pair["water_label_pixels_changed"] == 1
        assert pair["water_label_disagreement_fraction"] == pytest.approx(1 / 431)
        assert pair["ignore_status_changed_pixels"] == 1

    (tmp_path / "mask-03.png").write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        native_split_evidence(manifest, contract)
