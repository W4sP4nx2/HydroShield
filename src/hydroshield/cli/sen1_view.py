"""Produce an offline view of the saved event scores and actual reference masks."""

import argparse
import base64
import csv
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image

from hydroshield.pipelines.sen1_optical import digest, read_pair

NAMES = dict(
    lora="SegFormer-B0 + LoRA",
    decoder="Decoder only",
    rgb="RGB logistic regression",
    ADE20K="Published SegFormer-B0",
    NDWI="NDWI",
    MNDWI="MNDWI",
)


def encode(array):
    buf = BytesIO()
    Image.fromarray(array).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def build(raw, run, scores, output):
    totals = json.loads((scores / "scores.json").read_bytes())
    report = totals["methods"]
    if digest(scores / "chips.csv") != totals["per_chip_sha256"]:
        raise ValueError("Changed per-chip metrics")
    with (scores / "chips.csv").open() as f:
        rows = list(csv.DictReader(f))
    ids = sorted({r["id"] for r in rows})
    plan = json.loads((scores / "test-plan.json").read_bytes())
    if digest(run / "lock.json") != plan["run_lock_sha256"] or ids != plan["test_ids"]:
        raise ValueError("Run mismatch")
    files = {
        r["id"]: r["files"]
        for r in json.loads((run / "manifest.json").read_bytes())["pairs"]
    }
    previews = []
    for idx in np.linspace(0, len(ids) - 1, 5, dtype=int):
        key = ids[idx]
        name = key + ".npz"
        if digest(scores / name) != totals["masks"][name]:
            raise ValueError("Changed prediction")
        for layer, item in files[key].items():
            if digest(raw / f"{key}_{layer}.tif") != item["sha256"]:
                raise ValueError("Changed raw pair")
        rgb, y, *_ = read_pair(raw, key)
        raw_rgb = encode(np.rint(rgb.transpose(1, 2, 0) * 255).astype("uint8"))
        ref = np.zeros_like(y)
        ref[y == 1] = 1
        ref[y == 255] = 4
        values = {}
        with np.load(scores / name, allow_pickle=False) as masks:
            for method in NAMES:
                p = masks[method]
                code = ref.copy()
                code[(y == 1) & (p == 0)] = 2
                code[(y == 0) & (p == 1)] = 3
                values[method] = encode(code)
        iou = {r["method"]: r["water_iou"] for r in rows if r["id"] == key}
        previews.append(
            dict(key=key, rgb=raw_rgb, truth=encode(ref), masks=values, iou=iou)
        )
    data = dict(
        names=NAMES,
        tiles=previews,
        totals=report,
        fit={
            k: json.loads((run / (k + ".json")).read_bytes())
            for k in ("lora", "decoder")
        },
    )
    template = Path(__file__).with_suffix(".html").read_text()
    output.write_text(
        template.replace(
            "/*DATA*/", json.dumps(data, allow_nan=False).replace("<", "\\u003c")
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("raw", "run", "scores", "output"):
        parser.add_argument(key, type=Path)
    build(**vars(parser.parse_args()))
