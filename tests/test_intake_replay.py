import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from hydroshield.cli.replay_intake import main
from hydroshield.evaluation.intake_replay import evaluate_intake, replay_sensor
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput
from hydroshield.evaluation.turbidity_replay import review_windows


@pytest.fixture
def study():
    path = (
        Path(__file__).resolve().parents[1]
        / "configs"
        / "mt_crosby_replay.example.json"
    )
    return json.loads(path.read_text())


def replay(study):
    return evaluate_intake(IntakeReplayInput.model_validate(study))


def test_scheduled_review_windows_exclude_gaps_and_show_age_at_the_cutoff():
    start = datetime.fromisoformat("2024-01-31T00:00:00")
    step = timedelta(minutes=10)
    records = {
        start: [("usable", 2.0)],
        start + step: [("usable", 4.0), ("usable", 4.0)],
        start + 2 * step: [("usable", 7.0)],
        start + 3 * step: [("usable", 6.0)],
        start + 4 * step: [("usable", 9.0), ("usable", 10.0)],
        start + 9 * step: [("usable", 15.0)],
    }
    sensor = replay_sensor(
        records, start=start, end=start + 10 * step, step=step,
        required_readings=2, threshold=5.0, inclusive=False,
    )
    report = review_windows(sensor, duration=3 * step, step=step, threshold=5.0)
    assert report["window_counts"] == {"complete": 1, "partial": 1, "unavailable": 1}
    assert report["trailing_slots_outside_full_windows"] == 1
    complete, partial, unavailable = report["windows"]
    assert complete["first_to_last_change"] == 5.0
    assert complete["check_at"] == partial["start"] == start + 3 * step
    assert complete["latest_reading"] == {
        "observed_at": start + 2 * step,
        "value": 7.0,
        "age_seconds": 600,
        "distance_from_threshold": 2.0,
    }
    assert partial["usable_slots"] == 1
    assert partial["first_to_last_change"] is None
    assert partial["latest_reading"]["age_seconds"] == 1800
    assert unavailable["latest_reading"] is None
    with pytest.raises(ValueError, match="whole number"):
        review_windows(
            sensor, duration=timedelta(minutes=25), step=step, threshold=5.0,
        )


def test_runs_intake_replay_with_local_day_and_audited_acknowledgements(study):
    result = replay(study)
    cases = {case["case_id"]: case for case in result["case_results"]}
    assert (
        cases["DEMO-ON-TIME"]["qualified_at_utc"].isoformat()
        == "2024-02-03T14:30:00+00:00"
    )
    assert cases["DEMO-ON-TIME"]["delay_minutes"] == 7
    assert cases["DEMO-ON-TIME"]["review_maturity_basis"] == "RULE_QUALIFICATION"
    assert cases["DEMO-LATE"]["acknowledgement_status"] == "LATE"
    assert cases["DEMO-MISSED"]["acknowledgement_status"] == "UNACKNOWLEDGED"
    assert cases["DEMO-PENDING"]["acknowledgement_status"] == "PENDING"
    assert result["sensor_replay"]["candidate_episode_count"] == 4
    assert result["cohort"]["event_detection_fraction_among_evaluable_cases"] == 1
    ack = result["acknowledgement"]
    assert ack["coverage"] == pytest.approx(1 / 3)
    assert ack["observed_case_summary"]["p90_acknowledgement_minutes"] == 7
    assert ack["observed_case_summary"]["slowest_acknowledgement_minutes"] == [7]
    assert result["historical_review_workload"]["metrics"] == {
        "eligible_local_station_days": 1,
        "unique_review_episodes": 3,
        "false_review_episodes": 1,
        "linked_review_episodes_in_followup": 1,
        "false_reviews_per_station_day": 1,
        "reviews_per_station_day": 3,
        "resolved_mature_cases": 3,
        "missed_among_resolved_mature_cases": 1,
        "mature_review_cases": 3,
        "mature_review_cases_using_search_end": 0,
        "pending_review_followup_cases": 1,
        "missed_event_count": 1,
    }


def test_absent_ack_log_leaves_coverage_unknown(study):
    study["verified_events"][2]["acknowledgement_log"] = "unavailable"
    ack = replay(study)["acknowledgement"]
    assert ack["coverage"] is None
    assert ack["mature_cases_with_unknown_acknowledgement"] == 1
    assert ack["coverage_bounds_among_resolved_mature_cases"] == pytest.approx(
        [1 / 3, 2 / 3]
    )
    assert ack["observed_case_summary"]["no_acknowledgement_record_cases"] == 0


