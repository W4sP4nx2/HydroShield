"""Render the pinned local drill and inspectable numerical classification grids."""
import argparse
from base64 import b64encode
import hashlib
import json
from pathlib import Path
import re

import numpy as np
import rasterio

REVIEW = "fd9ee1897b4b1e26d9efca97d288283f88df4cd82de5bb5e3ce97aa93f047c40"
WATER = "bfbadbc37175e72d99bc70561030723ab9f5055b863d330fcf4024eef25fbeb0"
MODELS = ("MNDWI", "OmniWaterMask_v2_network", "NDWI")


def read(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Input evidence has changed")
    return json.loads(raw)


def chip_grid(record, data):
    key = record["chip"]
    sample = data / "floodplanet-optical-pilot-v1"
    with (rasterio.open(sample / "masks" / (key + ".tif")) as archived,
          rasterio.open(data / "omniwatermask-v2-floodplanet" / (key + ".tif")) as predicted):
        if (archived.transform, archived.crs, archived.shape) != (
                predicted.transform, predicted.crs, predicted.shape):
            raise ValueError("Grid mismatch")
        reference, ndwi, mndwi = archived.read()
        network = predicted.read(1)
    if hashlib.sha256(network.tobytes()).hexdigest() != record["mask_sha256"]:
        raise ValueError("Network mask mismatch")
    valid = (reference != 255) & (network != 255)
    layers = [valid, reference == 1, mndwi == 1, network == 1, ndwi == 1]
    for model, result in zip(MODELS, layers[2:], strict=True):
        m = record["metrics"][model]
        counts = np.bincount(reference[valid] * 2 + result[valid], minlength=4)
        if counts.tolist() != [m[k] for k in ("true_negative", "false_positive", "false_negative", "true_positive")]:
            raise ValueError("Class counts differ from benchmark")
    return {**record, "planes": [b64encode(np.packbits(x)).decode("ascii") for x in layers]}


def render(outputs, data):
    pending = read(outputs / "Local-review/pending.json", REVIEW)
    study = read(outputs / "Sentinel-test/scores.json", WATER)
    chips = [chip_grid(row, data / "data/evidence") for row in study["chips"] if row["status"] == "SCORED"]
    packet = json.dumps(dict(review=pending, chips=chips, models=MODELS, pooled=study["pooled"]),
                        allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    template = Path(__file__).with_name("local_evidence.html").read_text(encoding="utf-8")
    if template.count("__PACKET__") != 1 or re.search(r'<script[^>]*\ssrc=', template):
        raise ValueError("Invalid viewer template")
    return template.replace("__PACKET__", packet)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--data-root", type=Path, default=Path("../HydroShield-data"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    body = render(args.outputs, args.data_root)
    with args.output.open("x", encoding="utf-8") as f:
        f.write(body)
