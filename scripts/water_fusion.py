"""Train small spectral heads on India/Pakistan and evaluate once on Paraguay.

This experiment is local. It has no test loader, inference endpoint or promotion path.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from scripts.optical_continuation import ADAPTER, MANIFEST, verify, training_set

NAMES = ["r", "g", "b", "nir", "swir2", "ndwi", "mndwi", "lora_logit"]
SAMPLE = 2048


def inputs(bands, logit):
    reflectance = bands.astype(np.float32)
    _, g, _, nir, swir = reflectance
    return np.stack(
        [
            *reflectance,
            (g - nir) / np.maximum(g + nir, 1),
            (g - swir) / np.maximum(g + swir, 1),
            logit,
        ],
        axis=-1,
    )


def choose(values, y, limits):
    if not np.isin(y, (0, 1)).all() or not y.any() or not np.isfinite(values).all():
        raise ValueError("Unusable calibration pixels")

    def score(limit):
        wet = values > limit
        return int((wet & (y == 1)).sum()) / int((wet | (y == 1)).sum())

    return float(max(limits, key=score))


def response(x, head):
    if head["features"] != NAMES[: len(head["w"])]:
        raise ValueError("Unexpected feature order")
    logits = (
        x[..., : len(head["w"])] @ np.array(head["w"], dtype="float32") + head["bias"]
    )
    return 1 / (1 + np.exp(-np.clip(logits, -40, 40)))


def fit(x, y, count):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    normal = StandardScaler()
    model = LogisticRegression(max_iter=500, random_state=42)
    model.fit(normal.fit_transform(x[:, :count]), y)
    if model.n_iter_[0] == model.max_iter:
        raise ValueError("Calibration failed to converge")
    weights = model.coef_[0] / normal.scale_
    head = dict(
        features=NAMES[:count],
        w=weights.tolist(),
        bias=float(model.intercept_[0] - weights @ normal.mean_),
    )
    head["cut"] = choose(response(x, head), y, np.arange(1, 20) / 20)
    return head


def examples(rows, raw, model, split):
    import torch
    from hydroshield.cli.train_sen1 import features, upsample
    from hydroshield.pipelines.sen1_optical import read_pair

    if split not in ("train", "validation") or any(
        r["split"] != split or not r["included"] for r in rows
    ):
        raise ValueError("Wrong split")
    for row in rows:
        for kind, meta in row["files"].items():
            verify((raw / f"{row['id']}_{kind}.tif").read_bytes(), meta["sha256"])
        rgb, y, bands, _ = read_pair(raw, row["id"])
        with torch.inference_mode():
            logits = upsample(model, features(rgb)[None])[0]
            score = (logits[1] - logits[0]).numpy()
        if not np.isfinite(score).all():
            raise ValueError("Nonfinite optical prediction")
        valid = y != 255
        yield inputs(bands, score)[valid], y[valid]


def stats(counts):
    tp, fp, fn = (int(counts[k]) for k in ("tp", "fp", "fn"))
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        iou=tp / (tp + fp + fn),
        recall=tp / (tp + fn),
        precision=tp / (tp + fp) if tp + fp else None,
    )


def run(data, out):
    from safetensors.torch import load
    from hydroshield.cli.train_sen1 import build, configure
    from hydroshield.pipelines.sen1_optical import selected

    root = data / "models/segformer-b0-sen1-optical-v1"
    raw = data / "data/raw/sen1floods11-optical-v1"
    manifest = verify((root / "manifest.json").read_bytes(), MANIFEST)
    approved = training_set(manifest)
    train = selected(json.loads(manifest), "train")
    valid = selected(json.loads(manifest), "validation")
    if (
        set(r["id"] for r in train) != set(approved)
        or len(valid) != 65
        or any(r["event"] != "Paraguay" or r["id"] in approved for r in valid)
    ):
        raise ValueError("Unexpected event or overlapping chips")
    out.mkdir(parents=True, exist_ok=False)
    configure()
    model = build(data / "models/segformer-b0-pretrained", True)
    adapter = load(verify((root / "adapter.safetensors").read_bytes(), ADAPTER))
    model.load_state_dict({**model.state_dict(), **adapter})
    model.eval()
    rng = np.random.default_rng(42)
    xs, ys, support = [], [], Counter()
    for row, (x, y) in zip(train, examples(train, raw, model, "train"), strict=True):
        indices = rng.choice(len(y), SAMPLE, replace=False)
        xs.append(x[indices])
        ys.append(y[indices])
        support.update(
            {row["event"] + "_valid": len(y), row["event"] + "_water": int(y.sum())}
        )
    x, y = np.concatenate(xs), np.concatenate(ys)
    heads = {"spectral": fit(x, y, 7), "fusion": fit(x, y, 8)}
    cutoff = choose(x[:, 6], y, np.arange(-20, 51) / 100)
    locked = dict(
        heads=heads,
        index_cut=cutoff,
        parent=ADAPTER,
        manifest=MANIFEST,
        sample=len(y),
        seed=42,
        support=dict(support),
    )
    path = out / "heads.json"
    with path.open("x") as f:
        json.dump(locked, f, sort_keys=True, allow_nan=False)
    print("Locked training-only thresholds", cutoff, flush=True)
    frozen = json.loads(path.read_bytes())
    totals = {key: Counter() for key in ("lora", "mndwi", "tuned_mndwi", *heads)}
    pixels = 0
    for x, y in examples(valid, raw, model, "validation"):
        masks = {
            "lora": x[:, 7] >= 0,
            "mndwi": x[:, 6] > 0,
            "tuned_mndwi": x[:, 6] > frozen["index_cut"],
        }
        masks.update(
            {name: response(x, h) > h["cut"] for name, h in frozen["heads"].items()}
        )
        pixels += len(y)
        for name, wet in masks.items():
            totals[name].update(
                tp=int((wet & (y == 1)).sum()),
                fp=int((wet & (y == 0)).sum()),
                fn=int((~wet & (y == 1)).sum()),
            )
    results = dict(
        validation="Paraguay",
        chips=len(valid),
        valid_pixels=pixels,
        weights_sha256=sha256(path.read_bytes()).hexdigest(),
        methods={name: stats(c) for name, c in totals.items()},
    )
    with (out / "scores.json").open("x") as f:
        json.dump(results, f, sort_keys=True, allow_nan=False)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--data", type=Path, default=Path("../HydroShield-data"))
    args = parser.parse_args()
    print(json.dumps(run(args.data, args.out), sort_keys=True))
