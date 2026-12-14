"""Replay frozen rise forecasts on a complete UTC half-hour grid for the explorer."""

from datetime import UTC, datetime, timedelta
from math import isfinite
from pathlib import Path

import numpy as np

from hydroshield.cli.replay_public_onnx import load_model, score
from hydroshield.evaluation.rise_replay import (
    STEP, Origin, dispatch, observed_crossings, origins, outcome,
)


HORIZONS = ("30", "120")


def _check_grid(readings: dict[datetime, float]) -> datetime:
    if not readings or any(at.tzinfo != UTC for at in readings):
        raise ValueError("Expected a nonempty UTC reading series")
    start = min(readings)
    if start.second or start.microsecond or any((at - start) % STEP for at in readings):
        raise ValueError("Expected a single half-hour observation grid")
    return start


def _decisions(queue: list[Origin], values: list[float], trigger: float) -> list[int]:
    selected = set(dispatch(queue, np.asarray(values), trigger))
    return [1 if i in selected else 2 if value >= trigger else 0 for i, value in enumerate(values)]


def _lead(at: datetime, readings: dict, cutoff: float, horizon: str) -> int:
    label = outcome(at, readings, cutoff, int(horizon))
    if not label.known:
        return -1
    if label.crossing is None:
        return 0
    return (label.crossing - at) // timedelta(minutes=1)


def build_trace(readings: dict[datetime, float], frozen: dict, run: Path) -> dict:
    """Encode FNU, two scores, three review decisions, then two observed lead times."""
    start = _check_grid(readings)
    cutoff = frozen["cutoff_fnu"]
    models = frozen["models"]
    triggers = {h: models[h]["triggers"]["lora"] for h in HORIZONS}
    triggers["current"] = models["30"]["triggers"]["current"]
    if triggers["current"] != models["120"]["triggers"]["current"]:
        raise ValueError("The two forecast horizons must share the current FNU trigger")
    queue = origins(readings, cutoff)
    values = {"current": [row.current for row in queue]}
    for h in HORIZONS:
        session = load_model(run, f"rise-{h}m", models[h])
        values[h] = [score(session, row.features) for row in queue]
    decisions = {name: _decisions(queue, values[name], trigger) for name, trigger in triggers.items()}
    rows = [
        [readings.get(start + step * STEP)] + [None] * 7
        for step in range((max(readings) - start) // STEP + 1)
    ]
    for i, origin in enumerate(queue):
        rows[(origin.at - start) // STEP] = [
            origin.current, values["30"][i], values["120"][i],
            decisions["30"][i], decisions["120"][i], decisions["current"][i],
            _lead(origin.at, readings, cutoff, "30"), _lead(origin.at, readings, cutoff, "120"),
        ]
    return {
        "start": start.isoformat(), "rows": rows, "cutoff_fnu": cutoff, "triggers": triggers,
        "trained_at_utc": {h: models[h]["training_completed_at_utc"] for h in HORIZONS},
    }


def _require_counts(actual: dict, expected: dict) -> None:
    for key, value in actual.items():
        if value != expected.get(key):
            raise ValueError(f"Rise trace differs from the study for {key}")


def check_trace(trace: dict, forecasts: dict) -> None:
    """Verify the encoded grid and both dispatch streams against the study totals."""
    start = datetime.fromisoformat(trace["start"])
    rows = trace["rows"]
    if not rows or any(len(row) != 8 for row in rows) or rows[0][0] is None or rows[-1][0] is None:
        raise ValueError("Malformed rise trace grid")
    readings = {start + i * STEP: row[0] for i, row in enumerate(rows) if row[0] is not None}
    _check_grid(readings)
    cutoff = trace["cutoff_fnu"]
    queue = origins(readings, cutoff)
    eligible = {(origin.at - start) // STEP for origin in queue}
    if any(row[1:] != [None] * 7 for i, row in enumerate(rows) if i not in eligible):
        raise ValueError("Ineligible origin contains a forecast or outcome")
    active = [rows[(origin.at - start) // STEP] for origin in queue]
    total = len(observed_crossings(readings, cutoff))
    for index, horizon in enumerate(HORIZONS):
        expected = forecasts[horizon]
        leads = [row[6 + index] for row in active]
        if leads != [_lead(origin.at, readings, cutoff, horizon) for origin in queue]:
            raise ValueError("Rise trace labels differ from observed crossings")
        crossings = {
            origin.at + timedelta(minutes=lead) for origin, lead in zip(queue, leads, strict=True)
            if lead > 0
        }
        _require_counts({
            "eligible_origins": len(queue), "eligible_days": len({row.at.date() for row in queue}),
            "observed_crossings": total, "eligible_crossings": len(crossings),
            "unreachable_crossings": total - len(crossings),
            "unknown_windows": leads.count(-1), "positive_windows": sum(v > 0 for v in leads),
        }, expected)
        for name, key, value_col, decision_col in (
            ("lora", horizon, 1 + index, 3 + index), ("current", "current", 0, 5),
        ):
            trigger = trace["triggers"][key]
            scores = [row[value_col] for row in active]
            if any(v is None or not isfinite(v) or (name == "lora" and not 0 <= v <= 1) for v in scores):
                raise ValueError("Invalid score at an eligible origin")
            decisions = [row[decision_col] for row in active]
            if decisions != _decisions(queue, scores, trigger):
                raise ValueError("Rise trace dispatch differs from the chronological policy")
            selected = [i for i, decision in enumerate(decisions) if decision == 1]
            hits = [queue[i].at + timedelta(minutes=leads[i]) for i in selected if leads[i] > 0]
            detected = len(set(hits))
            _require_counts({
                "trigger": trigger, "reviews": len(selected), "detected": detected,
                "missed": len(crossings) - detected, "repeated_hits": len(hits) - detected,
                "false": sum(leads[i] == 0 for i in selected),
                "unknown": sum(leads[i] == -1 for i in selected),
            }, expected["methods"][name])
