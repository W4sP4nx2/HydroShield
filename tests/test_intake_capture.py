import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from hydroshield.cli.capture_intake_replay import main
from hydroshield.evaluation.intake_capture import ReplayCapture, adjudicate_capture, attach_capture
from hydroshield.evaluation.intake_replay import evaluate_intake
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput
from hydroshield.research_runs import receipt_digest

FIXTURE = Path("configs/mt_crosby_hydroshield.synthetic.json")
RUN_ID = "synthetic-intake-capture"
ADJUDICATION_REVISION = "independent-synthetic-adjudication-v1"


def timestamp(value):
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def replay_time(hour_minute):
    return datetime.fromisoformat(f"2024-02-03T{hour_minute}:00Z")


@pytest.fixture
def source():
    return json.loads(FIXTURE.read_bytes())


def complete_capture(study):
    capture = ReplayCapture(study, RUN_ID)
    capture.advance(replay_time("14:32"))
    first_review = capture.view()["reviews"][0]
    capture.advance(replay_time("14:33"))
    capture.acknowledge(first_review["review_id"])
    capture.advance(replay_time("14:35"))
    capture.acknowledge(first_review["review_id"])
    capture.advance(study.observation_end)

    cases_by_source_qualification = {
        replay_time("14:30"): "DEMO-ON-TIME",
        replay_time("15:00"): "DEMO-LATE",
        replay_time("15:30"): "DEMO-MISSED",
        replay_time("16:10"): "DEMO-PENDING",
    }
    verdicts = [
        {
            "review_id": review["review_id"],
            "requires_review": True,
            "case_id": cases_by_source_qualification[timestamp(review["source_qualified_at"])],
        }
        for review in capture.view()["reviews"]
    ]
    assert {row["case_id"] for row in verdicts} == set(cases_by_source_qualification.values())
    return capture.finish(), verdicts


def test_replay_offer_waits_for_arrival_of_the_required_readings(source):
    study = IntakeReplayInput.model_validate(source)
    capture = ReplayCapture(study, RUN_ID)
    capture.advance(replay_time("14:31"))
    assert capture.view()["reviews"] == []
    with pytest.raises(ValueError):
        capture.acknowledge("DEMO-ON-TIME")

    capture.advance(replay_time("14:32"))
    retry = ReplayCapture(study, RUN_ID)
    retry.advance(replay_time("14:32"))
    expected_id = retry.view()["reviews"][0]["review_id"]
    with pytest.raises(ValueError):
        capture.acknowledge(expected_id)
    review, = capture.view()["reviews"]
    assert review["review_id"] == expected_id
    assert review["review_id"] != "DEMO-ON-TIME"
    assert timestamp(review["source_qualified_at"]) == replay_time("14:30")
    assert timestamp(review["surfaced_at"]) == replay_time("14:32")
    support = review["supporting_readings"]
    assert {timestamp(row["observed_at"]) for row in support} == {
        replay_time("14:20"),
        replay_time("14:30"),
    }
    assert max(timestamp(row["ingested_at"]) for row in support) == replay_time("14:32")


def test_participant_prefix_is_independent_of_future_input_and_reference_labels(source):
    original = IntakeReplayInput.model_validate(source)
    source["verified_events"] = []
    source["acknowledgement_entries"] = []
    source["adjudicated_reviews"] = None
    source["source_revisions"]["events"] = "alternative-private-event-register"
    source["readings"][2]["value"] = 0.0  # Observed at 14:20, arriving at 14:32.
    source["readings"][-1]["value"] = 50.0
    edited = IntakeReplayInput.model_validate(source)

    first = ReplayCapture(original, RUN_ID)
    second = ReplayCapture(edited, RUN_ID)
    for at in (replay_time("14:11"), replay_time("14:31")):
        first.advance(at)
        second.advance(at)
        assert first.view() == second.view()

    source["readings"][2]["value"] = original.readings[2].value
    no_labels = ReplayCapture(IntakeReplayInput.model_validate(source), RUN_ID)
    first.advance(replay_time("14:32"))
    no_labels.advance(replay_time("14:32"))
    assert first.view() == no_labels.view()
    serialized_view = json.dumps(first.view(), default=str)
    for private_detail in (
        "verified_events",
        "adjudicated_reviews",
        "acknowledgement_entries",
        "requires_review",
        "DEMO-ON-TIME",
        "SHADOW-1",
    ):
        assert private_detail not in serialized_view


def test_first_acknowledgement_and_review_id_survive_duplicates_and_retries(source):
    source["readings"].append(source["readings"][2].copy())
    study = IntakeReplayInput.model_validate(source)
    receipt, verdicts = complete_capture(study)
    attached = attach_capture(
        study, receipt, verdicts, adjudication_revision=ADJUDICATION_REVISION,
    )
    assert attached.data_class == "synthetic_fixture"
    assert len(attached.adjudicated_reviews) == len(verdicts) == 4
    assert {row.review_id for row in attached.adjudicated_reviews} == {
        row["review_id"] for row in verdicts
    }
    first = next(row for row in attached.adjudicated_reviews if row.case_id == "DEMO-ON-TIME")
    assert first.surfaced_at == replay_time("14:32")
    ack, = attached.acknowledgement_entries
    assert ack.case_id == first.case_id
    assert ack.occurred_at == replay_time("14:33")
    result = evaluate_intake(attached)
    first_outcome = next(row for row in result["case_results"] if row["case_id"] == first.case_id)
    assert first_outcome["delay_minutes"] == 3.0


