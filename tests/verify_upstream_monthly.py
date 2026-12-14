"""Offline Hackberry Bay monthly sensitivity. Python 3.10+, standard library."""

import argparse
import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
from itertools import groupby
from pathlib import Path

EVIDENCE = "d086e9d9d443bf3f5792bbcd266edc07b47e65b0c180176ecbf42ee415f6746b"


def require(test, message):
    if not test:
        raise ValueError(message)


def verify(path, expected):
    require(sha256(path.read_bytes()).hexdigest() == expected, f"Checksum differs for {path.name}")


def read(path):
    with path.open(newline="") as f:
        yield from csv.DictReader(f)


def key(r):
    return r["lag_h"], r["horizon_min"], r["target"]


def match(daily, names, stamps):
    # No observations after the check, outcomes or crossing dates enter the quotas.
    groups = {}
    for name in names:
        groups[name] = defaultdict(list)
        for i in daily[name].values():
            groups[name][stamps[i][:7]].append(i)
    months = sorted({m for groups_by_month in groups.values() for m in groups_by_month})
    quota = {m: min(len(groups[k][m]) for k in names) for m in months}
    choices = {k: [i for m in months for i in groups[k][m][: quota[m]]] for k in names}
    require({len(s) for s in choices.values()} == {sum(quota.values())}, "Unmatched schedules")
    return choices, quota


