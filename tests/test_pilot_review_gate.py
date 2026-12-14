import json
from pathlib import Path

import pytest

from backend.pilot_dashboard import fresh_scenarios, pilot_scenarios


FIXTURE = Path("configs/water_workflow_pilot.synthetic.json")
GATE = FIXTURE.with_suffix(".review_gate.json")
POLICY = "synthetic-exact-packet-dedup-v1"


@pytest.fixture
def gate_file(tmp_path):
    target = tmp_path / GATE.name
    target.write_bytes(GATE.read_bytes())
    return target


def test_gate_clears_workload_hold_on_the_same_cohort_without_closing_warranted_alerts():
    stages = pilot_scenarios(FIXTURE)
    before, after = stages["fresh_workload"], stages["fresh_review_gate"]
    assert before["gate"] == after["gate"] == "MATCHED"
    assert (
        before["pilot_binding"] == after["pilot_binding"] == after["baseline_binding"]
    )
    assert before["case_drilldown"] == after["case_drilldown"]
    old, new = before["comparison"], after["comparison"]
    assert old["matched_cohort_sha256"] == new["matched_cohort_sha256"]
    assert old["decision"] == "HOLD"
    assert new["decision"] == "READY_FOR_HUMAN_REVIEW"
    assert new["guardrail_failures"] == new["unevaluated"] == []
    assert new["pilot"]["acknowledgement"] == old["pilot"]["acknowledgement"]
    assert new["pilot"]["missed_event_count"] == old["pilot"]["missed_event_count"] == 0
    assert (
        new["pilot"]["review_burden"]
        == new["baseline"]["review_burden"]
        == {
            "false_review_count": 1,
            "total_review_count": 9,
            "station_days": 8,
        }
    )
    audit = after["replay"]["review_gate_audit"]
    kept = before["replay"]["workload_audit"]["warranted_review_ids"]
    assert audit["warranted_review_ids"] == kept
    by_id = {row["review_id"]: row for row in audit["trace"]}
    assert {by_id[key]["disposition"] for key in kept} == {"KEEP_SUSTAINED_BREACH"}
    first, second = by_id["FRESH-distinct-1"], by_id["FRESH-distinct-2"]
    assert [row["value_ntu"] for row in first["readings"]] == [24, 26]
    assert first["disposition"] == "CLOSE_NO_BREACH"
    assert [row["value_ntu"] for row in second["readings"]] == [38]
    assert second["expected_utc"][-1] == "2026-11-05T02:00:00Z"
    assert second["disposition"] == "KEEP_INCOMPLETE_WINDOW"


@pytest.mark.parametrize(
    ("patch", "disposition"),
    [
        ({"quality_status": "suspect"}, "KEEP_INCOMPLETE_WINDOW"),
        ({"observed_at_utc": "2026-11-02T01:55:00Z"}, "KEEP_INCOMPLETE_WINDOW"),
        ({"observed_at_utc": "2026-11-02T01:59:00Z"}, "KEEP_INCOMPLETE_WINDOW"),
        ({"value_ntu": 31}, "KEEP_ISOLATED_BREACH"),
    ],
)
def test_uncertain_readings_keep_manual_workload_and_hold(
    gate_file, patch, disposition
):
    payload = json.loads(gate_file.read_text())
    payload["windows"][0]["readings"][1].update(patch)
    gate_file.write_text(json.dumps(payload))
    stage = fresh_scenarios(FIXTURE.with_suffix(".fresh.json"), POLICY, gate_file)[
        "fresh_review_gate"
    ]
    assert (
        stage["replay"]["review_gate_audit"]["trace"][0]["disposition"] == disposition
    )
    assert stage["comparison"]["decision"] == "HOLD"
    assert stage["comparison"]["pilot"]["review_burden"]["total_review_count"] == 10


def test_gate_rejects_suppression_of_a_warranted_alert(gate_file):
    payload = json.loads(gate_file.read_text())
    for reading in payload["windows"][2]["readings"]:
        reading["value_ntu"] = 24
    gate_file.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="close a warranted review"):
        fresh_scenarios(FIXTURE.with_suffix(".fresh.json"), POLICY, gate_file)


def test_gate_rejects_evidence_from_a_different_source(gate_file):
    payload = json.loads(gate_file.read_text())
    payload["source_request_sha256"] = "0" * 64
    gate_file.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="different matched source records"):
        fresh_scenarios(FIXTURE.with_suffix(".fresh.json"), POLICY, gate_file)
