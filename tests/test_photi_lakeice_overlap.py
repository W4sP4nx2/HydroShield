from hashlib import sha256
from io import BytesIO
import tarfile

import numpy as np
from PIL import Image
import pytest

from hydroshield.evaluation import photi_lakeice_baselines as photi
from hydroshield.evaluation import photi_lakeice_overlap as overlap


def _png(array, compression=6):
    stream = BytesIO()
    Image.fromarray(array).save(stream, format="PNG", compress_level=compression)
    return stream.getvalue()


def _tar_entry(archive, path, payload):
    entry = tarfile.TarInfo(path)
    entry.size = len(payload)
    archive.addfile(entry, BytesIO(payload))


@pytest.fixture
def cohorts(tmp_path, monkeypatch):
    rgb = np.broadcast_to(np.arange(9, dtype=np.uint8)[None, :, None] * 25, (8, 9, 3)).copy()
    four = rgb.copy()
    four[:4, [3, 4]] = four[:4, [4, 3]]
    five = rgb.copy()
    five[:5, [3, 4]] = five[:5, [4, 3]]
    reference = _png(rgb, compression=0)
    images = {"four": _png(four), "five": _png(five), "exact": _png(rgb, compression=9)}
    assert images["exact"] != reference

    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "sample_id,modality,dataset,split,file_path,content_sha256\n"
        f"0001,image,mastr1325,train,frame.png,{sha256(reference).hexdigest()}\n"
    )
    (tmp_path / "frame.png").write_bytes(reference)
    label = _png(np.zeros((8, 9), dtype=np.uint8))
    label_digest = sha256(label).hexdigest()
    archive_path = tmp_path / "fixture.tar.xz"
    prefix = "Dataset/StMoritz/Winter17-18/Cam0"
    pair_index = []
    with tarfile.open(archive_path, "w:xz") as archive:
        for name, data in sorted(images.items()):
            _tar_entry(archive, f"{prefix}/Labels/{name}.png", label)
            _tar_entry(archive, f"{prefix}/Data/{name}.png", data)
            pair_index.append(f"Cam0,Winter17-18,{name},{sha256(data).hexdigest()},{label_digest}\n")
    for module in (photi, overlap):
        monkeypatch.setattr(module, "ARCHIVE_SHA256", sha256(archive_path.read_bytes()).hexdigest())
        monkeypatch.setattr(module, "PAIR_LIST_SHA256", sha256("".join(pair_index).encode()).hexdigest())
    return archive_path, manifest


def test_screen_counts_reencoding_and_dhash_boundary(cohorts):
    archive, manifest = cohorts
    report = overlap.screen(archive, manifest)
    assert report["image_pairs_compared"] == 3
    assert report["exact_decoded_rgb_pairs"] == 1
    assert report["candidate_pairs_by_dhash_distance"] == {0: 1, 4: 1}
    assert report["candidate_pair_count"] == 2
    assert report["distinct_flagged_mastr_images"] == 1
    assert report["distinct_flagged_photi_images"] == 2
    assert report["pairs"][0]["thumbnail_rgb_mae"] == 0.0
    assert report["pairs"][1]["thumbnail_rgb_mae"] > 0.0
    assert report["mastr_native_rgb_sizes"] == {"9x8": 1}
    assert report["photi_native_rgb_sizes"] == {"9x8": 3}
    assert [
        (pair["photi_frame"], pair["mastr_sample_id"], pair["exact_decoded_rgb"])
        for pair in report["pairs"]
    ] == [("exact", "0001", True), ("four", "0001", False)]


def test_screen_refuses_changed_source_and_pair_index(cohorts, monkeypatch):
    archive, manifest = cohorts
    monkeypatch.setattr(photi, "PAIR_LIST_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="pair list SHA-256 differs"):
        overlap.screen(archive, manifest)
    (manifest.parent / "frame.png").write_bytes(b"replacement")
    with pytest.raises(ValueError, match="file SHA-256 mismatch"):
        overlap.screen(archive, manifest)


def test_native_rgb_identity_includes_dimensions():
    values = np.arange(24, dtype=np.uint8)
    a = overlap._fingerprint(_png(values.reshape(2, 4, 3)))
    b = overlap._fingerprint(_png(values.reshape(4, 2, 3)))
    assert a.pixel_sha256 != b.pixel_sha256
