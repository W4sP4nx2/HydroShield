import json
from pathlib import Path

import pytest

from backend.pilot_dashboard import fresh_scenarios, pilot_scenarios
from hydroshield.research_runs import receipt_digest


FIXTURE = Path("configs/water_workflow_pilot.synthetic.json")
REPLAY = FIXTURE.with_suffix(".second_reading.json")


def test_second_readings_change_the_operator_decision_on_the_same_cohort():
    scenarios = pilot_scenarios(FIXTURE)
    original = scenarios["fresh_review_gate"]
    original_audit = original["replay"]["review_gate_audit"]
    heads = []
    for key, ntu, disposition, decision in (
        (
            "fresh_second_below",
            26,
            "KEEP_ISOLATED_BREACH",
            "REQUEST_MANUAL_VERIFICATION",
        ),
        (
            "fresh_second_above",
            34,
            "KEEP_SUSTAINED_BREACH",
            "ACKNOWLEDGE_SUSTAINED_REVIEW",
        ),
    ):
        scenario = scenarios[key]
        assert scenario["gate"] == "MATCHED"
        assert scenario["comparison"] == original["comparison"]
        assert scenario["case_drilldown"] == original["case_drilldown"]
        comparison = scenario["comparison"]
        assert comparison["decision"] == "READY_FOR_HUMAN_REVIEW"
        assert comparison["pilot"]["review_burden"] == {
            "station_days": 8,
            "false_review_count": 1,
            "total_review_count": 9,
        }
        gate = scenario["replay"]["review_gate_audit"]
        assert gate["warranted_review_ids"] == original_audit["warranted_review_ids"]
        assert len(gate["warranted_review_ids"]) == 8
        unaffected = {
            row["review_id"]: row
            for row in gate["trace"]
            if row["review_id"] != "FRESH-distinct-2"
        }
        assert unaffected == {
            row["review_id"]: row
            for row in original_audit["trace"]
            if row["review_id"] != "FRESH-distinct-2"
        }
        changed = next(
            row for row in gate["trace"] if row["review_id"] == "FRESH-distinct-2"
        )
        assert [item["value_ntu"] for item in changed["readings"]] == [38, ntu]
        assert changed["disposition"] == disposition
        chain = scenario["replay"]["operator_audit"]
        assert chain["basis"] == "SYNTHETIC_REPLAY"
        assert chain["decision"] == decision
        assert [event["event_type"] for event in chain["events"]] == [
            "SECOND_READING_OBSERVED",
            "RULE_EVALUATED",
            "OPERATOR_DISPOSITION",
        ]
        previous = original_audit["evidence_sha256"]
        assert chain["anchor_sha256"] == previous
        for event in chain["events"]:
            assert event["matched_cohort_sha256"] == comparison["matched_cohort_sha256"]
            assert event["previous_sha256"] == previous
            previous = receipt_digest(
                {k: v for k, v in event.items() if k != "event_sha256"}
            )
            assert event["event_sha256"] == previous
        assert (
            chain["events"][1]["details"]["evidence_sha256"] == gate["evidence_sha256"]
        )
        assert chain["head_sha256"] == previous
        heads.append(previous)
    assert heads[0] != heads[1]


@pytest.mark.parametrize(
    ("target", "field", "value", "message"),
    [
        ("root", "source_evidence_sha256", "0" * 64, "different matched evidence"),
        ("sample", "value_ntu", 30, "bracket the fixture threshold"),
        (
            "sample",
            "observed_at_utc",
            "2026-11-05T02:01:00Z",
            "valid sample in the scheduled slot",
        ),
        (
            "branch",
            "operator_decided_at_utc",
            "2026-11-05T02:00:00Z",
            "follow the sample and precede cutoff",
        ),
        (
            "branch",
            "operator_decision",
            "ACKNOWLEDGE_SUSTAINED_REVIEW",
            "does not match the evidence gate",
        ),
    ],
)
def test_second_reading_replay_fails_closed_on_changed_evidence_or_operator_event(
    tmp_path, target, field, value, message
):
    payload = json.loads(REPLAY.read_text())
    paths = {
        "root": payload,
        "branch": payload["below"],
        "sample": payload["below"]["second_reading"],
    }
    paths[target][field] = value
    changed = tmp_path / REPLAY.name
    changed.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match=message):
        fresh_scenarios(
            FIXTURE.with_suffix(".fresh.json"),
            "synthetic-exact-packet-dedup-v1",
            FIXTURE.with_suffix(".review_gate.json"),
            second_reading_path=changed,
        )