def test_queue_workload_and_view_coverage_are_independent(source):
    study = IntakeReplayInput.model_validate(source)
    _, verdicts = complete_capture(study)
    empty = ReplayCapture(study, RUN_ID)
    empty.advance(study.observation_end)
    without_views = empty.finish()
    empty.view()
    assert empty.finish() == without_views

    viewed = ReplayCapture(study, RUN_ID)
    viewed.advance(replay_time("14:34"))
    viewed.view()
    viewed.advance(replay_time("14:35"))
    viewed.view()
    viewed.advance(study.observation_end)
    with_views = viewed.finish()
    assert with_views["offers"] == without_views["offers"]
    assert not with_views["acknowledgements"]
    without, with_one = [
        adjudicate_capture(study, receipt, verdicts, adjudication_revision=ADJUDICATION_REVISION)
        for receipt in (without_views, with_views)
    ]
    assert without.exposure["view_count"] == without.exposure["presented_reviews"] == 0
    assert without.exposure["queued_without_view"] == 4
    assert with_one.exposure["view_count"] == 2
    assert with_one.exposure["presented_reviews"] == 1
    assert with_one.exposure["queued_without_view"] == 3
    assert with_one.exposure["reviews"][0]["first_presented_at"] == replay_time("14:34")
    assert with_one.exposure["reviews"][0]["first_acknowledged_at"] is None
    assert without.replay.adjudicated_reviews == with_one.replay.adjudicated_reviews


def test_capture_rejects_view_clock_drift_and_acknowledgement_after_unrecorded_view(source):
    study = IntakeReplayInput.model_validate(source)
    receipt, verdicts = complete_capture(study)
    original = receipt.pop("receipt_sha256")
    assert original == receipt_digest(receipt)
    invalid_ledgers = (
        ([], "does not match the first view"),
        (list(reversed(receipt["view_ticks"])), "must be ordered"),
        (["2024-02-03T16:35:00Z"], "within the observation window"),
    )
    for ticks, message in invalid_ledgers:
        tampered = receipt | {"view_ticks": ticks}
        with pytest.raises(ValueError, match=message):
            adjudicate_capture(
                study, tampered | {"receipt_sha256": receipt_digest(tampered)},
                verdicts, adjudication_revision=ADJUDICATION_REVISION,
            )


def test_legacy_receipt_keeps_known_acknowledged_views_without_inventing_coverage(source):
    study = IntakeReplayInput.model_validate(source)
    current, verdicts = complete_capture(study)
    legacy = {key: value for key, value in current.items() if key not in {"view_ticks", "receipt_sha256"}}
    legacy["schema_version"] = 1
    result = adjudicate_capture(
        study, legacy | {"receipt_sha256": receipt_digest(legacy)},
        verdicts, adjudication_revision=ADJUDICATION_REVISION,
    )
    assert len(result.replay.acknowledgement_entries) == 1
    assert result.exposure["view_ticks_recorded"] is False
    assert result.exposure["presented_reviews"] is result.exposure["queued_without_view"] is None
    assert result.exposure["reviews"][0]["first_presented_at"] == replay_time("14:32")
    assert result.exposure["reviews"][1]["first_presented_at"] is None


@pytest.mark.parametrize("linked", [True, False])
def test_followup_reviews_keep_adjudication_without_charging_station_day_workload(source, linked):
    source["readings"][13]["ingested_at"] = "2024-02-03T16:32:30Z"
    study = IntakeReplayInput.model_validate(source)
    capture, verdicts = complete_capture(study)
    if not linked:
        verdicts[-1].update(requires_review=False, case_id=None)
    result = adjudicate_capture(study, capture, verdicts, adjudication_revision=ADJUDICATION_REVISION)
    review = result.exposure["reviews"][-1]
    assert review["queued_at"] == replay_time("16:32") + timedelta(seconds=30)
    assert review["first_presented_at"] == study.observation_end
    assert review["requires_review"] is linked
    assert review["counted_in_workload"] is False
    assert review["included_in_replay"] is linked
    assert result.exposure["excluded_followup_reviews"] == int(not linked)
    workload = evaluate_intake(result.replay)["historical_review_workload"]["metrics"]
    assert workload["unique_review_episodes"] == 3
    assert workload["false_review_episodes"] == 0
    assert workload["linked_review_episodes_in_followup"] == int(linked)


