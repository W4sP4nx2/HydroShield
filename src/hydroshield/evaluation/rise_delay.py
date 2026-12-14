"""Measure lost warning time in the two frozen station replays without refitting."""

import argparse
from collections import Counter
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

LAGS = (0, 15, 30, 45, 60, 90, 120)
STEP = timedelta(minutes=30)


def _clock(site):
    start = datetime.fromisoformat(site["start"])
    rows = site["rows"]
    if start.tzinfo != UTC or not rows or start.second or start.microsecond or start.minute % 15:
        raise ValueError("Expected a UTC station timeline")
    for row in rows:
        if len(row) != 8 or any(
            flag is not None and (type(flag) is not int or flag not in (0, 1, 2)) for flag in row[3:6]
        ):
            raise ValueError("Invalid station decision")
        if row[3] is None:
            if row[1:] != [None] * 7:
                raise ValueError("Incomplete station record")
        elif any(x is None for x in row) or any(
            type(lead) is not int or lead not in (-1, 0, *range(30, h + 1, 30))
            for lead, h in zip(row[6:], (30, 120), strict=True)
        ):
            raise ValueError("Invalid station lead")
    return [start + i * STEP for i in range(len(rows))]


def _schedule(times, flags, delay=0):
    """Preserve order and spend one slot on the first qualifying receipt per UTC date."""
    elapsed = timedelta(minutes=delay)
    selected = {}
    for i, flag in enumerate(flags):
        if flag:
            selected.setdefault((times[i] + elapsed).date(), i)
    slots = list(selected.values())
    if not delay and slots != [i for i, flag in enumerate(flags) if flag == 1]:
        raise ValueError("Daily selections disagree with the original UTC cap")
    return slots


def _assess(slots, times, leads, delay, log=None, key=None):
    seen = set()
    counts = Counter()
    elapsed = timedelta(minutes=delay)
    for i in slots:
        minutes = leads[i]
        crossing = times[i] + timedelta(minutes=minutes) if minutes > 0 else None
        if minutes <= 0:
            outcome = "unknown" if minutes == -1 else "false"
        elif crossing in seen:
            outcome = "repeat"
        else:
            seen.add(crossing)
            outcome = "useful" if minutes > delay else "at_crossing" if minutes == delay else "late"
        counts[outcome] += 1
        if log is not None:
            log.append(
                {
                    **key,
                    "check_utc": times[i].isoformat(),
                    "simulated_receipt_utc": (times[i] + elapsed).isoformat(),
                    "crossing_utc": crossing.isoformat() if crossing else None,
                    "lead_after_delay_min": minutes - delay if crossing else None,
                    "result": outcome,
                }
            )
    return {
        "reviews": len(slots),
        "detected": len(seen),
        **{k: counts[k] for k in ("useful", "at_crossing", "late", "false", "unknown", "repeat")},
    }


def _joint(times, schedules):
    short, long = map(set, schedules)
    merged = short | long
    dates = Counter(times[i].date() for i in merged)
    return {
        "selections": len(short) + len(long),
        "same_time": len(short & long),
        "distinct_times": len(merged),
        "review_days": len(dates),
        "two_review_days": sum(n == 2 for n in dates.values()),
    }


def _monthly(site, times, n, tables):
    """Match by UTC observation month, preserving first selections before scoring."""
    rows = site["rows"]
    selections = {k: [i for i, r in enumerate(rows) if r[col] == 1] for k, col in (("lora", 3 + n), ("current", 5))}
    month = [t.strftime("%Y-%m") for t in times]
    count = [Counter(month[i] for i in slots) for slots in selections.values()]
    quota = count[0] & count[1]
    choices = {}
    for method, slots in selections.items():
        seen = Counter()
        choices[method] = []
        for i in slots:
            m = month[i]
            seen[m] += 1
            kept = seen[m] <= quota[m]
            if kept:
                choices[method].append(i)
            tables["monthly_slots"].append(
                {
                    "station_id": site["id"],
                    "horizon_min": (30, 120)[n],
                    "method": method,
                    "check_utc": times[i].isoformat(),
                    "month_utc": m,
                    "month_budget_each": quota[m],
                    "order_in_month": seen[m],
                    "retained": kept,
                }
            )
    leads = [row[6 + n] for row in rows]
    for method, slots in choices.items():
        for lag in LAGS:
            tables["monthly"].append(
                {
                    "station_id": site["id"],
                    "horizon_min": (30, 120)[n],
                    "method": method,
                    "delay_min": lag,
                    **_assess(slots, times, leads, lag),
                }
            )