def assess(slots, leads, jumps, misses):
    seen = {}
    false = unknown = repeat = 0
    for i in slots:
        lead = leads[i]
        if lead == -1:
            unknown += 1
        elif lead == 0:
            false += 1
        elif (crossing := i + lead // 30) in seen:
            repeat += 1
        else:
            seen[crossing] = lead
    require(len(slots) == false + unknown + repeat + len(seen), "Unaccounted review")
    hit = seen.keys() & jumps
    return dict(
        jumps=len(hit),
        early_jumps=sum(seen[e] >= 60 for e in hit),
        original_misses=len(hit & misses),
        all_rises=len(seen),
        false=false,
        unknown=unknown,
        repeat=repeat,
    ), hit


def run(root):
    verify(root / "evidence.json", EVIDENCE)
    manifest = json.loads((root / "evidence.json").read_text())
    trace = root.parent / "HydroShield-station-replay.json"
    verify(trace, manifest["trace_sha256"])
    for name in ("aligned.csv", "scores.csv", "flow_guard.csv", "reviews.csv", "comparison.csv"):
        verify(root / name, manifest["sha256"][name])
    site = next(s for s in json.loads(trace.read_text())["stations"] if s["id"] == "USGS-073802512")
    rows = site["rows"]
    t0 = datetime.fromisoformat(site["start"])
    stamps = [(t0 + timedelta(minutes=i * 30)).isoformat() for i in range(len(rows))]
    eligible = [i for i, r in enumerate(rows) if r[3] is not None]
    require(len(eligible) == 10351, "Eligibility changed")
    flow = {
        (r["lag_h"], r["check_utc"]): float(r["flow_cfs"]) if r["flow_cfs"] else None
        for r in read(root / "aligned.csv")
    }
    ranges = {(key(r), r["arm"]): r for r in read(root / "flow_guard.csv") if r["reference"] == "lora"}
    native = defaultdict(list)
    for r in read(root / "reviews.csv"):
        if r["policy"] == "native":
            native[key(r), r["arm"]].append(r["check_utc"])
    shared = {(key(r), r["arm"]): r for r in read(root / "comparison.csv") if r["policy"] == "monthly"}
    for spec, group in groupby(read(root / "scores.csv"), key):
        lag, horizon, target = spec
        col = int(horizon == "120")
        daily = defaultdict(dict)
        for i, scores in zip(eligible, group, strict=True):
            require(
                scores["check_utc"] == stamps[i]
                and float(scores["current"]) == rows[i][0]
                and float(scores["lora"]) == rows[i][1 + col],
                "Misaligned archived score",
            )
            q = flow[lag, stamps[i]]
            for arm, value in list(scores.items())[4:]:
                trigger = manifest["triggers"]["current" if arm == "current" else horizon]
                if float(value) >= trigger:
                    daily[arm].setdefault(stamps[i][:10], i)
                if (spec, arm) in ranges:
                    limits = ranges[spec, arm]
                    # Incomplete feature vectors have already reverted to LoRA in scores.csv.
                    outside = q is None or not float(limits["fit_min_cfs"]) <= q <= float(limits["fit_max_cfs"])
                    if float(scores["lora"] if outside else value) >= trigger:
                        daily[arm + "_guard"].setdefault(stamps[i][:10], i)
        raw = [k for k in daily if not k.endswith("_guard")]
        for arm in raw:
            require([stamps[i] for i in daily[arm].values()] == native[spec, arm], "Daily schedule differs")
        for arm in set(daily) - set(raw):
            require(len(daily[arm]) == int(ranges[spec, arm[:-6]]["arm_full"]), "Guarded count differs")
        leads = [r[6 + col] for r in rows]
        events = defaultdict(list)
        for i in eligible:
            if leads[i] > 0:
                events[i + leads[i] // 30].append(i)
        jumps = {
            e
            for e in events
            if max(r[0] for r in rows[e - 5 : e - 1]) <= 60.3 and round(rows[e - 1][0] - rows[e - 2][0], 6) >= 10
        }
        misses = {e for e in jumps if all(rows[i][3 + col] == 0 for i in events[e])}
        require((len(events), len(jumps), len(misses)) == (310, 41, (17, 22)[col]), "Changed cases")

        def evaluate(names):
            choices, quota = match(daily, names, stamps)
            return {k: assess(v, leads, jumps, misses) for k, v in choices.items()}, quota

        # Independently reproduce the older ten-way monthly comparison before narrowing the group.
        original, _ = evaluate(raw)
        for k, (metrics, _) in original.items():
            ref = shared[spec, k]
            require(
                all(
                    metrics[a] == int(ref[b])
                    for a, b in [
                        ("jumps", "jumps"),
                        ("false", "false"),
                        ("unknown", "unknown"),
                        ("all_rises", "detected"),
                        ("repeat", "repeat_hits"),
                    ]
                ),
                "Ten-way result changed",
            )
        for arm in sorted(set(daily) - {"lora", "current"}):
            for refs in (("lora", "current"), ("lora",), ("current",)):
                stats, quota = evaluate((*refs, arm))
                out = dict(
                    lag_h=lag,
                    horizon_min=horizon,
                    target=target,
                    arm=arm,
                    controls="+".join(refs),
                    reviews_each=sum(quota.values()),
                    jan_to_dec="|".join(str(quota.get(f"2025-{m:02}", 0)) for m in range(1, 13)),
                )
                m, hits = stats[arm]
                for name in (arm, "lora", "current"):
                    prefix = "candidate" if name == arm else name
                    values, caught = stats.get(name, ({}, set()))
                    out.update({prefix + "_" + field: values.get(field, "") for field in m})
                    if name == arm:
                        continue
                    out["passes_" + name] = (
                        (
                            m["jumps"] > values["jumps"]
                            and m["false"] <= values["false"]
                            and m["unknown"] <= values["unknown"]
                        )
                        if values
                        else ""
                    )
                    for label, change in (("new", hits - caught), ("lost", caught - hits)):
                        out[label + "_vs_" + name + "_utc"] = (
                            "|".join(stamps[i] for i in sorted(change)) if values else ""
                        )
                yield out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New CSV path")
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[1] / "outputs/Station-replay/upstream")
    args = parser.parse_args()
    table = list(run(args.source))
    require(len(table) == 288, "Incomplete comparison")
    with args.output.open("x", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(table[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(table)
