"""Independently verify the offline receipt and recompute mask overlaps without loading models."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from scipy.ndimage import maximum_filter, minimum_filter

from verify_sentinel_water import edge


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(run, data):
    raw = (run / "evidence.json").read_bytes()
    receipt = json.loads(raw)
    page = (run / "review.html").read_text()
    assert hashlib.sha256(raw).hexdigest() in page
    assert receipt["review"] == "PENDING_HUMAN_REVIEW"
    assert receipt["approval"] is None and not receipt["external_action"]
    for name, expected in receipt["files"].items():
        assert Path(name).name == name and digest(run / name) == expected
    normal = receipt["runs"]["normal"]
    assert not normal["case"]["trigger_record_ids"]
    assert (
        not normal["rag"]["ollama"]["attempted"]
        and normal["rag"]["status"] == "skipped"
    )
    item = receipt["runs"]["trigger"]
    assert item["case"]["trigger_record_ids"] == [
        "trigger-sensor-1",
        "trigger-sensor-3",
    ]
    assert item["case"]["trigger_source_kinds"] == ["iot"]
    assert set(item["case"]["evidence_record_ids"]) == {"camera", "iot", "climate"}
    rag = item["rag"]
    assert rag["ollama"]["generated"] and rag["ollama"]["accepted"]
    excerpts = {e["chunk_id"]: e["text"] for e in rag["excerpts"]}
    assert set(excerpts) == {
        name + "@v1#chunk-0000" for name in ("CHECK", "CAMERA", "CLOUD")
    }
    assert rag["response"]["cited_chunk_ids"] == ["CHECK@v1#chunk-0000"]
    assert (
        rag["response"]["text"] == excerpts["CHECK@v1#chunk-0000"]
        and rag["response"]["text"] in page
    )
    corpus = json.loads((run / "qdrant/corpus_manifest.json").read_bytes())
    assert {x["sop_id"] for x in corpus["entries"]} == {
        "CHECK",
        "CAMERA",
        "CLOUD",
        "OTHER",
        "EXPIRED",
    }
    assert receipt["qdrant"]["index"]["collections"]["domain_sops"] == {
        "distance": "cosine",
        "vector_dimension": 384,
    }
    assert all(x["vector_dimension"] == 384 for x in corpus["entries"])
    for entry in corpus["entries"]:
        key = entry["sop_id"] + "@v1#chunk-0000"
        if key in excerpts:
            assert (
                hashlib.sha256(excerpts[key].encode()).hexdigest()
                == entry["content_sha256"]
            )
    opt = receipt["optical"]
    with rasterio.open(run / "blumenau.tif") as src:
        site = src.read(1)
        assert np.isin(site, [0, 1, 255]).all() and src.nodata == 255
        assert int((site != 255).sum()) == opt["satellite"]["valid_pixels"]
        assert (site != 255).mean() < 0.5 and opt["satellite"]["scene_estimate"] is None
    with Image.open(run / "camera-mask.png") as camera:
        assert np.array(camera).mean() == opt["camera"]["water_fraction"]
    benchmark = opt["benchmark"]
    root = data / "data/evidence/floodplanet-optical-pilot-v1"
    total = {name: np.zeros(4, dtype=int) for name in benchmark["overall"]["methods"]}
    assert len(benchmark["chips"]) == 12 and len(total) == 4
    for row in benchmark["chips"]:
        chip = row["chip"]
        if row["status"] != "SCORED":
            assert chip in {"BOL_828", "BOL_1042"}
            assert not (run / (chip + ".tif")).exists()
            continue
        with (
            rasterio.open(root / "masks" / (chip + ".tif")) as labels,
            rasterio.open(root / (chip + "_s2.tif")) as src,
            rasterio.open(run / (chip + ".tif")) as vision,
            rasterio.open(run / ("omni-" + chip + ".tif")) as omni,
        ):
            for m in (labels, vision, omni):
                assert (src.shape, src.crs, src.transform) == (
                    m.shape,
                    m.crs,
                    m.transform,
                )
            truth = labels.read(1)
            blue, green, red, nir, swir = src.read([1, 2, 3, 7, 9])
            rgbnir = (red > 0) & (green > 0) & (blue > 0) & (nir > 0)
            keep = (truth != 255) & rgbnir
            assert np.array_equal(keep, vision.read(1) != 255)
            assert np.array_equal(rgbnir, omni.read(1) != 255)
            candidates = {
                "NDWI": green > nir,
                "MNDWI": green > swir,
                "SegFormer-B0": vision.read(1) == 1,
                "OmniWaterMask v2": omni.read(1) == 1,
            }
        target = edge(truth == 1, keep)
        gray = np.clip(np.stack([red, green, blue]) * (255.0 / 3000), 0, 255).mean(0)
        faint = (
            target
            & minimum_filter(keep, 3, mode="constant")
            & ((maximum_filter(gray, 3) - minimum_filter(gray, 3)) <= 15)
        )
        for key, pred in candidates.items():
            m = row["comparison"][key]
            counts = np.bincount(2 * truth[keep] + pred[keep], minlength=4)
            assert list(counts) == [
                m[k]
                for k in (
                    "true_negative",
                    "false_positive",
                    "false_negative",
                    "true_positive",
                )
            ]
            total[key] += counts
            boundary = edge(pred, keep)
            near = maximum_filter(boundary, 7, mode="constant")
            assert (
                faint.sum() == m["low_support"]
                and (faint & near).sum() == m["low_hits"]
            )
            p = (boundary & maximum_filter(target, 7, mode="constant")).sum() / max(
                1, boundary.sum()
            )
            r = (target & near).sum() / max(1, target.sum())
            f1 = 2 * p * r / (p + r) if p + r else 0
            assert abs(f1 - m["boundary_f1"]) < 1e-10
    for key, counts in total.items():
        m = benchmark["overall"]["methods"][key]
        assert counts.sum() == m["valid_pixels"] == 918825
        assert abs(counts[3] / counts[1:].sum() - m["water_iou"]) < 1e-12
    print(
        "Verified review digest, controls, sources, scoped citation, site coverage, 40 chip comparisons and four pooled IoUs."
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument(
        "--data", type=Path, default=Path.home() / "Desktop/HydroShield-data"
    )
    a = parser.parse_args()
    verify(a.run, a.data)