def _analyze(site, tables=None):
    times = _clock(site)
    rows = site["rows"]
    useful = {"30": {}, "120": {}}
    joint = []
    for n, h in enumerate((30, 120)):
        if tables is not None:
            _monthly(site, times, n, tables)
        leads = [row[6 + n] for row in rows]
        for method, column in (("lora", 3 + n), ("current", 5)):
            flags = [row[column] for row in rows]
            original = _schedule(times, flags)
            if method == "lora":
                joint.append(original)
            curve = []
            for lag in LAGS:
                if tables is None:
                    curve.append(_assess(original, times, leads, lag)["useful"])
                    continue
                for policy, slots in (("fixed", original), ("receipt_day", _schedule(times, flags, lag))):
                    meta = {
                        "station": site["station"],
                        "station_id": site["id"],
                        "horizon_min": h,
                        "method": method,
                        "delay_min": lag,
                        "policy": policy,
                    }
                    totals = _assess(slots, times, leads, lag, tables["reviews"], meta)
                    tables["sensitivity"].append(
                        {
                            **meta,
                            **totals,
                            "reviews_added": len(set(slots) - set(original)),
                            "reviews_removed": len(set(original) - set(slots)),
                            "receipt_days": len({(times[i] + timedelta(minutes=lag)).date() for i in slots}),
                        }
                    )
                    if policy == "fixed":
                        curve.append(totals["useful"])
            useful[str(h)][method] = curve
    if tables is not None:
        short, long = map(set, joint)
        for i in sorted(short | long):
            tables["joint"].append(
                {
                    "station": site["station"],
                    "station_id": site["id"],
                    "check_utc": times[i].isoformat(),
                    "selected_30m": i in short,
                    "selected_120m": i in long,
                }
            )
    return {"lags_min": list(LAGS), "useful": useful, "joint_lora": _joint(times, joint)}


def delay_summary(site):
    """Distinct first hits that would arrive strictly before the observed crossing, with schedules fixed."""
    return _analyze(site)


def build(outputs: Path, destination: Path):
    """Generate detailed frozen-schedule and receipt-day sensitivity tables offline."""
    from hydroshield.cli import audit_rise_errors as errors

    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    tables = {k: [] for k in ("sensitivity", "reviews", "joint", "monthly", "monthly_slots")}
    stations = {}
    for site, report in errors.load_study(outputs):
        stations[site["id"]] = _analyze(site, tables)
        for r in tables["sensitivity"]:
            if r["station_id"] != site["id"] or r["policy"] != "fixed":
                continue
            reference = report["forecasts"][str(r["horizon_min"])]["methods"][r["method"]]
            if (
                any(r[k] != reference[k] for k in ("reviews", "detected", "false", "unknown"))
                or r["repeat"] != reference["repeated_hits"]
            ):
                raise ValueError("Fixed dispatch differs from the original study")
    with TemporaryDirectory(dir=destination.parent, prefix=".delay-") as tmp:
        root = Path(tmp)
        for name, records in tables.items():
            errors.write_table(root / (name + ".csv"), records)
        errors.write_summary(
            root / "summary.json",
            {
                "scope": "Historical sensitivity with assumed delays. No actual receipt times.",
                "deployment_authorized": False,
                "refitted": False,
                "stations": stations,
                "frozen_sha256": errors.FROZEN,
                "trace_sha256": errors.TRACE,
                "empire_sha256": errors.EMPIRE,
                "external_sha256": errors.REPORT,
                "sha256": {path.name: sha256(path.read_bytes()).hexdigest() for path in root.iterdir()},
            },
        )
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        root.rename(destination)
    return stations


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    build(args.outputs, args.destination)
    print(args.destination)
