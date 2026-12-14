import json
from pathlib import Path
from shutil import copy2

import pytest

from backend.pilot_dashboard import fixture_report, pilot_scenarios
from backend.pilot_workload import ReviewPacket, deduplicate_review_packets


@pytest.fixture
def workload_fixture(tmp_path):
    source = Path("configs/water_workflow_pilot.synthetic.json")
    for suffix in (
        ".json",
        ".adjudication.json",
        ".replay.json",
        ".workload.json",
        ".fresh.json",
        ".review_gate.json",
        ".second_reading.json",
    ):
        path = source.with_suffix(suffix)
        copy2(path, tmp_path / path.name)
    return tmp_path / source.name


def test_workload_fix_clears_hold_without_changing_cohort_or_warranted_reviews(
    workload_fixture,
):
    scenarios = pilot_scenarios(workload_fixture)
    before, ack, fixed = (
        scenarios[key] for key in ("replay", "ack_replay", "workload_replay")
    )
    assert before["pilot_binding"] == ack["pilot_binding"] == fixed["pilot_binding"]
    assert (
        before["comparison"]["matched_cohort_sha256"]
        == fixed["comparison"]["matched_cohort_sha256"]
    )
    assert all(stage["gate"] == "MATCHED" for stage in (before, ack, fixed))
    before, intermediate, final = (
        stage["comparison"] for stage in (before, ack, fixed)
    )
    assert before["baseline"] == intermediate["baseline"] == final["baseline"]
    assert intermediate["decision"] == "HOLD"
    assert intermediate["guardrail_failures"] == [
        "FALSE_REVIEWS_PER_STATION_DAY_INCREASED",
        "TOTAL_REVIEWS_PER_STATION_DAY_INCREASED",
    ]
    assert intermediate["pilot"]["review_burden"] == before["pilot"]["review_burden"]
    assert final["decision"] == "READY_FOR_HUMAN_REVIEW"
    assert final["guardrail_failures"] == final["unevaluated"] == []
    assert final["pilot"]["review_burden"] == final["baseline"]["review_burden"]
    assert final["pilot"]["missed_event_count"] == 0
    assert ack["case_drilldown"] == fixed["case_drilldown"]
    timing = final["pilot"]["acknowledgement"]
    assert (
        timing["acknowledged_cases"],
        timing["mature_cases"],
        timing["pending_followup_cases"],
    ) == (8, 8, 1)
    assert (
        timing["median_acknowledgement_minutes"],
        timing["p90_acknowledgement_minutes"],
    ) == (20.5, 34.8)
    assert [
        (row["case_id"], row["prior_outcome"]["status"])
        for row in ack["replay"]["routes"]
    ] == [
        ("PILOT-5", "UNACKNOWLEDGED"),
        ("PILOT-6", "LATE"),
    ]
    audit = fixed["replay"]["workload_audit"]
    assert [
        (row["review_id"], row["earlier_review_id"])
        for row in audit["false_review_trace"]
    ] == [
        ("PILOT-false-1", "PILOT-1-review"),
        ("PILOT-false-2", "PILOT-2-review"),
        ("PILOT-false-3", None),
    ]
    assert audit["warranted_review_ids"] == [
        *(f"PILOT-{index}-review" for index in range(1, 7)),
        "REPLAY-PILOT-7-duty-review",
        "REPLAY-PILOT-8-duty-review",
    ]


@pytest.mark.parametrize(
    ("field", "value"), [("packet_id", "new-packet-id"), ("payload_sha256", "0" * 64)]
)
def test_partial_packet_match_retains_the_review_and_hold(
    workload_fixture, field, value
):
    path = workload_fixture.with_suffix(".workload.json")
    payload = json.loads(path.read_text())
    row = next(
        row for row in payload["review_packets"] if row["review_id"] == "PILOT-false-1"
    )
    row[field] = value
    path.write_text(json.dumps(payload))
    scenario = pilot_scenarios(workload_fixture)["workload_replay"]
    assert scenario["comparison"]["decision"] == "HOLD"
    assert scenario["comparison"]["pilot"]["review_burden"]["total_review_count"] == 10
    assert (
        scenario["replay"]["workload_audit"]["false_review_trace"][0][
            "earlier_review_id"
        ]
        is None
    )


def test_independent_warranted_review_gate_rejects_a_merged_genuine_episode(
    workload_fixture,
):
    request, _ = fixture_report(json.loads(workload_fixture.read_text())["pilot"])
    same_packet = {"packet_id": "one-packet", "payload_sha256": "a" * 64}
    entries = [
        ReviewPacket(review_id=review_id, **same_packet)
        for review_id in ("PILOT-1-review", "PILOT-2-review")
    ]
    with pytest.raises(ValueError, match="remove a warranted review"):
        deduplicate_review_packets(request, entries)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("case_id", "PILOT-7", "every remaining timing exception"),
        ("prior_case_evidence_sha256", "0" * 64, "stale case evidence"),
        ("review_id", "PILOT-1-review", "reuse the original case review"),
        (
            "operator_acknowledged_at_utc",
            "2026-10-05T00:03:00Z",
            "ordered delivery and acknowledgement",
        ),
    ],
)
def test_acknowledgement_replay_rejects_unbound_or_unordered_events(
    workload_fixture, field, value, message
):
    path = workload_fixture.with_suffix(".workload.json")
    payload = json.loads(path.read_text())
    payload["acknowledgements"][0][field] = value
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match=message):
        pilot_scenarios(workload_fixture)
