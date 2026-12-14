from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from backend.app.main import build_services, create_app
from backend.app.settings import Settings
from backend.pilot_dashboard import build_pilot_dashboard, dashboard_pair
from hydroshield.research_runs import receipt_digest
from hydroshield.cli.compare_pilot import main as compare_saved_reports
from hydroshield.evaluation.pilot_comparison import (
    FixedHorizonReport,
    compare_pilot_reports,
)


@pytest.fixture
def pilot_api(tmp_path):
    settings = replace(
        Settings.from_env(),
        data_root=tmp_path,
        qdrant_path=tmp_path / "qdrant",
        model_path=tmp_path / "model.onnx",
        release_bundle_path=tmp_path / "release.json",
        audit_ledger_path=tmp_path / "audit.sqlite3",
        approval_hmac_key=None,
        token_registry_path=None,
        api_token=None,
    )
    with TestClient(create_app(build_services(settings))) as client:
        yield client


@pytest.fixture
def cohorts():
    return json.loads(Path("configs/water_workflow_pilot.synthetic.json").read_text())


def report(client, arm):
    result = client.post("/v1/metrics/pilot/evaluate", json=arm)
    assert result.status_code == 200, result.text
    return FixedHorizonReport.model_validate(result.json())


def faster_arm(arm):
    candidate = deepcopy(arm)
    for case in candidate["cases"]:
        if case["acknowledged_at_utc"] is not None:
            start = datetime.fromisoformat(case["anomaly_onset_utc"])
            end = datetime.fromisoformat(case["acknowledged_at_utc"])
            case["acknowledged_at_utc"] = (start + (end - start) / 2).isoformat()
    return candidate


def test_fast_median_cannot_override_unsafe_workload(pilot_api, cohorts):
    baseline = report(pilot_api, cohorts["baseline"])
    pilot = report(pilot_api, cohorts["pilot"])
    assert baseline.cohort_binding == pilot.cohort_binding
    result = compare_pilot_reports(baseline, pilot)
    assert len(result["matched_cohort_sha256"]) == 64
    assert result["median_minutes_saved"] == 12
    assert result["relative_reduction_percent"] == 40
    assert result["meets_25_percent_hypothesis"] is True
    assert result["unevaluated"] == []
    assert result["decision"] == "HOLD"
    assert result["guardrail_failures"] == [
        "COVERAGE_FELL",
        "P90_INCREASED",
        "FALSE_REVIEWS_PER_STATION_DAY_INCREASED",
        "MISSED_EVENTS_INCREASED",
    ]


def test_matched_cohort_reaches_human_review_despite_order_and_timezone_changes(
    pilot_api, cohorts
):
    baseline = report(pilot_api, cohorts["baseline"])
    payload = faster_arm(cohorts["baseline"])
    payload["cases"].reverse()
    payload["eligible_station_days"].reverse()
    offset = timezone(timedelta(hours=7))
    payload["observation_end_utc"] = (
        datetime.fromisoformat(payload["observation_end_utc"])
        .astimezone(offset)
        .isoformat()
    )
    for case in payload["cases"]:
        case["anomaly_onset_utc"] = (
            datetime.fromisoformat(case["anomaly_onset_utc"])
            .astimezone(offset)
            .isoformat()
        )
    fast = report(pilot_api, payload)
    assert baseline.cohort_binding == fast.cohort_binding
    result = compare_pilot_reports(baseline, fast)
    assert result["decision"] == "READY_FOR_HUMAN_REVIEW"
    assert result["guardrail_failures"] == result["unevaluated"] == []
    assert result["relative_reduction_percent"] == 50
    unchanged = compare_pilot_reports(baseline, baseline)
    assert unchanged["decision"] == "TARGET_NOT_MET"
    assert unchanged["matched_cohort_sha256"] == result["matched_cohort_sha256"]


@pytest.mark.parametrize(
    ("path", "replacement", "message"),
    [
        (("cohort_scope", "site_id"), "another-site", "site_id"),
        (("cohort_scope", "rule_revision"), "another-rule-v2", "rule_revision"),
        (("cases", 0, "case_id"), "another-case", "case_roster_sha256"),
        (
            ("cases", 0, "anomaly_onset_utc"),
            "2026-10-01T00:01:00Z",
            "case_roster_sha256",
        ),
        (
            ("eligible_station_days", 0, "date_utc"),
            "2026-09-30",
            "station_day_calendar_sha256",
        ),
        (("observation_end_utc",), "2026-10-13T00:10:00Z", "observation_end_utc"),
        (("acknowledgement_window_minutes",), 75, "same follow-up horizon"),
    ],
)
def test_mismatched_source_cohort_blocks_comparison(
    pilot_api, cohorts, path, replacement, message
):
    baseline = report(pilot_api, cohorts["baseline"])
    payload = faster_arm(cohorts["baseline"])
    if path[0] == "eligible_station_days":
        # Replace an eligible day with no observations while keeping its count.
        path = (
            "eligible_station_days",
            next(
                i
                for i, entry in enumerate(payload["eligible_station_days"])
                if entry["date_utc"] == "2026-10-11"
            ),
            "date_utc",
        )
    node = payload
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = replacement
    pilot = report(pilot_api, payload)
    with pytest.raises(ValueError, match=message):
        compare_pilot_reports(baseline, pilot)