def test_gap_withholds_ack_clock_but_not_independently_adjudicated_review_count(study):
    study["readings"].pop(8)
    study["verified_events"][2]["acknowledgement_log"] = "unavailable"
    result = replay(study)
    case = result["case_results"][2]
    assert case["qualification_status"] == "INSUFFICIENT_READINGS"
    assert case["acknowledgement_status"] == "CLOCK_UNRESOLVED"
    assert case["review_maturity_basis"] == "VERIFIED_EVENT_SEARCH_END"
    assert case["review_followup_mature"] is True
    assert result["acknowledgement"]["coverage"] is None
    assert result["acknowledgement"]["unresolved_qualification_cases"] == 1
    workload = result["historical_review_workload"]["metrics"]
    assert workload["missed_event_count"] == 1
    assert workload["mature_review_cases_using_search_end"] == 1
    assert result["sensor_replay"]["window_counts"]["incomplete"] == 2

    study["adjudicated_reviews"] = None
    assert replay(study)["historical_review_workload"]["metrics"] is None


def test_verified_event_without_rule_qualification_counts_as_mature_missed_review(study):
    study["readings"][9]["value"] = 19
    result = replay(study)
    case = result["case_results"][2]
    assert case["qualification_status"] == "NO_QUALIFICATION_ON_COMPLETE_WINDOW"
    assert case["qualified_at_utc"] is None
    assert case["delay_minutes"] is None
    assert case["mature"] is None
    assert case["review_maturity_basis"] == "VERIFIED_EVENT_SEARCH_END"
    assert case["review_followup_mature"] is True
    workload = result["historical_review_workload"]["metrics"]
    assert workload["resolved_mature_cases"] == 2
    assert workload["missed_among_resolved_mature_cases"] == 0
    assert workload["mature_review_cases"] == 3
    assert workload["mature_review_cases_using_search_end"] == 1
    assert workload["missed_event_count"] == 1


@pytest.mark.parametrize(
    ("cutoff", "mature"),
    [
        ("2024-02-04T02:39:59+10:00", False),
        ("2024-02-04T02:40:00+10:00", True),
    ],
)
def test_search_end_maturity_boundary_preserves_linked_followup(study, cutoff, mature):
    study["readings"][13]["value"] = 19
    study["observation_end"] = cutoff
    result = replay(study)
    case = result["case_results"][3]
    assert case["qualification_status"] == "NO_QUALIFICATION_ON_COMPLETE_WINDOW"
    assert case["review_followup_mature"] is mature
    assert case["mature"] is None
    workload = result["historical_review_workload"]["metrics"]
    assert workload["pending_review_followup_cases"] == int(not mature)
    assert workload["mature_review_cases_using_search_end"] == int(mature)
    assert workload["linked_review_episodes_in_followup"] == 1
    assert workload["unique_review_episodes"] == 3
    assert workload["missed_event_count"] == 1


def test_missing_historical_reviews_are_distinct_from_empty_verified_log(study):
    study["adjudicated_reviews"] = None
    assert replay(study)["historical_review_workload"]["metrics"] is None
    study["adjudicated_reviews"] = []
    metrics = replay(study)["historical_review_workload"]["metrics"]
    assert metrics["missed_event_count"] == 3
    assert metrics["false_review_episodes"] == 0


def test_ack_that_precedes_rule_does_not_substitute_later_ack(study):
    study["acknowledgement_entries"][2]["occurred_at"] = "2024-02-04T00:28:00+10:00"
    result = replay(study)
    assert (
        result["case_results"][0]["acknowledgement_status"]
        == "ACK_PRECEDES_QUALIFICATION"
    )
    assert result["acknowledgement"]["coverage"] is None


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("observed_at", "2024-02-04T00:00:00", "timezone"),
        ("observed_at", 1706972000, "ISO 8601"),
        ("observed_at", "2024-02-04T00:00:01+10:00", "registered grid"),
        ("point_id", "ANOTHER-INTAKE", "registered point"),
        ("unit", "FNU", "native unit"),
    ],
)
def test_rejects_clock_and_scope_mismatches(study, field, value, error):
    study["readings"][0][field] = value
    with pytest.raises(ValueError, match=error):
        replay(study)


