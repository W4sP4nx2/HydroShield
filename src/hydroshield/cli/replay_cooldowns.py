"""Compare episode cooldowns with the frozen USGS daily policy under equal review counts."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from hydroshield.cli.audit_rise_errors import EMPIRE, FROZEN, REPORT, TRACE, load_study, write_summary, write_table
from hydroshield.evaluation.episode_cooldown import HOURS, compare, outcomes


def logs(site, scope, plans, native, times, leads):
    """Write the full decision trail, including changed events and every charged review."""

    def iso(i):
        return times[i].isoformat() if i is not None else ""

    episodes = set(native)
    for pair in plans.values():
        for indices in pair:
            episodes.update(indices)
    selection = {name: (set(a), set(b)) for name, (a, b) in plans.items()}
    records, events = [], []
    score_col = 1 + int(scope["horizon_min"] == 120) if scope["method"] == "lora" else 0
    raw = set(native)
    for i in sorted(episodes):
        result = "unknown" if leads[i] == -1 else "false" if leads[i] == 0 else "hit"
        row = {
            **scope,
            "check_utc": iso(i),
            "reading_fnu": site["rows"][i][0],
            "score_or_fnu": site["rows"][i][score_col],
            "window": result,
            "crossing_utc": iso(i + leads[i] // 30) if leads[i] > 0 else "",
            "native_episode": int(i in raw),
        }
        for name, (before, after) in selection.items():
            row[name + "_daily"] = int(i in before)
            row[name + "_episode"] = int(i in after)
        records.append(row)
    for name, (before, after) in plans.items():
        a = outcomes(before, leads)[0]
        b = outcomes(after, leads)[0]
        for event in sorted(a.keys() | b.keys()):
            if a.get(event) == b.get(event):
                continue
            change = "recovered" if event not in a else "lost" if event not in b else "timing_changed"
            events.append(
                {
                    **scope,
                    "comparison": name,
                    "change": change,
                    "crossing_utc": iso(event),
                    "crossing_fnu": site["rows"][event][0],
                    "daily_check_utc": iso(a.get(event)),
                    "episode_check_utc": iso(b.get(event)),
                }
            )
    return records, events


def build(outputs, destination):
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    tables = {key: [] for key in ("chronological", "full-budget", "common-budget", "review-log", "changed-rises")}
    for site, report in load_study(outputs):
        for minutes in (30, 120):
            reference = report["forecasts"][str(minutes)]
            for method in ("lora", "current"):
                for result in compare(site, minutes, method, reference):
                    scope, online, historical, shared, plans, native, times, leads = result
                    tables["chronological"].append(online)
                    tables["full-budget"].append(historical)
                    tables["common-budget"].append(shared)
                    records, changed = logs(site, scope, plans, native, times, leads)
                    tables["review-log"].extend(records)
                    tables["changed-rises"].extend(changed)
    meta = {
        "scope": "Exploratory 2025 USGS sensor replay on previously inspected records",
        "deployment_authorized": False,
        "refitted": False,
        "triggers_changed": False,
        "timeline_sha256": TRACE,
        "models_sha256": FROZEN,
        "reports_sha256": [REPORT, EMPIRE],
        "horizons_minutes": [30, 120],
        "cooldowns_hours": HOURS,
        "station_clock": "UTC",
        "episode": "First eligible qualifying slot after a nonqualifying or unavailable slot.",
        "cooldown": "Elapsed from last accepted start, inclusive at expiry. Suppressed episodes never restart the timer.",
        "chronological": "Issue one credit on first qualifying slot each UTC day. Carry unspent credits. Compare the first equal number of actual selections on both streams.",
        "full_budget": "Keep the original number of daily reviews. Sample the native stream uniformly in candidate order at all phases. Midpoint case in review-log.",
        "common_budget": "Use smaller daily count across methods for each site and horizon. Same sampling on each stream.",
        "sampling": "Full and common budget comparisons use archive counts. Slot index floor((j*N+phase)/B), j=0..B-1. Midpoint phase floor(N/2). Every integer phase from 0 to N-1 for sensitivity.",
        "interval": "Paired 95 percent descriptive intervals, 2000 seven-day block resamples over calendar 2025, seed 42. Detections on crossing date. False reviews on selection date.",
        "accounting": "Repeat hits use a review and earn no additional credit. Unknown outcomes consume a review.",
        "files": {},
    }
    with TemporaryDirectory(dir=destination.parent) as scratch:
        target = Path(scratch)
        for key, rows in tables.items():
            path = target / (key + ".csv")
            write_table(path, rows)
            meta["files"][path.name] = {"sha256": sha256(path.read_bytes()).hexdigest(), "rows": len(rows)}
        template = Path(__file__).with_name("cooldown_report.html").read_text(encoding="utf-8")
        payload = {key:rows for key,rows in tables.items() if key != "review-log"}
        content = json.dumps(payload, separators=(",",":"), allow_nan=False).replace("<", "\\u003c")
        if template.count("__TABLE_PAYLOAD__") != 1:
            raise ValueError("Missing comparison template")
        report = target / "comparison.html"
        report.write_text(template.replace("__TABLE_PAYLOAD__", content), encoding="utf-8")
        meta["files"][report.name] = {"sha256": sha256(report.read_bytes()).hexdigest()}
        write_summary(target / "protocol.json", meta)
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        target.rename(destination)
    return {key: len(rows) for key, rows in tables.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    print(build(args.outputs, args.destination))
