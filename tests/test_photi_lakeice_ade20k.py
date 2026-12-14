from hashlib import sha256

import numpy as np
import pytest

from hydroshield.evaluation import photi_lakeice_ade20k as reference


def test_open_water_mapping_uses_only_the_frozen_ade20k_classes():
    labels = np.array([[21, 26, 60, 128, 0, 104, 109, 113]])
    np.testing.assert_array_equal(
        reference._natural_open_water(labels),
        np.array([[True, True, True, True, False, False, False, False]]),
    )


def test_reference_load_uses_the_exact_pinned_file_bytes(tmp_path, monkeypatch):
    folder = tmp_path / "source"
    snapshot = tmp_path / "verified"
    folder.mkdir()
    snapshot.mkdir()
    payload = b"synthetic fixture"
    artifact = folder / "model.safetensors"
    artifact.write_bytes(payload)
    monkeypatch.setattr(reference, "MODEL_FILES", {artifact.name: sha256(payload).hexdigest()})
    reference._verified_model_files(folder, snapshot)
    assert (snapshot / artifact.name).read_bytes() == payload

    artifact.write_bytes(b"different synthetic fixture")
    with pytest.raises(ValueError, match="differs from the pinned revision"):
        reference._verified_model_files(folder, snapshot)
    assert (snapshot / artifact.name).read_bytes() == payload
