"""Post-test diagnostic. Recount errors from frozen masks without running models."""

from collections import Counter, defaultdict
import argparse
from pathlib import Path
import csv
import json
import numpy as np

from hydroshield.pipelines.sen1_optical import digest, read_pair, save


def audit(raw, run, scores, out):
    manifest = json.loads((run / "manifest.json").read_bytes())
    final = json.loads((scores / "scores.json").read_bytes())
    counts = defaultdict(Counter)
    with (scores / "chips.csv").open() as f:
        data = {(r["id"], r["method"]): r for r in csv.DictReader(f)}
    change = Counter()
    cases = []
    for row in manifest["pairs"]:
        if not row["included"]:
            continue
        key = row["id"]
        for layer, item in row["files"].items():
            if digest(raw / f"{key}_{layer}.tif") != item["sha256"]:
                raise ValueError("Raw pair drift")
        _, truth, _, _ = read_pair(raw, key)
        y = truth == 1
        v = truth != 255
        counts[row["split"]].update(water=int(y.sum()), valid=int(v.sum()))
        if row["split"] != "test":
            continue
        path = scores / (key + ".npz")
        if digest(path) != final["masks"][path.name]:
            raise ValueError("Saved mask drift")
        with np.load(path, allow_pickle=False) as saved:
            if set(saved.files) != set(final["methods"]):
                raise ValueError("Incomplete methods")
            for k in saved.files:
                p = saved[k] == 1
                bins = np.bincount(2 * y[v].astype(int) + p[v], minlength=4)
                expected = data[key, k]
                if list(bins) != [
                    int(expected[f])
                    for f in (
                        "true_negative",
                        "false_positive",
                        "false_negative",
                        "true_positive",
                    )
                ]:
                    raise ValueError("Counts disagree")
            a = saved["lora"] == 1
            b = saved["decoder"] == 1
            m = saved["MNDWI"] == 1
            delta = dict(
                added_correct=int((a & ~b & y).sum()),
                lost_correct=int((~a & b & y).sum()),
                added_false=int((a & ~b & ~y & v).sum()),
                removed_false=int((~a & b & ~y & v).sum()),
                false_also_mndwi=int((a & m & ~y & v).sum()),
                missed_but_mndwi_correct=int((~a & m & y).sum()),
            )
            change.update(delta)
            cases.append(
                dict(
                    chip=key,
                    water_pixels=int(y.sum()),
                    lora_water=int((a & v).sum()),
                    lora_false=int((a & ~y & v).sum()),
                    lora_missed=int((~a & y).sum()),
                    **delta,
                )
            )
    out.mkdir(parents=True, exist_ok=True)
    with (out / "errors.csv").open("w", newline="") as stream:
        w = csv.DictWriter(stream, fieldnames=list(cases[0]))
        w.writeheader()
        w.writerows(cases)
    result = dict(
        support=counts,
        change=change,
        verified_masks=len(cases) * len(final["methods"]),
        zero_lora_overlap=sum(
            c["water_pixels"] == c["lora_missed"] for c in cases if c["water_pixels"]
        ),
        chips_with_water=sum(c["water_pixels"] > 0 for c in cases),
        top_five_false=sum(sorted([c["lora_false"] for c in cases])[-5:]),
    )
    save(out / "audit.json", result)
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("raw", "run", "scores", "out"):
        parser.add_argument(k, type=Path)
    audit(**vars(parser.parse_args()))
