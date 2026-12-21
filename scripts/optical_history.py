"""Combine matching validation receipts as aggregate evidence for the local dashboard."""

from hashlib import sha256
import json
from pathlib import Path

from scripts.optical_continuation import ADAPTER, MANIFEST
from scripts.water_fusion import stats

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "frontend/demo/optical-history.js"


def summary(folder):
    def read(file):
        return json.loads((folder / file).read_bytes())

    scores = read("fusion/scores.json")
    heads = read("fusion/heads.json")
    if (
        heads["parent"] != ADAPTER
        or heads["manifest"] != MANIFEST
        or sha256((folder / "fusion/heads.json").read_bytes()).hexdigest()
        != scores["weights_sha256"]
    ):
        raise ValueError("Head provenance mismatch")
    methods = scores["methods"]
    if (scores["validation"], scores["chips"], scores["valid_pixels"]) != (
        "Paraguay",
        65,
        16525154,
    ):
        raise ValueError("Unknown validation event")
    for arm in ("frozen", "unfrozen"):
        record = read(arm + "_stats.json")
        training = read("arms/" + arm + ".json")
        if (
            any(
                record[key] != scores[key]
                for key in ("chips", "valid_pixels", "validation")
            )
            or record["parent_sha256"] != ADAPTER
            or training["parent"] != ADAPTER
            or training["encoder"] != arm
            or training["training_chips"] != 85
            or training["steps"] != 22
            or training["sha256"] != record["candidate_sha256"]
            or record["counts"]["parent"] != methods["lora"]
        ):
            raise ValueError("Mismatched run")
        methods[arm] = record["counts"]["candidate"]
    if any(
        stats(row) != row or row["tp"] + row["fn"] != 1349113
        for row in methods.values()
    ):
        raise ValueError("Inconsistent validation denominators")
    return dict(
        event=scores["validation"],
        chips=scores["chips"],
        pixels=scores["valid_pixels"],
        cutoff=heads["index_cut"],
        methods=methods,
    )


def render(record):
    return (
        "'use strict';\n// Aggregate validation only. See scripts/optical_history.py\nwindow.HydroShieldOptical = "
        + json.dumps(record, indent=2, sort_keys=True, allow_nan=False)
        + ";\n"
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=ROOT / "runs/municipal-025")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    current = render(summary(args.folder))
    if args.output:
        with args.output.open("x") as f:
            f.write(current)
    elif current != OUTPUT.read_text():
        raise SystemExit("Optical validation report changed")
