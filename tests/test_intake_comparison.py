import json
from datetime import datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from hydroshield.cli.compare_intake_workflows import main
from hydroshield.evaluation.intake_comparison import compare_intake_workflows
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput
from hydroshield.evaluation.pilot_comparison import PilotCohortMismatch

FIXTURES = Path(__file__).resolve().parents[1] / "configs"
BASELINE = FIXTURES / "mt_crosby_existing_workflow.synthetic.json"
PILOT = FIXTURES / "mt_crosby_hydroshield.synthetic.json"


@pytest.fixture
def arms():
    return json.loads(BASELINE.read_text()), json.loads(PILOT.read_text())


def compare(baseline, pilot):
    return compare_intake_workflows(
        IntakeReplayInput.model_validate(baseline),
        IntakeReplayInput.model_validate(pilot),
    )


def test_matched_synthetic_benchmark(arms):
    result = compare(*arms)
    assert result["decision"] == "READY_FOR_HUMAN_REVIEW"
    before, after = result["workflow_metrics"].values()
    assert result["verified_cases"] == 4
    assert result["eligible_local_station_days"] == 6
    assert [before["timely_coverage"], after["timely_coverage"]] == pytest.approx(
        [1 / 3, 1]
    )
    assert [
        before["p90_on_time_minutes"],
        after["p90_on_time_minutes"],
    ] == pytest.approx([7, 5.8])
    assert [before["missed_events"], after["missed_events"]] == [1, 0]
    assert [
        before["false_reviews_per_station_day"],
        after["false_reviews_per_station_day"],
    ] == pytest.approx([1 / 6, 0])
    comparison = result["comparison"]
    assert comparison["median_minutes_saved"] == 2
    assert comparison["relative_reduction_percent"] == pytest.approx(200 / 7)
    assert result["paired_on_time_acknowledgements"] == {
        "cases": 1,
        "median_minutes_saved": 3,
    }


def test_faster_median_does_not_override_coverage_and_workload(arms):
    before, after = arms
    first_human_ack = next(
        entry
        for entry in before["acknowledgement_entries"]
        if entry["case_id"] == "DEMO-ON-TIME" and entry["authenticated"]
    )
    first_human_ack["occurred_at"] = "2024-02-04T00:33:30+10:00"
    result = compare(after, before)
    assert result["comparison"]["meets_25_percent_hypothesis"]
    assert result["decision"] == "HOLD"
    assert set(result["comparison"]["guardrail_failures"]) == {
        "COVERAGE_FELL",
        "FALSE_REVIEWS_PER_STATION_DAY_INCREASED",
        "MISSED_EVENTS_INCREASED",
    }


@pytest.mark.parametrize(
    ("path", "value", "field"),
    [
        (("readings", 0, "value"), 13, "sensor_history_sha256"),
        (
            ("verified_events", 0, "search_end"),
            "2024-02-04T00:31:00+10:00",
            "verified_case_roster",
        ),
        (("rule", "threshold"), 19, "rule"),
        (("observation_end",), "2024-02-04T02:35:00+10:00", "observation_end"),
        (("eligible_local_days", 0), "2024-01-30", "eligible_local_days"),
        (("data_class",), "utility_historical", "data_class"),
    ],
)
def test_cohort_drift_prevents_comparison(arms, path, value, field):
    before, after = arms
    target = after
    for key in path[:-1]:
        target = target[key]
    if path[0] == "eligible_local_days":
        after["eligible_local_days"].remove("2024-01-29")
    else:
        target[path[-1]] = value
    with pytest.raises(PilotCohortMismatch) as error:
        compare(before, after)
    assert field in error.value.fields


def test_row_order_does_not_change_the_comparison(arms):
    before, after = arms
    expected = compare(before, after)
    for name in ("readings", "verified_events", "eligible_local_days"):
        after[name].reverse()
    assert compare(before, after) == expected


def test_missing_reviews_and_mature_acknowledgements_block_effect_estimate(arms):
    before, after = arms
    before["adjudicated_reviews"] = None
    after["verified_events"][0]["acknowledgement_log"] = "unavailable"
    result = compare(before, after)
    assert result["decision"] == "INSUFFICIENT_EVIDENCE"
    assert result["comparison"] is None
    assert result["missing_evidence"] == {
        "existing_workflow": ["COMPLETE_ADJUDICATED_REVIEW_LOG_REQUIRED"],
        "hydroshield": ["UNKNOWN_MATURE_ACKNOWLEDGEMENTS"],
    }
    assert result["workflow_metrics"]["existing_workflow"]["false_reviews"] is None
    assert result["workflow_metrics"]["hydroshield"]["timely_coverage"] is None


def test_pending_case_remains_in_roster_with_unavailable_ack_log(arms):
    before, after = arms
    after["verified_events"][-1]["acknowledgement_log"] = "unavailable"
    result = compare(before, after)
    ack = result["comparison"]["pilot"]["acknowledgement"]
    assert ack["total_cases"] == 4
    assert ack["pending_followup_cases"] == 1
    assert ack["mature_cases"] == 3
    assert ack["acknowledgement_coverage"] == 1


