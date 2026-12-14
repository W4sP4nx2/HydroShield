"""Timing, outcome isolation and contract tests for a shared UTC review date."""
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import shutil

import pytest

from hydroshield.evaluation.shared_reviews import MAIN, assess, daily, match_monthly
from hydroshield.shared_receipt import shared_payload

BASE = datetime(2025, 1, 31, 23, 30, tzinfo=UTC)
STEP = timedelta(minutes=30)
LIMITS = {h: {"lora": .5, "logistic": .4, "current": 40} for h in ("30", "120")}
OUT = Path(__file__).resolve().parents[1] / "outputs"
STUDY = OUT / "Station-replay/shared"


def row(k, short=.5, long=.5):
    return dict(at_utc=(BASE + k * STEP).isoformat(), lora_30=short, lora_120=long,
                logistic_30=.4, logistic_120=.4, fnu=40)


def test_cap_resets_at_receipt_midnight_and_debits_a_double_once():
    records = [row(0), row(1, .3), row(2)]
    native = daily(records, LIMITS, 0)
    assert [s for _, _, s in native["both"]] == ["both", "long"]
    assert native["short"][1][0] == BASE + 2 * STEP
    assert all(len(native[m]) == 2 for m in MAIN)
    shifted = daily(records, LIMITS, 30)
    assert shifted["both"] == [(BASE, BASE + STEP, "both")]
    assert match_monthly(shifted)[1][0]["receipt_month"] == "2025-02"
    assert shifted == daily([dict(r, outcome="unknown", crossing=None) for r in records], LIMITS, 30)


def test_month_matches_the_first_common_count_and_keeps_empty_months():
    native = daily([row(0, .1, .1), row(1), row(49, .1, .1)], LIMITS, 0)
    matched, quotas = match_monthly(native)
    assert [r["matched_each"] for r in quotas] == [0, 1]
    assert all([c[0] for c in matched[m]] == [BASE + STEP] for m in MAIN)


@pytest.mark.parametrize("rows,delay", [
    ([row(0), row(0)], 0), ([row(0), row(-1)], 15), ([row(0)], 45),
    ([dict(row(0), at_utc="2025-01-31T23:30:00")], 0), ([row(0, float("nan"))], 0),
    ([row(0, 1.01)], 0), ([row(0)], False),
])
def test_clock_and_scores_rejected(rows, delay):
    with pytest.raises(ValueError):
        daily(rows, LIMITS, delay)


def test_outcome_partitions_and_strict_advance_warning():
    points = {BASE + i * STEP: 39 for i in range(-5, 13)}
    event = BASE + 2 * STEP
    points[event - STEP], points[event] = 49, 61
    checks = [(BASE + i * STEP, BASE + i * STEP, "short") for i in (0, 1, 3, 12)]
    stats, ledger, _ = assess(checks, points, 120, {event})
    assert [s[1] for s in ledger] == ["useful", "repeat", "false", "unknown"]
    assert stats["early_jumps"] == stats["jumps"] == 1
    assert assess(checks, points, 30, {event})[1][0][1] == "false"
    assert assess([(BASE, event, "long")], points, 120, {event})[0]["late"] == 1
    del points[event - STEP]
    assert assess(checks[:1], points, 120, set())[1][0][1] == "unknown"


@pytest.mark.parametrize("modified", ["summary.json", "metrics.csv", "parent", "symlink"])
def test_evidence_requires_exact_files(tmp_path, modified):
    parent = json.loads((OUT / "HydroShield-public-study-v5.json").read_text())
    for name in ("summary.json", "metrics.csv"):
        shutil.copyfile(STUDY / name, tmp_path / name)
    path = tmp_path / "summary.json"
    assert len(shared_payload(path, parent)["metrics"]) == 240
    if modified == "parent":
        parent["deployment_authorized"] = True
    elif modified == "symlink":
        path = tmp_path / "link.json"
        path.symlink_to(tmp_path / "summary.json")
    else:
        with (tmp_path / modified).open("ab") as stream:
            stream.write(b" ")
    with pytest.raises(ValueError):
        shared_payload(path, parent)
