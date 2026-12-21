"""Offline historical review using the production Rust function. See ADR-026."""

import argparse
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
from tempfile import TemporaryDirectory

from backend.cluster.regional_monitor import CADENCE, ROOT, SOURCE
from scripts import regional_archive as archive

ADAPTER = SOURCE.with_name("regional_replay.rs")
PIN = "f22adc4824bc070908e63845846a4a1b710f299bf75d6834a5e0b140cc3a7f8a"
BATCH_PIN = "8f8fdbc80fa5a9b0a9abc2dfb9feb52f96e1bab240e11dec9aabe6b52a3f1b21"
HORIZON = timedelta(hours=12)
OUTPUT = ROOT / "frontend/demo/regional-validation.js"


def compile_rules(folder):
    for path, pin in [(SOURCE, PIN), (ADAPTER, BATCH_PIN)]:
        if sha256(path.read_bytes()).hexdigest() != pin:
            raise ValueError("Review changed Rust source before replay")
    exe = Path(folder) / "replay"
    subprocess.run(
        ["rustc", "--edition=2024", "-O", ADAPTER, "-o", exe], check=True, timeout=90
    )
    return exe


def replay(binary, city, readings):
    """Each input consists only of that time's measurement and fixed station parameters."""
    step = CADENCE[city]
    times = sorted(readings)
    payload = []
    last = None
    for t in times:
        if last and t - last != timedelta(seconds=step):
            payload.append("-")
        payload.append(f"{readings[t]} {archive.BANDS[city]} {step}")
        last = t
    result = subprocess.run(
        [binary],
        text=True,
        input="\n".join(payload),
        capture_output=True,
        timeout=15,
        env={"LANG": "C"},
        check=True,
    )
    signals = result.stdout.splitlines()
    if len(signals) != len(times) or set(signals) - {"rising", "reached", "observe"}:
        raise ValueError("Invalid Rust response")
    return dict(zip(times, signals, strict=True))


def stamp(t):
    return t.isoformat(" ", timespec="minutes") if t else None


def score_event(city, event, readings, signals, *, control=False):
    date, place, source = event
    end = datetime.fromisoformat(date)
    step = timedelta(seconds=CADENCE[city])
    start = end - HORIZON
    # A street report need not land exactly on the station's time grid.
    first = start + (-timedelta(minutes=start.minute)) % step
    slots = [first + i * step for i in range(HORIZON // step)]
    observed = [t for t in slots if t in readings]
    full = (
        len(observed) == len(slots)
        and first - step in readings
        and first - 2 * step in readings
    )

    def score(accept):
        origin = next((t for t in observed if signals[t] in accept), None)
        if origin is None:
            return dict(result=("quiet" if control else "miss") if full else "unknown")
        return dict(
            result="false" if control else "hit",
            origin=stamp(origin),
            stage_mm=readings[origin],
            rule=signals[origin],
            ongoing=origin == first and signals.get(first - step) in accept,
            lead_min=None if control else int((end - origin).total_seconds() / 60),
        )

    return dict(
        at=date,
        label=place,
        source=source,
        control=control,
        observed=len(observed),
        expected=len(slots),
        complete=full,
        rust=score({"rising", "reached"}),
        baseline=score({"reached"}),
        at_event=signals.get(end),
    )


def rise_check(city, readings, signals):
    """Gauge proxy. Never label a street or a city dry using gauge absence."""
    step = timedelta(seconds=CADENCE[city])
    episodes = []
    last = None
    for at in sorted(t for t, s in signals.items() if s == "rising"):
        if last and at - last <= HORIZON:
            last = at
            continue
        last = at
        follow = [at + i * step for i in range(1, HORIZON // step + 1)]
        if any(t in readings and readings[t] >= archive.BANDS[city] for t in follow):
            result = "crossed"
        elif all(t in readings for t in follow):
            result = "unconfirmed"
        else:
            result = "unknown"
        episodes.append(dict(first=stamp(at), result=result))
    return {
        key: sum(row["result"] == key for row in episodes)
        for key in ("crossed", "unconfirmed", "unknown")
    }


def summary(rows, method):
    scores = [r[method] for r in rows if not r["control"]]
    controls = [r[method] for r in rows if r["control"]]
    leads = [s["lead_min"] for s in scores if s["result"] == "hit"]
    return dict(
        hits=len(leads),
        misses=sum(s["result"] == "miss" for s in scores),
        unknown=sum(s["result"] == "unknown" for s in scores),
        median_minutes=median(leads) if leads else None,
        controls=sum(s["result"] != "unknown" for s in controls),
        false_alarms=sum(s["result"] == "false" for s in controls)
        if any(s["result"] != "unknown" for s in controls)
        else None,
    )


def benchmark(folder=archive.CACHE, fetch=False):
    data, coverage = archive.load(folder, fetch)
    report = {}
    with TemporaryDirectory() as temp:
        binary = compile_rules(temp)
        for city, events in archive.EVENTS.items():
            levels = data[city]
            flags = replay(binary, city, levels)
            cases = [score_event(city, e, levels, flags) for e in events]
            if city == "br":
                cases.append(
                    score_event(city, archive.CONTROL, levels, flags, control=True)
                )
            report[city] = dict(
                cases=cases,
                coverage=coverage[city],
                rust=summary(cases, "rust"),
                baseline=summary(cases, "baseline"),
                reference_mm=archive.BANDS[city],
                rises=rise_check(city, levels, flags) if city != "br" else None,
                untimed=archive.UNTIMED if city == "bkk" else [],
            )
    # All external links are public reports. No raw station feeds enter the UI.
    return dict(rules=PIN, horizon_hours=12, cities=report, sources=archive.SOURCES)


def render(report):
    return (
        "'use strict';\n// Offline aggregate. Regenerate with python -m scripts.benchmark_regional\n"
        "window.HydroShieldValidation = "
        + json.dumps(
            report,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + ";\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--download", action="store_true", help="fetch missing pinned monthly inputs"
    )
    parser.add_argument(
        "--write", action="store_true", help="write a candidate snapshot under tmp/"
    )
    args = parser.parse_args()
    report = benchmark(fetch=args.download)
    payload = render(report)
    if args.write:
        candidate = ROOT / "tmp" / OUTPUT.name
        candidate.parent.mkdir(exist_ok=True)
        candidate.write_text(payload)
        print(f"Review {candidate} before updating the public source snapshot")
    elif OUTPUT.read_text() != payload:
        raise ValueError("Stored regional metrics differ from the frozen replay")
    for city, stats in report["cities"].items():
        print(city, stats["rust"], stats["rises"])


if __name__ == "__main__":
    main()