def test_threshold_duration_and_duplicate_checks(study):
    study["rule"]["minimum_duration_seconds"] = 1200
    result = replay(study)
    assert result["sensor_replay"]["required_readings"] == 3
    assert result["sensor_replay"]["candidate_episode_count"] == 0
    assert (
        result["case_results"][1]["qualification_status"]
        == "NO_QUALIFICATION_ON_COMPLETE_WINDOW"
    )
    assert result["cohort"]["event_detection_fraction_among_evaluable_cases"] == 0
    study["rule"]["minimum_duration_seconds"] = 0
    study["readings"] += [study["readings"][2], {**study["readings"][8], "value": None}]
    result = replay(study)
    assert result["sensor_replay"]["slot_counts"] == {
        "usable": 14,
        "conflicting_timestamp": 1,
    }
    assert result["case_results"][2]["qualification_status"] == "INSUFFICIENT_READINGS"


def test_candidate_episodes_are_never_merged_across_gaps():
    start = datetime(2024, 1, 29)
    step = timedelta(minutes=10)
    result = replay_sensor(
        {start + index * step: [("usable", 10)] for index in (0, 1, 3, 4)},
        start=start,
        end=start + 5 * step,
        step=step,
        required_readings=2,
        threshold=9,
        inclusive=False,
    )
    assert [item.qualified_at for item in result.episodes] == [
        start + step,
        start + 4 * step,
    ]


def test_review_deduplication_and_conflict(study):
    duplicate = study["adjudicated_reviews"][2]
    study["adjudicated_reviews"].append(duplicate.copy())
    assert (
        replay(study)["historical_review_workload"]["metrics"]["false_review_episodes"]
        == 1
    )
    study["adjudicated_reviews"][-1]["surfaced_at"] = "2024-02-04T01:55:00+10:00"
    with pytest.raises(ValueError, match="repeated review IDs"):
        replay(study)


def test_warranted_review_can_lack_a_verified_incident(study):
    study["adjudicated_reviews"][2]["requires_review"] = True
    metrics = replay(study)["historical_review_workload"]["metrics"]
    assert metrics["false_review_episodes"] == 0
    assert metrics["missed_event_count"] == 1


def test_cli_validation_and_reports_are_non_overwriting(study, tmp_path, capsys):
    source = tmp_path / "bundle.json"
    target = tmp_path / "receipt.json"
    source.write_text(json.dumps(study))
    assert main(["intake", str(source), "--validate-only"]) == 0
    assert "Input checks passed" in capsys.readouterr().out
    command = ["intake", str(source), "--output", str(target)]
    assert main(command) == 0
    first = target.read_bytes()
    assert json.loads(first)["data_class"] == "synthetic_fixture"
    assert main(command) == 2
    assert target.read_bytes() == first
    source.write_text("unverified snapshot")
    assert (
        main(["colmslie", str(source), "--output", str(tmp_path / "wrong.json")]) == 2
    )
    assert not (tmp_path / "wrong.json").exists()


def test_reports_late_or_unknown_input_arrival_without_shifting_source_clock(study):
    earlier, last = study["readings"][2:4]
    earlier["ingested_at"] = "2024-02-04T00:41:00+10:00"
    last["ingested_at"] = "2024-02-03T14:31:00Z"
    result = replay(study)
    on_time, late, *_ = result["input_arrival"]["qualified_case_arrivals"]
    assert on_time["status"] == "VERIFIED_BY_OBSERVATION_CUTOFF"
    assert on_time["qualifying_values_proven_available_at_utc"].isoformat() == "2024-02-03T14:41:00+00:00"
    assert on_time["seconds_after_source_qualification"] == 660
    assert late["status"] == "UNVERIFIED"
    assert result["case_results"][0]["delay_minutes"] == 7

    # An earlier matching delivery covers the same observed value.
    study["readings"].append({**earlier, "ingested_at": "2024-02-04T00:23:00+10:00"})
    result = replay(study)
    assert result["input_arrival"]["qualified_case_arrivals"][0]["seconds_after_source_qualification"] == 60
    earlier["ingested_at"] = "2024-02-04T00:19:00+10:00"
    with pytest.raises(ValueError, match="ingested_at cannot precede"):
        replay(study)
