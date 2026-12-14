from io import BytesIO
from zipfile import ZipFile

import numpy as np
from PIL import Image
import pytest

from hydroshield.evaluation import uk_river_camera_audit as audit


def _encoded_mask(palette=audit.WATER_PALETTE):
    image = Image.fromarray(np.asarray([[0, 1], [1, 0]], dtype=np.uint8))
    image.putpalette(palette + [0] * (768 - len(palette)))
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def test_water_uses_palette_index_not_grayscale_intensity():
    mask = _encoded_mask()
    assert audit._measure_mask(mask) == ((2, 2), 2)
    with Image.open(BytesIO(mask)) as image:
        assert np.asarray(image.convert("L")).max() < 128
    with pytest.raises(ValueError, match="palette"):
        audit._measure_mask(_encoded_mask([0, 0, 0, 255, 0, 0]))


def test_mask_audit_pairs_stems_and_leaves_image_pixels_unverified(monkeypatch):
    monkeypatch.setattr(audit, "SITE_COUNTS", {"SampleSite": 1})
    contents = BytesIO()
    with ZipFile(contents, "w") as archive:
        archive.writestr("dataset/SampleSite/Annotations/water/001.png", _encoded_mask())
        archive.writestr("dataset/SampleSite/Images/water/001.jpg", b"unavailable image pixels")
        archive.writestr("dataset/SampleSite/neg_Annotations/refine_mask/001.png", b"prompt mask")
    with ZipFile(contents) as archive:
        report = audit._audit(archive, full_archive_sha256=None)
    assert report["sites"]["SampleSite"]["decoded_masks"] == 1
    assert report["sites"]["SampleSite"]["decoded_images"] == 0
    assert report["verified_full_archive_sha256"] is None
    assert report["manifest"][0]["decoded_rgb_sha256"] is None
    assert report["sites"]["SampleSite"]["pooled_water_fraction"] == 0.5


def test_prompt_mask_cannot_substitute_for_missing_water_label(monkeypatch):
    monkeypatch.setattr(audit, "SITE_COUNTS", {"SampleSite": 1})
    contents = BytesIO()
    with ZipFile(contents, "w") as archive:
        archive.writestr("dataset/SampleSite/Images/water/001.jpg", b"image member")
        archive.writestr("dataset/SampleSite/neg_Annotations/refine_mask/001.png", _encoded_mask())
    with ZipFile(contents) as archive, pytest.raises(ValueError, match="water-mask names"):
        audit._paired_members(archive)
