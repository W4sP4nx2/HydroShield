"""Check the frozen fit and score one sequestered event on the same pixels for every arm."""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path

import numpy as np
from safetensors.torch import load_file
import torch

from hydroshield.cli.train_sen1 import build, configure, features, sources, upsample
from hydroshield.evaluation.local_optical import PublishedWaterMask
from hydroshield.evaluation.metrics import metrics_from_counts
from hydroshield.evaluation.sentinel_water import _groups, _metrics
from hydroshield.pipelines.sen1_optical import (
    digest,
    prepare,
    read_pair,
    save,
    selected,
)

METHODS = ("lora", "decoder", "rgb", "NDWI", "MNDWI", "ADE20K")


def verify(run, expected):
    if digest(run / "lock.json") != expected:
        raise ValueError("Wrong run lock")
    lock = json.loads((run / "lock.json").read_bytes())
    if sources() != lock["source"]:
        raise ValueError("Source drift")
    for f, checksum in lock["artifacts"].items():
        if Path(f).name != f or digest(run / f) != checksum:
            raise ValueError("Artifact drift")
    return json.loads((run / "manifest.json").read_bytes())


def controls(rgb, bands, linear):
    # Positive reflectance on the common support implies a positive index denominator.
    signal = np.einsum("i,ijk->jk", linear["weights"], rgb) + linear["intercept"]
    return {
        "rgb": signal >= 0,
        "NDWI": bands[1] > bands[3],
        "MNDWI": bands[1] > bands[4],
    }


def aggregate(records):
    result = {}
    for method in METHODS:
        items = [r for r in records if r["method"] == method]
        counts = Counter()
        for r in items:
            counts.update(
                {
                    k: r[k]
                    for k in (
                        "true_positive",
                        "false_positive",
                        "true_negative",
                        "false_negative",
                        "valid_pixels",
                    )
                }
            )
        bf = [r["boundary_f1"] for r in items if r["boundary_f1"] is not None]
        total = dict(
            **metrics_from_counts(counts),
            mean_boundary_f1=float(np.mean(bf)) if bf else None,
            boundary_scored_chips=len(bf),
            chips=len(items),
        )
        for g in ("low", "higher"):
            n = sum(r[g + "_support"] for r in items)
            total[g + "_support"] = n
            total[g + "_recall"] = sum(r[g + "_hits"] for r in items) / n if n else None
        result[method] = total
    for key in ("valid_pixels", "chips", "low_support", "higher_support"):
        if len({v[key] for v in result.values()}) != 1:
            raise ValueError("Unequal denominators")
    return result


@torch.inference_mode()
def score(raw, base, run, plan, expected, out):
    configure()
    manifest = verify(run, expected)
    if prepare(raw, plan) != manifest:
        raise ValueError("Manifest drift")
    linear = json.loads((run / "linear.json").read_bytes())
    ade = PublishedWaterMask(base.parent)
    models = {}
    for method in ("lora", "decoder"):
        net = build(base, False)
        net.load_state_dict(load_file(run / (method + ".safetensors")))
        models[method] = net.eval()
    out.mkdir(parents=True, exist_ok=False)
    protocol = dict(
        run_lock_sha256=expected,
        scorer_sha256=digest(Path(__file__)),
        published=ade.identity,
        test_ids=[r["id"] for r in selected(manifest, "test")],
        methods=METHODS,
        eligibility="ADR-019",
        deployment_enabled=False,
    )
    save(out / "test-plan.json", protocol)
    records = []
    for i, key in enumerate(protocol["test_ids"]):
        rgb, y, bands, _ = read_pair(raw, key)
        groups = _groups(bands, y)
        x = features(rgb).unsqueeze(0)
        preds = controls(rgb, bands, linear)
        for name, model in models.items():
            vals = upsample(model, x)[0]
            if not torch.isfinite(vals).all():
                raise ValueError("Nonfinite prediction")
            preds[name] = (vals[1] >= vals[0]).numpy()
        image = np.rint(rgb.transpose(1, 2, 0) * 255).astype(np.uint8)
        preds["ADE20K"] = ade(image)
        for method in METHODS:
            m = _metrics(y, preds[method].astype("uint8"), groups)
            records.append(dict(id=key, method=method, **m))
        if i % 10 == 0:
            print(i + 1, key, flush=True)
        np.savez_compressed(
            out / (key + ".npz"), **{k: v.astype("uint8") for k, v in preds.items()}
        )
    totals = aggregate(records)
    with (out / "chips.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    save(
        out / "scores.json",
        dict(
            methods=totals,
            deployment_enabled=False,
            test_plan_sha256=digest(out / "test-plan.json"),
            per_chip_sha256=digest(out / "chips.csv"),
            masks={p.name: digest(p) for p in sorted(out.glob("*.npz"))},
        ),
    )
    print({k: (v["water_iou"], v["mean_boundary_f1"]) for k, v in totals.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("raw", "base", "run", "plan", "expected", "out"):
        parser.add_argument(name, type=str if name == "expected" else Path)
    score(**vars(parser.parse_args()))
