"""Exploratory cross-check of frozen upstream score streams under one daily slot.

No learning or model selection. Run with the project tests directory on sys.path.
"""
import argparse
from collections import defaultdict
import csv
import io
import json
from pathlib import Path

from verify_upstream_monthly import EVIDENCE, assess, match, read, require, verify

BASE = Path(__file__).resolve().parents[1] / "outputs/Station-replay"
GRID = "10fe322c98a4509885f3db5d3e91b4b628836949d3142cc0835d906c4905ebe6"
REVIEWS = "37567baa2cdb78becade601c130a82c5d858009c58c4ff0db5101cef6145b89b"
CONTROL = ("both", "current", "logistic")


def load_inputs(base):
    root = base / "upstream"
    verify(root / "evidence.json", EVIDENCE)
    meta = json.loads((root / "evidence.json").read_text())
    for name in ("scores.csv", "aligned.csv", "flow_guard.csv"):
        verify(root / name, meta["sha256"][name])
    trace = base / "HydroShield-station-replay.json"
    verify(trace, meta["trace_sha256"])
    site, = [s for s in json.loads(trace.read_text())["stations"] if s["id"] == "USGS-073802512"]
    rows = site["rows"]
    verify(base / "shared/grid.csv", GRID)
    verify(base / "shared/reviews.csv", REVIEWS)
    stamps = [r["at_utc"] for r in read(base / "shared/grid.csv") if r["cohort"] == "hackberry_2025"]
    index = {t: i for i, t in enumerate(stamps)}
    eligible = {i for i, row in enumerate(rows) if row[3] is not None}
    require(len(eligible) == 10351 and len(index) == len(rows), "Changed clock")
    daily = defaultdict(dict)
    for r in read(base / "shared/reviews.csv"):
        if (r["cohort"], r["delay_min"], r["policy"]) == ("hackberry_2025", "0", "native"):
            daily[r["method"]][r["at_utc"][:10]] = index[r["at_utc"]]
    scores = defaultdict(dict)
    for r in read(root / "scores.csv"):
        if r["target"] != "rise":
            continue
        h = r["horizon_min"]
        i = index[r["check_utc"]]
        require(float(r["lora"]) == rows[i][1 + int(h == "120")], "Unaligned archive")
        scores[r["lag_h"], h][i] = r
    flow = {(r["lag_h"], index[r["check_utc"]]): r["flow_cfs"] for r in read(root / "aligned.csv")}
    limits = {(r["lag_h"], r["horizon_min"], r["arm"]):
              (float(r["fit_min_cfs"]), float(r["fit_max_cfs"]))
              for r in read(root / "flow_guard.csv") if r["target"] == "rise" and r["reference"] == "lora"}
    return rows, stamps, eligible, daily, scores, flow, limits, meta["triggers"]


def replay(base):
    rows, stamps, eligible, daily, scores, flow, limits, triggers = load_inputs(base)
    jumps = {i + 1 for i in eligible if rows[i][6] == 30 and max(r[0] for r in rows[i-4:i+1]) <= 60.3
             and round(rows[i][0] - rows[i-1][0], 6) >= 10}
    require(len(jumps) == 41, "Changed subgroup")
    for lag in ("1", "4"):
        require(all(set(scores[lag, h]) == eligible for h in ("30", "120")), "Missing check")
        for arm in ("lora", "level", "mud", "flow", "gao", "nbg", "hydro", "all_gao", "all_nbg"):
            for guard in (False, True) if (lag, "30", arm) in limits else (False,):
                schedule = {}
                for i in sorted(eligible):
                    for h in ("30", "120"):
                        r = scores[lag, h][i]
                        value = float(r[arm])
                        if guard:
                            low, high = limits[lag, h, arm]
                            q = flow[lag, i]
                            if not q or not low <= float(q) <= high:
                                value = float(r["lora"])
                        if value >= triggers[h]:
                            schedule.setdefault(stamps[i][:10], i)
                if arm == "lora":
                    require(schedule == daily["both"], "Control replay mismatch")
                    continue
                methods = (*CONTROL, "candidate")
                choices, quota = match(dict(daily, candidate=schedule), methods, stamps)
                for column, horizon in enumerate((30, 120)):
                    leads = [r[6 + column] for r in rows]
                    stats = {k: assess(v, leads, jumps, set()) for k, v in choices.items()}
                    candidate, hits = stats["candidate"]
                    result = dict(lag_h=lag, arm=arm + ("_guard" if guard else ""), horizon_min=horizon,
                                  daily_reviews=len(schedule), matched_each=sum(quota.values()),
                                  jan_to_dec="|".join(str(quota.get(f"2025-{m:02}", 0)) for m in range(1, 13)))
                    for key in ("candidate", *CONTROL):
                        values, caught = stats[key]
                        result.update({key + "_" + field: n for field, n in values.items() if field != "original_misses"})
                        if key == "candidate":
                            continue
                        result["new_vs_" + key] = "|".join(stamps[i] for i in sorted(hits - caught))
                        result["lost_vs_" + key] = "|".join(stamps[i] for i in sorted(caught - hits))
                        result["passes_" + key] = (candidate["jumps"] > values["jumps"]
                            and candidate["false"] <= values["false"] and candidate["unknown"] <= values["unknown"])
                    result["passes_all"] = all(result["passes_" + k] for k in CONTROL)
                    result["preserves_rises"] = all(candidate["all_rises"] >= stats[k][0]["all_rises"] for k in CONTROL)
                    yield result


def render(base=BASE):
    rows = list(replay(base))
    require(len(rows) == 48, "Missing comparison")
    data = io.StringIO()
    writer = csv.DictWriter(data, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return data.getvalue()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path)
    opt = p.parse_args()
    body = render()
    if opt.output:
        with opt.output.open("x", newline="") as f:
            f.write(body)
    else:
        require(body.encode() == (BASE / "shared/upstream.csv").read_bytes(), "Shared comparison changed")
        print("Verified all 48 upstream comparisons.")