def test_capture_holds_for_missing_arrival_and_incomplete_observation(source):
    study = IntakeReplayInput.model_validate(source)
    capture = ReplayCapture(study, RUN_ID)
    capture.advance(replay_time("14:32"))
    with pytest.raises(ValueError):
        capture.advance(replay_time("14:31"))
    with pytest.raises(ValueError):
        capture.finish()

    source["readings"][2]["ingested_at"] = None
    unknown_arrival = IntakeReplayInput.model_validate(source)
    with pytest.raises(ValueError):
        ReplayCapture(unknown_arrival, RUN_ID)


def test_capture_rejects_schedules_that_cannot_build_a_complete_review_log(source):
    original = IntakeReplayInput.model_validate(source)
    source["rule"]["consecutive_readings"] = (
        (original.schedule.end - original.schedule.start) // original.schedule.step + 1
    )
    with pytest.raises(ValueError, match="required persistence window"):
        ReplayCapture(IntakeReplayInput.model_validate(source), RUN_ID)

    source["rule"]["consecutive_readings"] = original.rule.consecutive_readings
    source["adjudicated_reviews"] = None
    source["acknowledgement_entries"] = []
    source["observation_end"] = original.schedule.end - timedelta(seconds=1)
    with pytest.raises(ValueError, match="schedule end"):
        ReplayCapture(IntakeReplayInput.model_validate(source), RUN_ID)


def test_attach_requires_exact_independent_verdict_roster(source):
    study = IntakeReplayInput.model_validate(source)
    receipt, verdicts = complete_capture(study)
    unexpected = {"review_id": "another-run-review", "requires_review": False, "case_id": None}
    for invalid_verdicts in (
        verdicts[:-1],
        [*verdicts, verdicts[0]],
        [*verdicts, unexpected],
    ):
        with pytest.raises(ValueError):
            attach_capture(
                study, receipt, invalid_verdicts, adjudication_revision=ADJUDICATION_REVISION,
            )


def test_acknowledged_review_adjudicated_false_stays_in_workload(source):
    study = IntakeReplayInput.model_validate(source)
    receipt, verdicts = complete_capture(study)
    false_review = next(row for row in verdicts if row["case_id"] == "DEMO-ON-TIME")
    false_review.update(requires_review=False, case_id=None)
    attached = attach_capture(
        study, receipt, verdicts, adjudication_revision=ADJUDICATION_REVISION,
    )
    assert attached.acknowledgement_entries == []
    workload = evaluate_intake(attached)["historical_review_workload"]["metrics"]
    assert workload["unique_review_episodes"] == 4
    assert workload["false_review_episodes"] == 1
    assert workload["missed_event_count"] == 1


def test_capture_cannot_attach_to_changed_source_or_pass_as_utility_evidence(source):
    study = IntakeReplayInput.model_validate(source)
    receipt, verdicts = complete_capture(study)
    source["readings"][-1]["value"] = 12.0
    changed_source = IntakeReplayInput.model_validate(source)
    with pytest.raises(ValueError):
        attach_capture(
            changed_source, receipt, verdicts, adjudication_revision=ADJUDICATION_REVISION,
        )

    source["readings"][-1]["value"] = study.readings[-1].value
    source["data_class"] = "utility_historical"
    utility = IntakeReplayInput.model_validate(source)
    with pytest.raises(ValueError):
        ReplayCapture(utility, RUN_ID)
    with pytest.raises(ValueError):
        attach_capture(utility, receipt, verdicts, adjudication_revision=ADJUDICATION_REVISION)


def test_late_conflict_does_not_rewrite_earlier_offers(source):
    source["readings"].append({
        **source["readings"][2], "value": 1.0, "ingested_at": "2024-02-03T14:37:00Z",
    })
    study = IntakeReplayInput.model_validate(source)
    capture = ReplayCapture(study, RUN_ID)
    capture.advance(replay_time("14:32"))
    first, = capture.view()["reviews"]
    capture.advance(replay_time("14:34"))
    capture.acknowledge(first["review_id"])
    capture.advance(replay_time("14:37"))
    assert capture.view()["reviews"] == [{**first, "acknowledged": True}]
    capture.advance(study.observation_end)
    sealed = capture.finish()
    assert sealed["offers"][0] == {key: value for key, value in first.items() if key != "acknowledged"}
    assert sealed["acknowledgements"][0]["occurred_at"] == "2024-02-03T14:34:00Z"


def test_capture_cli_refuses_trailing_actions_and_leaves_no_receipt(tmp_path):
    script = tmp_path / "advance.txt"
    output = tmp_path / "capture.json"
    argv = [
        "capture", "--input", str(FIXTURE), "--run-id", RUN_ID,
        "--commands", str(script), "--output", str(output),
    ]
    script.write_text("advance 2024-02-03T16:34:00Z\nseal\nview\n")
    assert main(argv) == 2
    assert not output.exists()
    script.write_text("advance 2024-02-03T16:34:00Z\nseal\n")
    assert main(argv) == 0
    assert json.loads(output.read_bytes())["clock"] == "synthetic_replay"