@pytest.mark.parametrize(
    ("cutoff", "complete_reviews", "expected_decision"),
    [
        ("2024-02-03T16:20:00Z", True, None),
        ("2024-02-03T16:20:00Z", False, "INSUFFICIENT_EVIDENCE"),
        ("2024-02-03T16:30:00Z", True, "READY_FOR_HUMAN_REVIEW"),
    ],
)
def test_review_workload_requires_cutoff_through_schedule_end(
    arms, cutoff, complete_reviews, expected_decision
):
    end = datetime.fromisoformat(cutoff)
    for arm in arms:
        arm["observation_end"] = cutoff
        arm["acknowledgement_entries"] = [
            row for row in arm["acknowledgement_entries"]
            if datetime.fromisoformat(row["occurred_at"]) <= end
        ]
        arm["adjudicated_reviews"] = (
            [
                row for row in arm["adjudicated_reviews"]
                if datetime.fromisoformat(row["surfaced_at"]) <= end
            ]
            if complete_reviews
            else None
        )

    if expected_decision is None:
        with pytest.raises(ValidationError, match="observation cutoff must reach the schedule end"):
            compare(*arms)
        return

    result = compare(*arms)
    assert result["decision"] == expected_decision
    before, after = result["workflow_metrics"].values()
    assert [before["timely_coverage"], after["timely_coverage"]] == pytest.approx(
        [1 / 3, 1]
    )
    assert [before["false_reviews"], after["false_reviews"]] == (
        [1, 0] if complete_reviews else [None, None]
    )


def test_command_creates_non_overwriting_receipt(tmp_path):
    path = tmp_path / "comparison.json"
    args = [str(BASELINE), str(PILOT), "--output", str(path)]
    assert main(args) == 0
    first = path.read_bytes()
    assert json.loads(first)["data_class"] == "synthetic_fixture"
    assert main(args) == 2
    assert path.read_bytes() == first


def test_clock_evidence_is_required_for_historical_matched_replay(arms):
    from datetime import timedelta

    for arm in arms:
        arm["data_class"] = "utility_historical"
        for row in arm["readings"]:
            row.pop("ingested_at", None)
    result = compare(*arms)
    assert result["decision"] == "INSUFFICIENT_EVIDENCE"
    assert result["workflow_metrics"]["existing_workflow"]["timely_coverage"] == pytest.approx(1 / 3)
    assert result["missing_evidence"]["hydroshield"] == ["INTAKE_INPUT_ARRIVAL_CLOCK_INCOMPLETE"]

    for arm in arms:
        for row in arm["readings"]:
            row["ingested_at"] = (datetime.fromisoformat(row["observed_at"]) + timedelta(minutes=2)).isoformat()
    assert compare(*arms)["decision"] == "READY_FOR_HUMAN_REVIEW"

    # The earlier of the two threshold readings was backfilled after the
    # final reading and after the HydroShield acknowledgement only.
    for arm in arms:
        arm["readings"][2]["ingested_at"] = "2024-02-04T00:35:00+10:00"
    result = compare(*arms)
    assert result["decision"] == "INSUFFICIENT_EVIDENCE"
    assert result["missing_evidence"]["existing_workflow"] == []
    assert result["missing_evidence"]["hydroshield"] == ["ACKNOWLEDGEMENT_BEFORE_REPLAY_INPUTS"]

    for arm in arms:
        arm["readings"][2]["ingested_at"] = "2024-02-04T03:00:00+10:00"
    result = compare(*arms)
    assert result["missing_evidence"]["hydroshield"] == ["QUALIFYING_INPUTS_ARRIVED_AFTER_OBSERVATION_CUTOFF"]
    assert result["input_timing"]["qualified_cases_arriving_after_cutoff"] == 1
    assert result["workflow_metrics"]["existing_workflow"]["median_on_time_minutes"] == 7

    arms[1]["readings"][2]["ingested_at"] = "2024-02-04T03:01:00+10:00"
    with pytest.raises(PilotCohortMismatch) as error:
        compare(*arms)
    assert "sensor_history_sha256" in error.value.fields


@pytest.mark.parametrize(
    ("surfaced_at", "expected_gap"),
    [
        ("2024-02-04T00:21:00+10:00", "LINKED_REVIEW_BEFORE_REPLAY_INPUTS"),
        ("2024-02-04T00:50:00+10:00", "ACKNOWLEDGEMENT_BEFORE_LINKED_REVIEW"),
        (None, "ACKNOWLEDGEMENT_WITHOUT_LINKED_REVIEW"),
    ],
)
def test_historical_comparison_holds_when_hydroshield_review_chain_breaks(
    arms, surfaced_at, expected_gap,
):
    for arm in arms:
        arm["data_class"] = "utility_historical"
    _, after = arms
    review = after["adjudicated_reviews"][0]
    if surfaced_at is None:
        review["case_id"] = None
    else:
        review["surfaced_at"] = surfaced_at

    result = compare(*arms)
    assert result["decision"] == "INSUFFICIENT_EVIDENCE"
    assert result["comparison"] is None
    assert result["missing_evidence"] == {
        "existing_workflow": [],
        "hydroshield": [expected_gap],
    }


def test_historical_review_chain_uses_first_surfacing_and_allows_equal_clocks(arms):
    before, after = arms
    for arm in arms:
        arm["data_class"] = "utility_historical"
    # The existing workflow can surface a case using its independent evidence.
    before["adjudicated_reviews"][0]["surfaced_at"] = "2024-02-04T00:21:00+10:00"
    first = after["adjudicated_reviews"][0]
    first["surfaced_at"] = "2024-02-03T14:32:00Z"
    after["acknowledgement_entries"][0]["occurred_at"] = "2024-02-04T00:32:00+10:00"
    second = dict(first, review_id="SECOND-REVIEW", surfaced_at="2024-02-04T00:50:00+10:00")
    after["adjudicated_reviews"].insert(0, second)

    result = compare(*arms)
    assert result["comparison"] is not None
    assert result["missing_evidence"] == {"existing_workflow": [], "hydroshield": []}
