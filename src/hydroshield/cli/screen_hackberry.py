"""Offline historical screen. No telemetry, live feed, neural fitting or dispatch."""

import argparse
from datetime import datetime
from pathlib import Path
import shutil
from hydroshield.cli.audit_rise_errors import FROZEN, TRACE, load_study, pinned, write_summary, write_table
from hydroshield.cli.verify_hackberry import audit
from hydroshield.cli.verify_hackberry_pairs import audit as audit_pairs
from hydroshield.cli.verify_hackberry_joins import audit as audit_joins
from hydroshield.evaluation.hackberry_pairs import compare_pairs, ranges, flow_guard, cases
from hydroshield.evaluation.hackberry_compare import schedules
from hydroshield.cli.verify_hackberry_ledgers import audit as audit_ledgers
from hydroshield.evaluation.hackberry_signals import (
    START,
    SPLIT,
    TEST,
    STEP,
    INPUTS,
    ARM,
    read_series,
    digest,
    development,
    prepare,
    features,
    build_fits,
    align,
)
from hydroshield.evaluation.hackberry_compare import PRIOR, make_schedules, study_events, coverage, evaluate

RAW = "bc203d0cc504bccc9a0e1de39ad059894b7806cb33f559991df8c97fefe513f0"
PLAN = "7f7eee01ad987c60b4b43dd84fac49fba8e3369dbc20570cd2cbc1668fff40c9"


def run(data_root, outputs, raw, dest):
    if dest.exists():
        raise FileExistsError(dest)
    planfile = Path(__file__).with_name("hackberry_plan.md")
    if digest(planfile) != PLAN:
        raise ValueError("Plan changed")
    for name, expected in pinned(raw / "inventory.json", RAW).items():
        if digest(raw / name) != expected:
            raise ValueError(f"Archive changed: {name}")
    series = {k: read_series(raw / file, field) for k, (file, field) in INPUTS.items()}
    queues, dev = prepare(data_root, development(raw / "target"))
    site, ref = load_study(outputs)[0]
    rows = site["rows"]
    indices = [i for i, r in enumerate(rows) if r[1] is not None]
    times = [TEST + i * STEP for i in range(len(rows))]
    if (
        len(indices) != 10351
        or any(rows[i][2] is None for i in indices)
        or datetime.fromisoformat(site["start"]) != TEST
        or site["id"] != "USGS-073802512"
    ):
        raise ValueError("Wrong 2025 cohort")
    out = {
        k: []
        for k in (
            "aligned",
            "comparison",
            "scores",
            "coverage",
            "reviews",
            "jumps",
            "pairwise",
            "ranges",
            "flow_guard",
            "pair_jumps",
        )
    }
    fitted = []
    for lag in (1, 4):
        dev_x = [
            features([align(t, series, lag, start) for t in queue])
            for queue, start in zip(queues, (START, SPLIT), strict=True)
        ]
        fits = build_fits(dev_x, dev, site["triggers"])
        fitted.extend(dict(lag_h=lag, horizon_min=h, target=t, arm=a, **f) for (h, t, a), f in fits.items())
        records = [dict(**align(times[i], series, lag, TEST), fnu=rows[i][0]) for i in indices]
        out["aligned"].extend(records)
        x = features(records)
        out["ranges"].extend(ranges({"lag_h": lag}, *dev_x, x))
        guarded = {}
        decisions = {}
        for h in (30, 120):
            for t in ("rise", "jump"):
                decisions[h, t] = make_schedules(site, h, t, indices, times, x, fits)
                _, scores, threshold = decisions[h, t]
                safe, counts = flow_guard(dev_x[0], x, dev[h][2][t], scores)
                guarded[h, t] = (schedules(indices, times, safe, threshold)["native"], counts)
        for h in (30, 120):
            events = study_events(rows, times, h, outputs / "Station-replay/feature-screen/never-triggered.csv")
            meta = {"lag_h": lag, "horizon_min": h}
            out["coverage"].extend(coverage(meta, indices, x, events[2], events[3], events[1]))
            for t in ("rise", "jump"):
                plan, scores, threshold = decisions[h, t]
                key = {**meta, "target": t}
                for j, i in enumerate(indices):
                    out["scores"].append(
                        {**key, "check_utc": times[i].isoformat(), **{a: s[j] for a, s in scores.items()}}
                    )
                out["pairwise"].extend(compare_pairs(key, plan["native"], events, times))
                out["pair_jumps"].extend(cases(key, plan["native"], events, times, records, scores, indices))
                guard, counts = guarded[h, t]
                for row in compare_pairs(key, guard, events, times):
                    if row["arm"] in counts:
                        out["flow_guard"].append({**row, **counts[row["arm"]]})
                evaluate(key, site, indices, times, plan, scores, threshold, x, events, out)
    for row in out["comparison"]:
        if row["policy"] == "native" and row["arm"] in ("current", "lora"):
            expected = ref["forecasts"][str(row["horizon_min"])]["methods"][row["arm"]]
            if any(row[k] != expected[k] for k in ("detected", "false", "unknown", "reviews")):
                raise ValueError("Baseline mismatch")
    dest.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(planfile, dest / "plan.md")
    write_summary(dest / "fits.json", dict(blocks=ARM, checks_2024=list(map(len, queues)), fits=fitted))
    for name, records in out.items():
        write_table(dest / (name + ".csv"), records)
    write_summary(dest / "ledger_validation.json", audit_ledgers(data_root / "data/raw/usgs-073802512-2025", dest))
    write_summary(dest / "join_validation.json", audit_joins(raw, data_root / "data/raw/usgs-073802512-2025", dest))
    write_summary(dest / "pair_validation.json", audit_pairs(data_root / "data/raw/usgs-073802512-2025", dest))
    write_summary(dest / "verification.json", audit(data_root / "data/raw/usgs-073802512-2025", dest))
    from json import dumps

    template = Path(__file__).with_name("hackberry_view.html").read_text()
    payload = {key: out[key] for key in ("pairwise", "pair_jumps", "flow_guard", "coverage")}
    packed = dumps(payload, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    (dest / "explore.html").write_text(template.replace("__PAYLOAD__", packed))
    write_summary(
        dest / "evidence.json",
        {
            "raw_sha256": RAW,
            "frozen_sha256": FROZEN,
            "prior_misses_sha256": PRIOR,
            "trace_sha256": TRACE,
            "triggers": site["triggers"],
            "deployment_authorized": False,
            "neural_weights_changed": False,
            "row_counts": {k: len(v) for k, v in out.items()},
            "sha256": {p.name: digest(p) for p in dest.iterdir()},
        },
    )
    print("Verified", len(out["comparison"]), "comparisons including", len(out["scores"]), "score rows in", dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-root", required=True, type=Path)
    p.add_argument("--outputs", default=Path("outputs"), type=Path)
    p.add_argument("--raw", type=Path)
    p.add_argument("--destination", required=True, type=Path)
    args = p.parse_args()
    run(
        args.data_root,
        args.outputs,
        args.raw or args.data_root / "data/raw/hackberry-upstream-v1",
        args.destination,
    )
