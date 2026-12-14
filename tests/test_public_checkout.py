"""The public demo must rebuild without protected data or a model download."""

from hashlib import sha256
import json
from pathlib import Path

import pytest

from hydroshield.cli.prepare_demo import _file, _save
from hydroshield.cli.score_frame import pooled_reference
from hydroshield.evaluation.binary_score import score_counts
from hydroshield.models.segformer import PublishedSegFormer

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_reported_counts_and_checkpoint():
    record = json.loads((FIXTURES / "segformer_example.json").read_bytes())
    assert record["deployment_authorized"] is False
    assert record["revision"] == PublishedSegFormer.revision
    assert record["checkpoint"] == PublishedSegFormer.checkpoint
    assert record["photi_pooled"] == pooled_reference(
        FIXTURES / "public/PHOTI_LAKEICE_ADE20K_REFERENCE_2026-12-11.json"
    )
    scored = record["single_input"]
    assert scored["confusion_matrix"] == [[137635, 54320], [66276, 7244]]
    assert scored["ignored_pixels"] + scored["valid_pixels"] == 1209 * 324
    assert scored["pixel_accuracy"] == pytest.approx(0.5457350033)
    assert scored["water_iou"] == pytest.approx(0.0566645807)
    assert score_counts(scored) == {k: v for k, v in scored.items() if k != "ignored_pixels"}


def test_manifest_and_local_protection(tmp_path):
    root = FIXTURES / "public"
    manifest = json.loads((root / "checksums.json").read_bytes())
    for name, digest in manifest.items():
        assert sha256(_file(root, name).read_bytes()).hexdigest() == digest
    target = tmp_path / "file"
    _save(target, b"original")
    _save(target, b"original")
    with pytest.raises(FileExistsError):
        _save(target, b"replacement")
    assert target.read_bytes() == b"original"
    with pytest.raises(ValueError):
        _file(tmp_path, "../other")
    (tmp_path / "link").symlink_to(target)
    with pytest.raises(ValueError):
        _file(tmp_path, "link")

