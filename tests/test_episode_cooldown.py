"""Policy behavior, no look-ahead, workload and event-level accounting."""

from collections import Counter
import csv
import json
import os
from pathlib import Path

import pytest

from hydroshield.cli.replay_cooldowns import build
from hydroshield.evaluation.episode_cooldown import dispatch, sample, sensitivity, outcomes, paired


def test_episode_starts_on_transition_only_and_suppression_never_resets_timer():
    flags = [True, False, True, False, True, True, True, True, True, False, True]
    days = [1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 3]
    assert dispatch(flags, days, 2, carry=False) == ([0, 2, 10], [0, 2, 4, 10], [0, 4, 10])
    assert dispatch(flags, days, 2, carry=True) == ([0, 2, 10], [0, 2, 4, 10], [0, 4, 10])


def test_midnight_does_not_restart_an_episode_and_unused_credit_can_roll():
    flags = [True, True, False, False, True, False, False, False, True]
    days = [1, 2, 2, 2, 3, 3, 3, 3, 3]
    daily, starts, selected = dispatch(flags, days, 2, carry=True)
    assert daily == [0, 1, 4]
    assert starts == selected == [0, 4, 8]
    for n in range(1, len(days) + 1):
        prefix, _, picked = dispatch(flags[:n], days[:n], 2, carry=True)
        assert picked == [i for i in selected if i < n]
        assert len(picked) <= len(prefix)


def test_no_credit_is_borrowed_even_when_cooldown_expires():
    flags = [True, False, False, False, True]
    assert dispatch(flags, [0] * 5, 2, carry=True)[2] == [0]
    assert dispatch(flags, [0] * 5, 2, carry=False)[2] == [0, 4]
    with pytest.raises(ValueError):
        dispatch(flags, [0] * 4, 2, carry=True)


@pytest.mark.parametrize("total,budget", [(408, 164), (9, 2), (10, 10), (41, 36)])
def test_offsets_have_identical_counts_and_uniform_inclusion(total, budget):
    counts = Counter()
    for phase in range(total):
        result = sample(range(total), budget, phase)
        assert len(set(result)) == budget and result == sorted(result)
        counts.update(result)
    assert set(counts) == set(range(total)) and set(counts.values()) == {budget}
    assert sample(range(total), budget) == [int((i + 0.5) * total / budget) for i in range(budget)]


def test_unknown_and_repeat_cost_reviews():
    leads = [60, 30, 0, -1, None]
    hits, false, unknown, repeat = outcomes([0, 1, 2, 3], leads)
    assert (hits, false, unknown, repeat) == ({2: 0}, [2], [3], [1])
    stats, _ = sensitivity([0, 1, 2, 3], 4, leads)
    assert stats["mean_repeat_hits"] == 1
    for bad in ([0, 0], [2, 1], [4]):
        with pytest.raises(ValueError):
            outcomes(bad, leads)
    with pytest.raises(ValueError):
        paired([1], [1, 2], leads, [0] * len(leads), 1)
    with pytest.raises(ValueError):
        sample([1], 2)


def test_full_archive_budget_and_case_reconciliation(tmp_path):
    root = Path(os.environ.get("HYDROSHIELD_AUDIT_OUTPUTS", Path(__file__).resolve().parents[1] / "outputs"))
    path = tmp_path / "fresh"
    build(root, path)
    with pytest.raises(FileExistsError):
        build(root, path)

    def read(name):
        with (path / (name + ".csv")).open() as f:
            return list(csv.DictReader(f))

    keys = ["station", "horizon_min", "method", "cooldown_hours"]

    def group(row):
        return tuple(row[k] for k in keys)

    assert json.loads((path / "protocol.json").read_text())["refitted"] is False
    history = read("review-log")
    changes = Counter((group(x), x["comparison"], x["change"]) for x in read("changed-rises"))
    for name in ("chronological", "full-budget", "common-budget"):
        key = name.replace("-", "_")
        records = read(name)
        assert len(records) == len(set(map(group, records))) == 32
        for policy in ("daily", "episode"):
            selections = Counter(group(x) for x in history if x[key + "_" + policy] == "1")
            for row in records:
                count = int(row["reviews_each"])
                assert count == selections[group(row)]
                assert count == sum(
                    int(row[policy + "_" + k]) for k in ("detected", "repeat_hits", "unknown", "false")
                )
                assert int(row["reachable"]) == int(row[policy + "_detected"]) + int(row[policy + "_missed"])
                assert int(row["delta_detected"]) == int(row["recovered"]) - int(row["lost"])
                for change in ("lost", "recovered"):
                    assert changes[group(row), key, change] == int(row[change])
    case = next(x for x in read("chronological") if group(x) == ("Hackberry Bay", "30", "lora", "6"))
    assert [int(case[k]) for k in ("reviews_each", "daily_detected", "episode_detected", "recovered", "lost")] == [
        164,
        39,
        40,
        6,
        5,
    ]
    assert all(int(x["unspent_credits"]) in (0, 1) for x in read("chronological"))
    assert all(int(x["raw_reviews"]) >= int(x["reviews_each"]) for x in read("full-budget"))
