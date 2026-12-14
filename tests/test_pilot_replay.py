from pathlib import Path
import json
from shutil import copy2

import pytest

from backend.pilot_case_detail import PilotCaseAdjudication
from backend.pilot_dashboard import fixture_report, pilot_scenarios, replay_pair
from backend.pilot_replay import PilotRoutingReplay, apply_replay
from hydroshield.research_runs import receipt_digest


@pytest.fixture
def replay_fixture(tmp_path):
    fixtures = Path("configs")
    fixture = tmp_path / "water_workflow_pilot.synthetic.json"
    for suffix in (
        ".json",
        ".adjudication.json",
        ".replay.json",
        ".workload.json",
        ".fresh.json",
        ".review_gate.json",
        ".second_reading.json",
    ):
        name = fixture.with_suffix(suffix).name
        copy2(fixtures / name, tmp_path / name)
    return fixture


def test_corrected_routes_use_same_cohort_and_recalculate_guardrails(replay_fixture):
    scenarios = pilot_scenarios(replay_fixture)
    original, rerun = scenarios["matched"], scenarios["replay"]
    old, new = original["comparison"], rerun["comparison"]
    assert rerun["gate"] == "MATCHED"
    assert old["matched_cohort_sha256"] == new["matched_cohort_sha256"]
    assert old["baseline"] == new["baseline"]
    assert original["pilot_binding"] == rerun["pilot_binding"]
    assert new["decision"] == "HOLD"
    assert new["relative_reduction_percent"] == 30
    assert new["guardrail_failures"] == [
        "COVERAGE_FELL",
        "FALSE_REVIEWS_PER_STATION_DAY_INCREASED",
        "TOTAL_REVIEWS_PER_STATION_DAY_INCREASED",
    ]
    assert old["pilot"]["missed_event_count"] == 2
    assert new["pilot"]["missed_event_count"] == 0
    ack = new["pilot"]["acknowledgement"]
    assert (ack["acknowledged_cases"], ack["mature_cases"]) == (6, 8)
    assert ack["pending_followup_cases"] == 1
    assert ack["p90_acknowledgement_minutes"] == 42
    assert new["pilot"]["review_burden"] == {
        "station_days": 12,
        "false_review_count": 3,
        "total_review_count": 11,
    }
    before = {row["case_id"]: row for row in original["case_drilldown"]["cases"]}
    after = {row["case_id"]: row for row in rerun["case_drilldown"]["cases"]}
    for case_id, delay in (("PILOT-7", 20), ("PILOT-8", 22)):
        assert before[case_id]["pilot"]["independently_missed"] is True
        assert after[case_id]["pilot"]["independently_missed"] is False
        assert after[case_id]["pilot"]["delay_minutes"] == delay
        assert (
            after[case_id]["case_evidence_sha256"]
            != before[case_id]["case_evidence_sha256"]
        )
    for case_id in before.keys() - {"PILOT-7", "PILOT-8"}:
        assert before[case_id]["pilot"] == after[case_id]["pilot"]
    replay = rerun["replay"]
    assert replay["guardrails_improved"] == [
        "COVERAGE_FELL",
        "P90_INCREASED",
        "MISSED_EVENTS_INCREASED",
    ]
    assert replay["guardrails_worsened"] == ["TOTAL_REVIEWS_PER_STATION_DAY_INCREASED"]
    assert replay["source_comparison_sha256"] == receipt_digest(old)


def test_delivery_without_acknowledgement_clears_only_routing_miss(replay_fixture):
    source = pilot_scenarios(replay_fixture)["matched"]
    arms = json.loads(replay_fixture.read_text())
    baseline_request, baseline = fixture_report(arms["baseline"])
    pilot, _ = fixture_report(arms["pilot"])
    labels = PilotCaseAdjudication.model_validate_json(
        replay_fixture.with_suffix(".adjudication.json").read_bytes()
    )
    route_path = replay_fixture.with_suffix(".replay.json")
    payload = json.loads(route_path.read_text())
    payload["routes"][0]["operator_acknowledged_at_utc"] = None
    route_path.write_text(json.dumps(payload))
    routes = PilotRoutingReplay.model_validate_json(route_path.read_bytes())
    request, revised = apply_replay(routes, pilot, labels, source)
    replay = replay_pair(baseline_request, baseline, request, revised)["comparison"][
        "pilot"
    ]
    assert replay["missed_event_count"] == 0
    assert replay["acknowledgement"]["acknowledged_cases"] == 5
    assert replay["review_burden"]["total_review_count"] == 11
    with pytest.raises(ValueError, match="different source records"):
        pilot_scenarios(replay_fixture)


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("case_id", "PILOT-6", "independently adjudicated misses"),
        ("prior_case_evidence_sha256", "0" * 64, "stale original case evidence"),
        ("delivered_at_utc", "2026-10-07T01:01:00Z", "original deadline"),
        (
            "operator_acknowledged_at_utc",
            "2026-10-07T00:05:00Z",
            "cannot precede delivery",
        ),
        ("review_id", "PILOT-1-review", "new and unique"),
    ],
)
def test_replay_rejects_invalid_route_evidence(replay_fixture, key, value, message):
    route_path = replay_fixture.with_suffix(".replay.json")
    payload = json.loads(route_path.read_text())
    payload["routes"][0][key] = value
    route_path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match=message):
        pilot_scenarios(replay_fixture)
