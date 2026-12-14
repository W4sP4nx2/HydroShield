from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pytest

from hydroshield.cli.rise_packet import packet
from hydroshield.cli.review_public_study import trial
from hydroshield.evaluation.rise_replay import (
    METHODS, START, STEP, Outcome, _budget_summary, _paired, additional_trial,
    dispatch, observed_crossings, origins, outcome, replay,
)
from hydroshield.pipelines.train_rise_lora import PROTOCOL_SHA256, freeze, read_frozen
from hydroshield.public_indicator_receipt import read_public_indicators


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "outputs/HydroShield-public-study-v3.json"
REPORT = ROOT / "outputs/HydroShield-rise-study.json"
PARENT = ROOT / "outputs/HydroShield-public-study.json"


def measurements(values, start=START):
    return {start + i * STEP: value for i, value in enumerate(values) if value is not None}


def test_exact_cutoff_is_low_and_missing_slot_breaks_history_and_rise():
    data = measurements([2, 2, 2, 2, 3, None, 6, 3, 3, 3, 3])
    queue = origins(data, 3)
    assert [row.at for row in queue] == [START + 4 * STEP, START + 10 * STEP]
    assert outcome(queue[0].at, data, 3, 120) == Outcome(False)
    assert observed_crossings(data, 3) == set()
    assert origins(dict(list(data.items())[:5]), 3) == queue[:1]
    assert origins(dict(list(data.items())[5:]), 3) == queue[1:]


def test_first_crossing_counts_even_if_later_measurements_missing():
    data = measurements([2] * 5 + [2, 4, None, 2])
    at = START + 4 * STEP
    assert outcome(at, data, 3, 30) == Outcome(True)
    assert outcome(at, data, 3, 120) == Outcome(True, at + 2 * STEP)
    with pytest.raises(ValueError):
        outcome(at, data, 3, 90)


def test_debit_unknown_review_before_later_scored_origin_on_same_day():
    data = measurements([2] * 5 + [None] + [2] * 5 + [6])
    queue = origins(data, 3)
    scores = {name: np.array([.5, .9]) for name in METHODS}
    triggers = {name: .5 for name in METHODS}
    report = replay(data, 3, 30, queue, scores, triggers)
    assert report["eligible_crossings"] == 1
    assert report["eligible_origins"] == 2
    for result in report["methods"].values():
        assert result["reviews"] == result["unknown"] == result["missed"] == 1
        assert result["detected"] == result["false"] == 0
        assert result["positive_review_fraction_bounds"] == [0, 1]
    with pytest.raises(ValueError, match="every eligible"):
        replay(data, 3, 30, queue[1:], scores, triggers)


def test_utc_reset_and_first_lead_only_for_repeated_crossing():
    data = measurements([2] * 7 + [5], datetime(2025, 1, 1, 21, tzinfo=UTC))
    queue = origins(data, 3)
    calls = dispatch(queue, np.array([.5, .8, .6]), .5)
    assert calls == [0, 2]
    labels = [outcome(row.at, data, 3, 120) for row in queue]
    counts, hits = _budget_summary(calls, queue, labels, observed_crossings(data, 3))
    assert len(hits) == counts["repeated_hits"] == counts["detected"] == 1
    assert counts["median_first_lead_minutes"] == 90
    with pytest.raises(ValueError, match="increasing UTC"):
        dispatch(queue[::-1], np.ones(3), .5)


def test_offline_budget_tie_break_is_chronological_and_does_not_change_dispatch():
    data = measurements([1] * 5 + [5] + [1] * 20)
    queue = origins(data, 3)
    scores = {name: np.ones(len(queue)) for name in METHODS}
    report = replay(data, 3, 30, queue, scores, {name: 2 for name in METHODS})
    for actual in report["methods"].values():
        assert actual["reviews"] == 0
        assert actual["equal_budget"]["reviews"] == actual["equal_budget"]["detected"] == 1
    assert not report["meets_additional_trial_criteria"]


@pytest.mark.parametrize("bad", [float("nan"), -1.0, float("inf")])
def test_refuses_invalid_raw_measurements_and_scores(bad):
    with pytest.raises(ValueError):
        origins(measurements([bad]), 2)
    with pytest.raises(ValueError):
        dispatch([], np.array([bad]), 2)


def test_block_interval_and_gate_require_both_baselines_and_workload():
    assert _paired({START}, {START}) == {"difference": 0, "interval_95": [0, 0]}
    methods = {name: {"reviews": 3, "false": 1, "unknown": 0,
                      "equal_budget": {"detected": int(name == "lora")}} for name in METHODS}
    diffs = {name: {"interval_95": [1, 5]} for name in ("current", "logistic")}
    assert additional_trial(methods, diffs)
    methods["lora"]["unknown"] = 1
    assert not additional_trial(methods, diffs)
    methods["lora"]["unknown"] = 0
    diffs["current"]["interval_95"][0] = 0
    assert not additional_trial(methods, diffs)


def test_training_artifact_preservation_and_wrong_digest(tmp_path):
    target = tmp_path / "earlier"
    target.mkdir()
    (target / "frozen.json").write_text("{}")
    with pytest.raises(FileExistsError):
        freeze(tmp_path, target)
    with pytest.raises(ValueError, match="digest mismatch"):
        read_frozen(target, "0" * 64)
    assert (target / "frozen.json").read_text() == "{}"


def test_holdout_packet_reproduces_and_rejects_changed_metrics(tmp_path):
    assert sha256((ROOT / "docs/ADR-015-USGS-RISE-STUDY.md").read_bytes()).hexdigest() == PROTOCOL_SHA256
    assert packet(PARENT, REPORT) == STUDY.read_bytes()
    study = read_public_indicators(STUDY)["rise_study"]
    assert study["observed_crossings"] == 64
    assert study["forecasts"]["30"]["methods"]["lora"]["detected"] == 8
    assert study["forecasts"]["120"]["methods"]["lora"]["unknown"] == 1
    assert not any(r["meets_additional_trial_criteria"] for r in study["forecasts"].values())
    data = json.loads(REPORT.read_bytes())
    data["forecasts"]["30"]["methods"]["lora"]["detected"] += 1
    changed = tmp_path / "changed.json"
    changed.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="pinned USGS"):
        packet(PARENT, changed)
    with pytest.raises(ValueError, match="version 2"):
        packet(STUDY, REPORT)


def test_v3_openrouter_fixture_preserves_decision_no_network(monkeypatch):
    pytest.importorskip("openai")
    result = trial(STUDY)
    assert result["network_attempted"] is False
    assert result["advisory"]["packet_sha256"] == read_public_indicators(STUDY)["evidence_sha256"]
    assert result["decision"] == "REQUEST_INDEPENDENT_REVIEW"
    assert result["deployment_authorized"] is False
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert trial(STUDY, live=True)["network_attempted"] is False
