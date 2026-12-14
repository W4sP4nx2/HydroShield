"""Recount native schedules for the monthly Hackberry replay and a shared-day sensitivity."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
import csv
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "outputs" / "Station-replay" / "upstream"
MANIFEST = "d086e9d9d443bf3f5792bbcd266edc07b47e65b0c180176ecbf42ee415f6746b"
MATCHED = "82bfb9fe09c0c01c9f26ca09ae0f9437f33d23d3474e1822fb4a8097002fe3ad"


def check(condition):
    if not condition:
        raise ValueError("Upstream data or review totals changed")


def read(path):
    with path.open(newline="") as f:
        yield from csv.DictReader(f)


def write(path, rows):
    with path.open("x", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def native(root, name):
    for r in read(root / name):
        if r["policy"] == "native" and r["target"] == "rise":
            yield r


def choose(daily, names, mode):
    dates = {k: set(daily[k]) for k in names}
    if mode == "shared_days":
        common = sorted(set.intersection(*dates.values()))
        return {k: [daily[k][day] for day in common] for k in names}
    by_month = {k: defaultdict(list) for k in names}
    for k in names:
        for day in sorted(dates[k]):
            by_month[k][day[:7]].append(daily[k][day])
    months = sorted(set.union(*(set(v) for v in by_month.values())))
    slots = {m: min(len(by_month[k][m]) for k in names) for m in months}
    return {k: [r for m in months for r in by_month[k][m][: slots[m]]] for k in names}


def evaluate(records, jumps):
    tally = Counter()
    seen = {}
    statuses = {}
    for row in records:
        when = row["crossing_utc"]
        if when:
            result = (
                "repeat" if when in seen else "jump" if when in jumps else "other_rise"
            )
            seen.setdefault(when, row)
        else:
            result = row["result"]
            check(result in {"false", "unknown"})
        statuses[row["check_utc"]] = result
        tally[result] += 1
    metrics = dict(
        jumps=tally["jump"],
        early_jumps=sum(
            int(seen[t]["lead_min"]) >= 60 for t in jumps.keys() & seen.keys()
        ),
        all_rises=len(seen),
        false=tally["false"],
        unknown=tally["unknown"],
        repeat=tally["repeat"],
    )
    check(
        sum(metrics[k] for k in ("all_rises", "false", "unknown", "repeat"))
        == len(records)
    )
    return metrics, seen, statuses


def guarded(root, daily, aligned, index):
    trace = (root.parent / "HydroShield-station-replay.json").read_bytes()
    check(sha256(trace).hexdigest() == index["trace_sha256"])
    station = next(
        s for s in json.loads(trace)["stations"] if s["id"] == "USGS-073802512"
    )
    start = datetime.fromisoformat(station["start"])
    rows = station["rows"]
    bounds = {
        (r["lag_h"], r["horizon_min"], r["arm"]): r
        for r in read(root / "flow_guard.csv")
        if r["reference"] == "lora" and r["target"] == "rise"
    }
    for s in read(root / "scores.csv"):
        if s["target"] != "rise":
            continue
        lag, h, t = s["lag_h"], s["horizon_min"], s["check_utc"]
        value = aligned[lag, t]["flow_cfs"]
        for arm in ("flow", "hydro", "all_gao", "all_nbg"):
            bound = bounds[lag, h, arm]
            usable = value and float(bound["fit_min_cfs"]) <= float(value) <= float(
                bound["fit_max_cfs"]
            )
            score = float(s[arm] if usable else s["lora"])
            day = t[:10]
            flagged = daily[lag, h][arm + "_guard"]
            if day in flagged or score < index["triggers"][h]:
                continue
            when = datetime.fromisoformat(t)
            pos = int((when - start).total_seconds() // 1800)
            lead = rows[pos][6 + int(h == "120")]
            flagged[day] = dict(
                check_utc=t,
                lead_min=lead if lead > 0 else "",
                crossing_utc=(when + timedelta(minutes=lead)).isoformat()
                if lead > 0
                else "",
                result="unknown" if lead < 0 else "false" if lead == 0 else "rise",
            )
    for (lag, h, arm), r in bounds.items():
        check(len(daily[lag, h][arm + "_guard"]) == int(r["arm_full"]))


def run(root, destination):
    index = (root / "evidence.json").read_bytes()
    check(sha256(index).hexdigest() == MANIFEST)
    for name in (
        "reviews.csv",
        "jumps.csv",
        "aligned.csv",
        "flow_guard.csv",
        "scores.csv",
    ):
        check(
            sha256((root / name).read_bytes()).hexdigest()
            == json.loads(index)["sha256"][name]
        )
    path = root / "monthly/matched.csv"
    check(sha256(path.read_bytes()).hexdigest() == MATCHED)
    aligned = {(r["lag_h"], r["check_utc"]): r for r in read(root / "aligned.csv")}
    daily = defaultdict(lambda: defaultdict(dict))
    for row in native(root, "reviews.csv"):
        dates = daily[row["lag_h"], row["horizon_min"]][row["arm"]]
        day = row["check_utc"][:10]
        check(day not in dates)
        dates[day] = row
    guarded(root, daily, aligned, json.loads(index))
    jumps = defaultdict(dict)
    for r in native(root, "jumps.csv"):
        if r["arm"] == "lora" and r["lag_h"] == "1":
            jumps[r["horizon_min"]][r["crossing_utc"]] = r
    check(len(jumps["30"]) == 41 and jumps["30"].keys() == jumps["120"].keys())
    totals, details, ledger = [], [], []
    for target in read(path):
        if target["target"] != "rise" or target["controls"] != "lora+current":
            continue
        lag = target["lag_h"]
        h, arm = target["horizon_min"], target["arm"]
        names = {"lora": "lora", "current": "current", "candidate": arm}
        for mode in ("monthly", "shared_days"):
            selections = choose(daily[lag, h], names.values(), mode)
            size = len(selections[arm])
            check(all(len(group) == size for group in selections.values()))
            spec = dict(
                lag_h=lag, horizon_min=h, arm=arm, match=mode, reviews_each=size
            )
            record = dict(spec)
            events = {}
            flags = {}
            for label, k in names.items():
                metrics, events[label], flags[label] = evaluate(selections[k], jumps[h])
                for key, value in metrics.items():
                    field = f"{label}_{key}"
                    record[field] = value
                    if mode == "monthly":
                        check(
                            value == int(target[field])
                            and size == int(target["reviews_each"])
                        )
            for comparator in ("lora", "current"):
                record["passes_" + comparator] = (
                    record["candidate_jumps"] > record[comparator + "_jumps"]
                    and record["candidate_false"] <= record[comparator + "_false"]
                    and record["candidate_unknown"] <= record[comparator + "_unknown"]
                )
            totals.append(record)
            if (h, arm) not in (
                ("30", "hydro"),
                ("30", "hydro_guard"),
                ("30", "all_nbg_guard"),
                ("120", "level"),
            ):
                continue
            for when, r in sorted(jumps[h].items()):
                result = {
                    **spec,
                    **{
                        k: r[k]
                        for k in (
                            "crossing_utc",
                            "prior_fnu",
                            "step_fnu",
                            "crossing_fnu",
                            "original_never_triggered",
                        )
                    },
                }
                for name in names:
                    hit = events[name].get(when, {})
                    result[name + "_lead_min"] = hit.get("lead_min", "")
                    result[name + "_review_utc"] = hit.get("check_utc", "")
                details.append(result)
            for t in sorted(set.union(*(set(d) for d in flags.values()))):
                entry = {
                    **spec,
                    "check_utc": t,
                    **{k: v.get(t, "") for k, v in flags.items()},
                }
                for k in (
                    "fnu",
                    "level_observed_utc",
                    "level_ft",
                    "flow_observed_utc",
                    "flow_cfs",
                    "gao_observed_utc",
                    "gao_6h_mm",
                    "nbg_observed_utc",
                    "nbg_6h_mm",
                ):
                    entry[k] = aligned[lag, t][k]
                ledger.append(entry)
    check(len(totals) == 96 and len(details) == 656)
    destination.mkdir(exist_ok=False)
    for name, rows in (
        ("day_check.csv", totals),
        ("cases.csv", details),
        ("review_times.csv", ledger),
    ):
        write(destination / name, rows)
    print(
        "Verified 48 monthly results against native or guarded schedules and compared 48 shared-day schedules."
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--source", type=Path, default=ROOT)
    args = parser.parse_args()
    run(args.source, args.destination)
