"""The historical explorer must reconcile with the frozen study's UTC policy."""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

from hydroshield.evaluation import rise_trace
from hydroshield.evaluation.rise_replay import METHODS, STEP, origins, replay


START = datetime(2025, 1, 1, 21, 30, tzinfo=UTC)
TRAINED = "2026-01-01T12:00:00+00:00"
SCORES = {"30": 0.9123456789123456, "120": 0.8}


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(rise_trace, "load_model", lambda run, name, model: name[5:-1])
    monkeypatch.setattr(rise_trace, "score", lambda session, features: SCORES[session])
    return {
        "cutoff_fnu": 10.0,
        "models": {
            h: {"triggers": {"lora": score, "current": 5.0}, "training_completed_at_utc": TRAINED}
            for h, score in SCORES.items()
        },
    }


def series(values, start=START):
    return {start + i * STEP: float(v) for i, v in enumerate(values) if v is not None}


def study(readings):
    queue = origins(readings, 10)
    results = {}
    for h, score in SCORES.items():
        scores = dict.fromkeys(METHODS, np.full(len(queue), score))
        scores["current"] = np.array([row.current for row in queue])
        triggers = dict.fromkeys(METHODS, score)
        triggers["current"] = 5
        results[h] = replay(readings, 10, int(h), queue, scores, triggers)
    return results


def test_midnight_resets_budget_and_repeated_target_counts_once(frozen):
    readings = series([5] * 5 + [10, 11])
    trace = rise_trace.build_trace(dict(reversed(list(readings.items()))), frozen, Path("."))
    assert trace["start"] == START.isoformat()
    assert trace["triggers"] == {**SCORES, "current": 5}
    assert trace["trained_at_utc"] == dict.fromkeys(SCORES, TRAINED)
    assert trace["cutoff_fnu"] == 10
    assert trace["rows"][:4] == [[5] + [None] * 7] * 4
    assert trace["rows"][4:] == [
        [5, SCORES["30"], SCORES["120"], 1, 1, 1, 0, 60],
        [10, SCORES["30"], SCORES["120"], 1, 1, 1, 30, 30],
        [11] + [None] * 7,
    ]
    forecasts = study(readings)
    assert forecasts["120"]["methods"]["lora"]["repeated_hits"] == 1
    rise_trace.check_trace(trace, forecasts)


def test_gap_charges_unknown_and_requires_new_history(frozen):
    readings = series([5] * 5 + [None] + [5] * 6, START + 5 * STEP)
    trace = rise_trace.build_trace(readings, frozen, Path("."))
    rows = trace["rows"]
    assert len(rows) == 12
    assert rows[4][3:] == [1, 1, 1, -1, -1]
    assert rows[5] == [None] * 8
    assert rows[6:10] == [[5] + [None] * 7] * 4
    assert rows[10][3:] == [2, 2, 2, 0, -1]
    assert rows[11][3:] == [2, 2, 2, -1, -1]
    rise_trace.check_trace(trace, study(readings))


def test_below_trigger_preserves_budget(frozen):
    frozen["models"]["30"]["triggers"]["lora"] = 0.95
    readings = series([4] * 5 + [5], START + 5 * STEP)
    rows = rise_trace.build_trace(readings, frozen, Path("."))["rows"]
    assert rows[4][3:6] == [0, 1, 0]
    assert rows[5][3:6] == [0, 2, 1]


@pytest.mark.parametrize("readings", [
    {}, {START.replace(tzinfo=None): 5}, {START.astimezone(timezone(timedelta(hours=1))): 5},
    {START: 4, START + timedelta(minutes=31): 5}, {START.replace(second=1): 4},
])
def test_invalid_clock_or_grid(frozen, readings):
    with pytest.raises(ValueError):
        rise_trace.build_trace(readings, frozen, Path("."))


def test_distinct_current_triggers_forbidden(frozen):
    frozen["models"]["120"]["triggers"]["current"] = 6
    with pytest.raises(ValueError, match="share"):
        rise_trace.build_trace(series([4] * 5), frozen, Path("."))


@pytest.mark.parametrize(("row", "column", "value"), [
    (0, 1, 0), (4, 2, None), (4, 3, 0), (5, 5, 2), (4, 7, 0),
])
def test_reject_corrupt_row(frozen, row, column, value):
    readings = series([5] * 6 + [11])
    trace = rise_trace.build_trace(readings, frozen, Path("."))
    trace["rows"][row][column] = value
    with pytest.raises(ValueError):
        rise_trace.check_trace(trace, study(readings))


@pytest.mark.parametrize("key", [
    "eligible_origins", "eligible_crossings", "detected", "reviews", "unknown", "false",
    "repeated_hits", "trigger",
])
def test_reject_disagreement_with_study(frozen, key):
    readings = series([5] * 6 + [11])
    trace = rise_trace.build_trace(readings, frozen, Path("."))
    forecasts = study(readings)
    result = forecasts["120"]
    target = result if key in result else result["methods"]["current"]
    target[key] += 1
    with pytest.raises(ValueError, match=key):
        rise_trace.check_trace(trace, forecasts)
