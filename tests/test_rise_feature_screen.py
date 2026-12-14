"""Feature arithmetic, non-leakage, denominator and decision checks on the published replay."""

import csv
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

import pytest

from hydroshield.cli.screen_rise_features import build
from hydroshield.evaluation.rise_feature_compare import first_checks, ranked_checks, pass_counts
from hydroshield.evaluation.rise_feature_probes import pattern, transform
from hydroshield.evaluation.rise_feature_patterns import check_misses


@pytest.mark.parametrize(
    "history,group",
    [
        ([61, 4, 5, 10, 31], "recent_high"),
        ([1, 2, 3, 24.3, 34.3], "jump"),
        ([60.3, 2, 3, 4, 6], "sustained_rise"),
        ([7, 2, 7, 3, 4], "rebound"),
        ([5, 5, 5, 30, 20], "drop"),
        ([5] * 5, "flat_or_falling"),
    ],
)
def test_group_precedence_and_decimal_boundaries(history, group):
    assert pattern(history) == group


def test_feature_meaning():
    assert transform([5] * 5)[-1] == 0.5
    gap, step, accel, volatility, run, peak, high, pos = transform([61.0, 10.0, 11.0, 12.0, 14.0])[3:]
    assert (step, accel, run, peak, high) == (2.0, 1.0, 3, 61.0, 1)
    assert gap == pytest.approx(46.3) and volatility > 0 and pos == pytest.approx(4 / 51)
    for bad in [[0, 0, 1], [0, 1, None, 1, 2], [1, 2, 3, 4, 61], [0, 1, -1, 1, 2], [0, 1, 1, float("nan"), 2]]:
        with pytest.raises(ValueError):
            transform(bad)


def test_first_eligible_uses_past_only_and_ranked_is_explicit_hindsight():
    dates = [1, 1, 2, 2, 3, 3]
    x = [0.5, 0.6, 0.3, 0.6, 0.7, 0.7]
    for n in range(1, 7):
        assert first_checks(range(n), dates, x[:n], 0.5) == [i for i in [0, 3, 4] if i < n]
    assert ranked_checks(range(6), dates, x, 2) == [1, 4]
    with pytest.raises(ValueError):
        ranked_checks(range(6), dates, x, 4)
    with pytest.raises(ValueError):
        first_checks([0], dates, [float("nan")], 0.5)


def test_unknown_cannot_create_a_passing_result(tmp_path):
    base = dict(detected=5, false=5, unknown=0)
    assert pass_counts(dict(detected=6, false=4, unknown=0), base)
    assert not pass_counts(dict(detected=6, false=3, unknown=1), base)
    assert not pass_counts(dict(detected=5, false=5, unknown=0), base)
    directory = tmp_path / "Station-replay/daily-errors"
    directory.mkdir(parents=True)
    (directory / "missed-rises.csv").write_text("wrong evidence")
    with pytest.raises(ValueError, match="ledger changed"):
        check_misses(tmp_path, [])


def test_complete_feature_screen(tmp_path):
    project = Path(os.environ.get("HYDROSHIELD_FEATURE_PROJECT", Path(__file__).resolve().parents[1]))
    data = project.parent / "HydroShield-data"
    if not (data / "models/usgs-rise-study-v1/frozen.json").exists():
        pytest.skip("Requires public research archives and frozen USGS graphs")
    target = tmp_path / "trial"
    assert build(project / "outputs", data, target) == {"unique": 134, "both": 69}
    with pytest.raises(FileExistsError):
        build(project / "outputs", data, target)

    def records(name):
        with (target / (name + ".csv")).open() as handle:
            return list(csv.DictReader(handle))

    evidence = json.loads((target / "evidence.json").read_text())
    assert evidence["lora_refitted"] is False and evidence["deployment_authorized"] is False
    errors = records("never-triggered")
    assert Counter(x["horizon_min"] for x in errors) == {"30": 121, "120": 82}
    assert sum(x["both_horizons"] == "True" for x in errors) == 138
    assert all(x["last_check_utc"] < x["crossing_utc"] and float(x["below_by"]) > 0 for x in errors)
    assert len(records("case-results")) == 203 * 21

    def key(r):
        return r["station"], r["horizon_min"], r["arm"]

    spent = Counter()
    by_day = set()
    for r in records("selected-reviews"):
        token = key(r) + (r["comparison"], r["review_utc"][:10])
        assert token not in by_day
        by_day.add(token)
        spent[key(r) + (r["comparison"],)] += 1
    for name in ("matched", "native", "ranked-days"):
        table = records(name)
        assert len(table) == len(set(map(key, table))) == 84
        budgets = defaultdict(set)
        for r in table:
            count = int(r["reviews"])
            assert spent[key(r) + (r["comparison"],)] == count
            assert sum(int(r[z]) for z in ("detected", "repeat_hits", "false", "unknown")) == count
            budgets[key(r)[:2]].add(count)
        if name != "native":
            assert all(len(v) == 1 for v in budgets.values())
    rows = {key(r): r for r in records("matched")}
    for h, arm, expected in [
        ("30", "lora", (141, 30, 110, 0)),
        ("30", "lora+rising_run", (141, 33, 107, 2)),
        ("30", "lora+position", (141, 33, 107, 0)),
        ("120", "lora", (138, 69, 66, 0)),
    ]:
        row = rows["Hackberry Bay", h, arm]
        assert tuple(int(row[k]) for k in ("reviews", "detected", "false", "recovered_never_triggered")) == expected
    for r in records("monthly"):
        assert float(r["matched_reviews"]) == pytest.approx(
            sum(float(r["mean_" + c]) for c in ("detected", "false", "unknown")), abs=0.00002
        )