def test_dashboard_reports_all_mismatches_without_comparison(pilot_api, cohorts):
    baseline = report(pilot_api, cohorts["baseline"])
    payload = deepcopy(cohorts["pilot"])
    payload["cohort_scope"]["site_id"] = "another-site"
    payload["acknowledgement_window_minutes"] = 75
    payload["eligible_station_days"].append(
        {**payload["eligible_station_days"][0], "date_utc": "2026-09-30"}
    )
    blocked = dashboard_pair(baseline, report(pilot_api, payload))
    assert blocked["gate"] == "BLOCKED"
    assert blocked["mismatch_fields"] == [
        "site_id",
        "station_day_calendar_sha256",
        "acknowledgement_window_minutes",
        "denominator_counts",
    ]
    assert "comparison" not in blocked


def test_legacy_arithmetic_is_available_but_reports_require_binding(pilot_api, cohorts):
    payload = cohorts["baseline"]
    payload.pop("cohort_scope")
    legacy = pilot_api.post("/v1/metrics/pilot/evaluate", json=payload)
    assert legacy.status_code == 200
    assert legacy.json()["metric_contract_version"] == "1.1"
    assert "cohort_binding" not in legacy.json()
    with pytest.raises(ValidationError, match="1.2"):
        FixedHorizonReport.model_validate(legacy.json())


def test_bound_request_rejects_partial_scope_and_caller_supplied_hashes(
    pilot_api, cohorts
):
    payload = cohorts["baseline"]
    scope = payload["cohort_scope"]
    missing_rule = {**payload, "cohort_scope": {"site_id": scope["site_id"]}}
    forged = {**payload, "cohort_scope": {**scope, "case_roster_sha256": "a" * 64}}
    no_horizon = {
        **payload,
        "acknowledgement_window_minutes": None,
        "observation_end_utc": None,
    }
    for invalid in (missing_rule, forged, no_horizon):
        assert (
            pilot_api.post("/v1/metrics/pilot/evaluate", json=invalid).status_code
            == 422
        )


def test_bound_report_rejects_inconsistent_metrics(pilot_api, cohorts):
    candidate = report(pilot_api, cohorts["baseline"]).model_dump(mode="json")
    candidate["acknowledgement"]["acknowledgement_coverage"] = 0.9
    with pytest.raises(ValidationError, match="coverage does not match"):
        FixedHorizonReport.model_validate(candidate)
    candidate["acknowledgement"]["acknowledgement_coverage"] = 1.0
    candidate["missed_event_count"] = 9
    with pytest.raises(ValidationError, match="exceed the mature case cohort"):
        FixedHorizonReport.model_validate(candidate)


def test_cli_refuses_individually_valid_mismatched_reports(
    tmp_path, monkeypatch, capsys, pilot_api, cohorts
):
    candidate = faster_arm(cohorts["baseline"])
    paths = [tmp_path / name for name in ("baseline.json", "pilot.json")]
    paths[0].write_text(report(pilot_api, cohorts["baseline"]).model_dump_json())
    paths[1].write_text(report(pilot_api, candidate).model_dump_json())
    monkeypatch.setattr(sys, "argv", ["compare_pilot", *map(str, paths)])

    compare_saved_reports()
    assert json.loads(capsys.readouterr().out)["decision"] == "READY_FOR_HUMAN_REVIEW"

    candidate["cohort_scope"]["rule_revision"] = "fixture-second-rule"
    paths[1].write_text(report(pilot_api, candidate).model_dump_json())
    with pytest.raises(SystemExit) as exit_info:
        compare_saved_reports()
    assert exit_info.value.code == 2
    failure = capsys.readouterr()
    assert not failure.out
    assert "pilot cohort mismatch: rule_revision" in failure.err


