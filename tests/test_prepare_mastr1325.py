from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
from PIL import Image

from hydroshield.pipelines.prepare_mastr1325 import audit_mastr1325


def _fixture(tmp_path: Path, *, mask_value: int | None = None) -> tuple[Path, Path, Path]:
    bundle = tmp_path / "bundle"
    images = bundle / "images"
    masks = bundle / "masks"
    images.mkdir(parents=True)
    masks.mkdir(parents=True)
    image = np.zeros((384, 512, 3), dtype=np.uint8)
    image[:, :, 1] = np.arange(512, dtype=np.uint8)
    Image.fromarray(image, "RGB").save(images / "0001.jpg")
    if mask_value is None:
        mask = np.zeros((384, 512), dtype=np.uint8)
        for column, value in enumerate((0, 1, 2, 4)):
            mask[:, column * 128 : (column + 1) * 128] = value
    else:
        mask = np.full((384, 512), mask_value, dtype=np.uint8)
    Image.fromarray(mask, "L").save(masks / "0001m.png")
    image_zip = tmp_path / "images.zip"
    mask_zip = tmp_path / "masks.zip"
    with ZipFile(image_zip, "w") as archive:
        archive.write(images / "0001.jpg", "0001.jpg")
    with ZipFile(mask_zip, "w") as archive:
        archive.write(masks / "0001m.png", "0001m.png")
    return bundle, image_zip, mask_zip


def test_audit_writes_inventory_and_refuses_to_claim_training_readiness(
    tmp_path: Path,
) -> None:
    bundle, image_zip, mask_zip = _fixture(tmp_path)
    report = audit_mastr1325(
        bundle_root=bundle,
        image_archive=image_zip,
        mask_archive=mask_zip,
        output_root=tmp_path / "audit",
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    assert report["structural_audit_passed"] is True
    assert report["generalization_training_ready"] is False
    assert "publisher_capture_group_metadata_not_available_in_archives" in report[
        "blockers"
    ]
    inventory = pd.read_csv(
        tmp_path / "audit" / "sample_inventory.csv", dtype=str, keep_default_na=False
    )
    assert inventory.loc[0, "file_path"] == "images/0001.jpg"
    assert inventory.loc[0, "mask_path"] == "masks/0001m.png"
    assert len(inventory.loc[0, "dhash64"]) == 16
    assert (tmp_path / "audit" / "SOURCE_RECEIPT.json").is_file()


def test_audit_quarantines_unknown_mask_label(tmp_path: Path) -> None:
    bundle, image_zip, mask_zip = _fixture(tmp_path, mask_value=9)
    report = audit_mastr1325(
        bundle_root=bundle,
        image_archive=image_zip,
        mask_archive=mask_zip,
        output_root=tmp_path / "audit",
    )
    assert report["structural_audit_passed"] is False
    assert report["invalid_samples"] == ["0001"]
