"""Re-create the two-station error ledgers without changing either frozen model."""

import argparse
import csv
from hashlib import sha256
import json
from math import log1p
from pathlib import Path
from tempfile import TemporaryDirectory

from hydroshield.cli.station_packet import REPORT, TRACE
from hydroshield.evaluation.rise_errors import audit
from hydroshield.evaluation.rise_trace import check_trace

EMPIRE = "cd131adbce74d0a2d2e973c25b2d70433dc65175b9b53294f87916ecff996e51"
FROZEN = "16283fb8f268b17000f3415e53ec57681d346aff25b26c41170ae68279292f16"


def pinned(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"Study fingerprint mismatch for {path.name}")
    return json.loads(raw)


def load_study(outputs):
    folder = outputs / "Station-replay"
    trace = pinned(folder / "HydroShield-station-replay.json", TRACE)
    reports = [
        pinned(folder / "HydroShield-external-rise.json", REPORT),
        pinned(outputs / "HydroShield-rise-study.json", EMPIRE),
    ]
    for site, report in zip(trace["stations"], reports, strict=True):
        if (
            site["id"] != report["test_source"]["series"]["monitoring_location_id"]
            or trace["frozen_sha256"] != FROZEN
            or report["frozen_sha256"] != FROZEN
            or trace["slot_minutes"] != 30
            or report["deployment_authorized"] is not False
        ):
            raise ValueError("Unrecognized scope, station or clock")
        check_trace(site, report["forecasts"])
    return list(zip(trace["stations"], reports, strict=True))


def write_table(path, rows):
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_summary(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def verify_scores(site, minutes, run, spec):
    from hydroshield.cli.replay_public_onnx import load_model, score

    engine = load_model(run, f"rise-{minutes}m", spec)
    observations = [r[0] for r in site["rows"]]
    zero_change = {}
    for i, row in enumerate(site["rows"]):
        original = row[1 if minutes == 30 else 2]
        if original is None:
            continue
        level = log1p(row[0])
        values = [level, level - log1p(observations[i - 1]), level - log1p(observations[i - 4])]
        if abs(score(engine, values) - original) > 1e-6:
            raise ValueError("Frozen ONNX scorer did not reproduce the archived score")
        zero_change[i] = score(engine, [level, 0.0, 0.0])
    return zero_change


def missed_cases(site, minutes, events):
    from datetime import datetime, timedelta
    from collections import defaultdict

    lookbacks = defaultdict(list)
    clock = datetime.fromisoformat(site["start"])
    k = int(minutes == 120)
    for i, r in enumerate(site["rows"]):
        lead = r[6 + k]
        if lead and lead > 0:
            check = clock + timedelta(minutes=30 * i)
            key = (check + timedelta(minutes=lead)).isoformat()
            lookbacks[key].append((check.isoformat(), r))
    for event in events:
        for method, other in (("lora", "current"), ("current", "lora")):
            if event[method] not in ("below", "blocked"):
                continue
            checks = lookbacks[event["crossing_utc"]]
            when, row = max(checks, key=lambda pair: pair[1][1 + k if method == "lora" else 0])
            yield {
                **{name: event[name] for name in ("station", "horizon_min", "crossing_utc")},
                "method": method,
                "miss_reason": event[method],
                "other_method": other,
                "other_result": event[other],
                "prior_fnu": event["prior_fnu"],
                "crossing_fnu": event["crossing_fnu"],
                "next_fnu": event["next_fnu"],
                "eligible_checks": len(checks),
                "qualifying_checks": event[method + "_qualifying_checks"],
                "best_check_utc": when,
                "best_check_fnu": row[0],
                "lora_at_best_check": row[1 + k],
                "lora_trigger": event["lora_trigger"],
                "current_trigger_fnu": event["current_trigger_fnu"],
                "blocking_review_utc": event[method + "_prior_review_utc"],
                "blocking_result": event[method + "_prior_result"],
                "other_review_utc": event[other + "_first_review_utc"],
            }


def build(outputs, data_root, destination):
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    run = data_root / "models/usgs-rise-study-v1"
    frozen = pinned(run / "frozen.json", FROZEN)
    summary = {
        "historical_only": True,
        "refitted": False,
        "frozen_sha256": FROZEN,
        "timeline_sha256": TRACE,
        "station_reports_sha256": [REPORT, EMPIRE],
        "stations": {},
    }
    events, reviews, disagreements, misses = [], [], [], []
    for site, report in load_study(outputs):
        item = summary["stations"][site["station"]] = {}
        for minutes in (30, 120):
            m = str(minutes)
            probe = verify_scores(site, minutes, run, frozen["models"][m])
            item[m], results, picks, diff = audit(site, minutes, report["forecasts"][m], probe)
            events.extend(results)
            misses.extend(missed_cases(site, minutes, results))
            reviews.extend(picks)
            disagreements.extend(diff)
    tables = {
        "missed-rises": misses,
        "false-reviews": [x for x in reviews if x["window"] == "false"],
        "all-crossings": events,
        "all-reviews": reviews,
        "trigger-disagreements": disagreements,
    }
    summary["rows"] = {name: len(rows) for name, rows in tables.items()}
    with TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp)
        for name, records in tables.items():
            write_table(stage / (name + ".csv"), records)
        write_summary(stage / "audit.json", summary)
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        stage.rename(destination)
    return summary["rows"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    print(build(args.outputs, args.data_root, args.destination))