def test_dashboard_snapshot_matches_aggregate_metrics_and_separate_adjudication(
    pilot_api, cohorts
):
    fixture = Path("configs/water_workflow_pilot.synthetic.json")
    generated = build_pilot_dashboard(fixture)
    assert Path("frontend/demo/pilot-receipt.js").read_text() == generated
    scenarios = json.loads(generated.split(" = ", 1)[1].removesuffix(";\n"))
    matched, blocked = scenarios["matched"], scenarios["mismatched"]
    assert matched["gate"] == "MATCHED"
    assert matched["comparison"]["decision"] == "HOLD"
    baseline = report(pilot_api, cohorts["baseline"])
    pilot = report(pilot_api, cohorts["pilot"])
    comparison = compare_pilot_reports(baseline, pilot)
    assert matched["comparison"] == comparison
    rows = {row["case_id"]: row for row in matched["case_drilldown"]["cases"]}
    assert len(rows) == pilot.acknowledgement.total_cases == 9
    for arm, expected in (("baseline", baseline), ("pilot", pilot)):
        for status, count in (
            ("ON_TIME", expected.acknowledgement.acknowledged_cases),
            ("LATE", expected.acknowledgement.late_acknowledgement_cases),
            (
                "UNACKNOWLEDGED",
                expected.acknowledgement.no_acknowledgement_record_cases,
            ),
            ("PENDING", expected.acknowledgement.pending_followup_cases),
        ):
            assert sum(row[arm]["status"] == status for row in rows.values()) == count
        assert (
            sum(row[arm]["independently_missed"] is True for row in rows.values())
            == expected.missed_event_count
        )
    assert rows["PILOT-4"]["pilot"]["delay_minutes"] == 60
    assert rows["PILOT-4"]["pilot"]["status"] == "ON_TIME"
    assert rows["PILOT-5"]["pilot"]["status"] == "UNACKNOWLEDGED"
    assert rows["PILOT-5"]["pilot"]["independently_missed"] is False
    assert rows["PILOT-6"]["pilot"]["delay_minutes"] == 66
    assert rows["PILOT-6"]["pilot"]["status"] == "LATE"
    assert rows["PILOT-pending"]["pilot"]["status"] == "PENDING"
    assert rows["PILOT-pending"]["pilot"]["delay_minutes"] == 4
    assert rows["PILOT-pending"]["pilot"]["independently_missed"] is None
    assert {
        row["case_id"] for row in rows.values() if row["pilot"]["independently_missed"]
    } == {"PILOT-7", "PILOT-8"}
    for row in rows.values():
        assert row["matched_cohort_sha256"] == comparison["matched_cohort_sha256"]
        assert row["case_evidence_sha256"] == receipt_digest(
            {key: value for key, value in row.items() if key != "case_evidence_sha256"}
        )
    assert blocked["gate"] == "BLOCKED"
    assert "comparison" not in blocked
    assert "case_drilldown" not in blocked
    assert blocked["mismatch_fields"] == ["case_roster_sha256"]
    assert blocked["case_replacement"] == {
        "baseline_case_id": "PILOT-1",
        "pilot_case_id": "PILOT-1-replacement",
    }
    assert blocked["pilot_binding"]["denominator_counts"] == {
        "registered_cases": 9,
        "mature_cases": 8,
        "station_days": 12,
    }
    assert matched["baseline_binding"] == blocked["baseline_binding"]
    assert [
        key
        for key, value in blocked["baseline_binding"].items()
        if value != blocked["pilot_binding"][key]
    ] == ["case_roster_sha256"]


@pytest.mark.parametrize(
    ("change", "value", "message"),
    [
        ("matched_cohort_sha256", "0" * 64, "different pilot cohort"),
        ("pilot_missed_case_ids", ["PILOT-7"], "reconcile to the missed-event count"),
        ("pilot_missed_case_ids", ["PILOT-7", "PILOT-7"], "must be unique"),
        (
            "pilot_missed_case_ids",
            ["PILOT-7", "PILOT-pending"],
            "must be in the mature cohort",
        ),
        (
            "pilot_missed_case_ids",
            ["PILOT-7", "other-case"],
            "must be in the mature cohort",
        ),
    ],
)
def test_dashboard_fails_closed_on_invalid_case_adjudication(
    tmp_path, cohorts, change, value, message
):
    source = Path("configs/water_workflow_pilot.synthetic.adjudication.json")
    adjudication = json.loads(source.read_text())
    adjudication[change] = value
    fixture = tmp_path / "cases.json"
    fixture.write_text(json.dumps(cohorts))
    fixture.with_suffix(".adjudication.json").write_text(json.dumps(adjudication))
    with pytest.raises(ValueError, match=message):
        build_pilot_dashboard(fixture)
