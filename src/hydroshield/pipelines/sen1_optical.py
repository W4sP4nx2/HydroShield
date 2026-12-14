"""ADR-019. Local event splits and verified image/label pairs for optical water mapping."""
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import rasterio

from hydroshield.cli.fetch_sen1 import BASE, EVENTS, META, URLS, inventory, validate


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path, obj):
    path.write_text(json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n")


def read_pair(root, key):
    with rasterio.open(root / (key + "_S2Hand.tif")) as src, rasterio.open(
        root / (key + "_LabelHand.tif")
    ) as ref:
        if (src.crs != ref.crs or src.crs.to_epsg() != 4326 or not src.transform.almost_equals(ref.transform, 1e-12)
                or src.shape != ref.shape or src.shape != (512, 512)
                or src.count != 13 or ref.count != 1 or src.transform.a <= 0
                or src.transform.e >= 0 or not src.transform.is_rectilinear):
            raise ValueError(f"Unexpected raster grid {key}")
        image = src.read([4, 3, 2, 8, 12], masked=True)
        truth = ref.read(1, masked=True).astype(np.int16).filled(-1)
        if not np.isin(truth, (-1, 0, 1)).all():
            raise ValueError(f"Unexpected label {key}")
        good = (~np.ma.getmaskarray(image).any(axis=0)
                & (image.data > 0).all(axis=0) & np.isfinite(image.data).all(axis=0))
        bands = image.filled(0)
        bands[:, ~good] = 0
        label = np.where(good & (truth >= 0), truth, 255).astype("uint8")
        rgb = np.clip(bands[:3].astype("float32") / 3000, 0, 1)
        return rgb, label, bands, list(src.bounds)


def overlaps(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) + 1e-10 and min(a[3], b[3]) > max(a[1], b[1]) + 1e-10


def compare(a, b, ta, tb):
    if a["id"] == b["id"] or a["pixels"] == b["pixels"]:
        raise ValueError("Repeated imagery")
    cross = a["split"] != b["split"]
    if cross and (a["day"] == b["day"] or a["event"] == b["event"] or
                  overlaps(a["bounds"], b["bounds"])):
        raise ValueError("Cross-split event, time or geographic overlap")
    # Flag near copies, including potential compression changes.
    corr = np.mean((ta > np.median(ta)) != (tb > np.median(tb)))
    near = corr < .02 and np.mean(abs(ta - tb)) < 2/255
    if near and cross:
        raise ValueError("Possible copy across splits")
    return bool(near)


def prepare(root, protocol):
    pairs = inventory(root)
    rows, thumbs, near = [], [], []
    for key, assets in sorted(pairs.items()):
        files = {}
        for layer, item in assets.items():
            path = root / Path(item["name"]).name
            validate(path, item)
            files[layer] = dict(sha256=digest(path), url=BASE + item["name"],
                                generation=item["generation"], md5=item["md5Hash"])
        event = key.split("_")[0]
        day, split, _ = EVENTS[event]
        rgb, label, bands, bounds = read_pair(root, key)
        valid = int(np.count_nonzero(label != 255))
        row = dict(id=key, event=event, day=day.replace("/", "-"), split=split,
                   bounds=bounds, pixels=sha256(bands.tobytes()).hexdigest(),
                   valid=valid, included=valid * 2 >= label.size, files=files)
        thumb = rgb.reshape(3,32,16,32,16).mean(axis=(0,2,4))
        for prior, t in zip(rows, thumbs):
            if compare(row, prior, thumb, t):
                near.append([row["id"], prior["id"]])
        rows.append(row)
        thumbs.append(thumb)
    if near:
        raise ValueError(f"Inspect possible within-event copies before fitting {near}")
    return dict(protocol_sha256=digest(protocol), metadata=META, source_urls=URLS,
                pairs=rows, possible_copies=near, epsg=4326, valid_minimum=.5)


def selected(manifest, split):
    return [r for r in manifest["pairs"] if r["included"] and r["split"] == split]
