from hashlib import sha256

import pandas as pd
import pytest

from hydroshield.evaluation.audit_mastr_fingerprints import audit_mastr_fingerprints
from test_refreeze_mastr_bundle import _fixture


def test_census_detects_exact_cross_role_content_and_verifies_mask_bytes(tmp_path):
    bundle = _fixture(tmp_path)["base"]
    manifest = bundle / "manifest.csv"
    frame = pd.read_csv(manifest, dtype=str, keep_default_na=False)
    duplicate_path = bundle / frame.loc[3, "file_path"]
    duplicate = (bundle / frame.loc[0, "file_path"]).read_bytes()
    duplicate_path.write_bytes(duplicate)
    frame.loc[3, "content_sha256"] = sha256(duplicate).hexdigest()
    frame.to_csv(manifest, index=False)
    digest = sha256(manifest.read_bytes()).hexdigest()

    result = audit_mastr_fingerprints(manifest, digest)
    assert result["verified_image_and_mask_pairs"] == 4
    for counts in result["fingerprints"].values():
        assert counts["unique_count"] == 3
        assert counts["cross_role_group_count"] == 1
        assert counts["cross_role_samples"] == [[
            {"sample_id": "0001", "split": "train"},
            {"sample_id": "0004", "split": "test"},
        ]]
    assert result["training_permitted"] is False

    mask = bundle / frame.loc[3, "mask_path"]
    mask.write_bytes(mask.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="manifest file SHA-256 mismatch"):
        audit_mastr_fingerprints(manifest, digest)
