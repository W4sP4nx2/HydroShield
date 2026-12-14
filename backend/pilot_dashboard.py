"""Generate the offline pilot dashboard scenarios from the shared evaluator."""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path

from hydroshield.evaluation.pilot_comparison import (
    FixedHorizonReport,
    PilotCohortMismatch,
    compare_pilot_reports,
)
from hydroshield.research_runs import receipt_digest

from .app.pilot_metrics import build_pilot_metrics
from .app.schemas import PilotMetricsRequest
from .pilot_case_detail import PilotCaseAdjudication, build_case_details
from .pilot_fresh_workload import FreshWorkloadFixture, workload_line
from .pilot_replay import PilotRoutingReplay, apply_replay
from .pilot_review_gate import ReviewGateFixture, apply_review_gate
from .pilot_second_reading import SecondReadingFixture, replay_second_readings
from .pilot_workload import (
    PilotWorkloadReplay,
    deduplicate_review_packets,
    replay_acknowledgements,
)


def binding_fields(report: FixedHorizonReport) -> dict:
    acknowledgement = report.acknowledgement
    return {
        **report.cohort_binding.model_dump(mode="json"),
        "acknowledgement_window_minutes": acknowledgement.acknowledgement_window_minutes,
        "denominator_counts": {
            "registered_cases": acknowledgement.total_cases,
            "mature_cases": acknowledgement.mature_cases,
            "station_days": report.review_burden.station_days,
        },
    }


def dashboard_pair(baseline: FixedHorizonReport, pilot: FixedHorizonReport) -> dict:
    scope = {
        "baseline_binding": binding_fields(baseline),
        "pilot_binding": binding_fields(pilot),
    }
    try:
        comparison = compare_pilot_reports(baseline, pilot)
    except PilotCohortMismatch as error:
        return {**scope, "gate": "BLOCKED", "mismatch_fields": list(error.fields)}
    return {**scope, "gate": "MATCHED", "comparison": comparison}


def fixture_report(payload: dict) -> tuple[PilotMetricsRequest, FixedHorizonReport]:
    request = PilotMetricsRequest.model_validate(payload)
    report = build_pilot_metrics(request)
    return request, FixedHorizonReport.model_validate(report.model_dump())


def replay_pair(
    baseline_request: PilotMetricsRequest,
    baseline: FixedHorizonReport,
    request: PilotMetricsRequest,
    adjudication: PilotCaseAdjudication,
) -> dict:
    report = FixedHorizonReport.model_validate(
        build_pilot_metrics(request).model_dump()
    )
    scenario = dashboard_pair(baseline, report)
    if scenario["gate"] != "MATCHED":
        raise ValueError("a routing replay must preserve the frozen pilot cohort")
    comparison = scenario["comparison"]
    scenario["case_drilldown"] = build_case_details(
        matched_cohort_sha256=comparison["matched_cohort_sha256"],
        adjudication=adjudication,
        baseline_request=baseline_request,
        baseline_report=baseline,
        pilot_request=request,
        pilot_report=report,
    )
    return scenario


def attach_replay(scenario: dict, prior: dict, prior_key: str, details: dict) -> None:
    previous = FixedHorizonReport.model_validate(prior["comparison"]["pilot"])
    current = FixedHorizonReport.model_validate(scenario["comparison"]["pilot"])
    scenario["replay"] = {
        **details,
        "prior_scenario": prior_key,
        "replay_sha256": receipt_digest(details),
        "guardrails_improved": compare_pilot_reports(current, previous)[
            "guardrail_failures"
        ],
        "guardrails_worsened": compare_pilot_reports(previous, current)[
            "guardrail_failures"
        ],
    }


def fresh_scenarios(
    fixture_path: Path,
    policy_revision: str,
    review_gate_path: Path,
    *,
    second_reading_path: Path | None = None,
) -> dict:
    fixture = FreshWorkloadFixture.model_validate_json(fixture_path.read_bytes())
    if fixture.workload_policy_revision != policy_revision:
        raise ValueError("the fresh cohort must use the same workload policy revision")

    baseline_request, baseline = fixture_report(fixture.arm(pilot=False).model_dump())
    candidate, report = fixture_report(fixture.arm(pilot=True).model_dump())
    comparison = compare_pilot_reports(baseline, report)
    adjudication = PilotCaseAdjudication(
        schema_version=1,
        matched_cohort_sha256=comparison["matched_cohort_sha256"],
        adjudication_revision=fixture.cohort_id,
        baseline_missed_case_ids=[],
        pilot_missed_case_ids=[],
    )
    before = replay_pair(baseline_request, baseline, candidate, adjudication)
    filtered, audit = deduplicate_review_packets(candidate, fixture.review_packets)
    audit["similar_warranted"] = fixture.confirmed_near_matches(
        audit["warranted_review_ids"]
    )
    after = replay_pair(baseline_request, baseline, filtered, adjudication)
    attach_replay(
        after,
        before,
        "fresh_matched",
        {
            "replay_id": fixture.cohort_id,
            "workload_policy_revision": fixture.workload_policy_revision,
            "source_comparison_sha256": receipt_digest(comparison),
            "source_request_sha256": receipt_digest(candidate.model_dump(mode="json")),
            "workload_audit": audit,
        },
    )
    after["workload_fit"] = workload_line(filtered)
    gate = ReviewGateFixture.model_validate_json(review_gate_path.read_bytes())
    screened, gate_audit = apply_review_gate(
        filtered, gate, adjudication.matched_cohort_sha256
    )
    screened_scenario = replay_pair(baseline_request, baseline, screened, adjudication)
    attach_replay(
        screened_scenario,
        after,
        "fresh_workload",
        {
            "replay_id": gate.policy_revision,
            "source_comparison_sha256": receipt_digest(after["comparison"]),
            "source_request_sha256": gate.source_request_sha256,
            "review_gate_audit": gate_audit,
        },
    )
    scenarios = {
        "fresh_matched": before,
        "fresh_workload": after,
        "fresh_review_gate": screened_scenario,
    }
    if second_reading_path is not None:
        second_reading_fixture = SecondReadingFixture.model_validate_json(
            second_reading_path.read_bytes()
        )
        for key, (
            branch_request,
            branch_audit,
            operator_audit,
        ) in replay_second_readings(
            filtered, gate, gate_audit, second_reading_fixture
        ).items():
            scenario = replay_pair(
                baseline_request, baseline, branch_request, adjudication
            )
            attach_replay(
                scenario,
                screened_scenario,
                "fresh_review_gate",
                {
                    "replay_id": f"{gate.policy_revision}:{key}",
                    "source_comparison_sha256": receipt_digest(
                        screened_scenario["comparison"]
                    ),
                    "source_request_sha256": gate.source_request_sha256,
                    "review_gate_audit": branch_audit,
                    "operator_audit": operator_audit,
                },
            )
            scenarios[key] = scenario
    return scenarios


def pilot_scenarios(fixture_path: Path) -> dict:
    fixtures = json.loads(fixture_path.read_text(encoding="utf-8"))
    baseline_request, baseline = fixture_report(fixtures["baseline"])
    pilot_request, pilot = fixture_report(fixtures["pilot"])

    matched = dashboard_pair(baseline, pilot)
    if matched["gate"] != "MATCHED":
        raise ValueError("the dashboard's matched fixture must pass the cohort gate")
    adjudication = PilotCaseAdjudication.model_validate_json(
        fixture_path.with_suffix(".adjudication.json").read_bytes()
    )
    matched["case_drilldown"] = build_case_details(
        matched_cohort_sha256=matched["comparison"]["matched_cohort_sha256"],
        adjudication=adjudication,
        baseline_request=baseline_request,
        baseline_report=baseline,
        pilot_request=pilot_request,
        pilot_report=pilot,
    )

    # Substitute one independently registered ID, keeping counts and timing intact.
    different_roster = deepcopy(fixtures["pilot"])
    original_id = different_roster["cases"][0]["case_id"]
    replacement_id = f"{original_id}-replacement"
    different_roster["cases"][0]["case_id"] = replacement_id
    _, mismatched_pilot = fixture_report(different_roster)
    mismatched = dashboard_pair(baseline, mismatched_pilot)
    if mismatched.get("mismatch_fields") != ["case_roster_sha256"]:
        raise ValueError(
            "the dashboard's mismatched fixture must differ only in its roster"
        )
    mismatched["case_replacement"] = {
        "baseline_case_id": original_id,
        "pilot_case_id": replacement_id,
    }
    routes = PilotRoutingReplay.model_validate_json(
        fixture_path.with_suffix(".replay.json").read_bytes()
    )
    routed, revised = apply_replay(routes, pilot_request, adjudication, matched)
    replay = replay_pair(baseline_request, baseline, routed, revised)
    attach_replay(replay, matched, "matched", routes.model_dump(mode="json"))

    workload = PilotWorkloadReplay.model_validate_json(
        fixture_path.with_suffix(".workload.json").read_bytes()
    )
    acknowledged, traces = replay_acknowledgements(workload, routed, replay)
    ack_replay = replay_pair(baseline_request, baseline, acknowledged, revised)
    ack_details = {
        "replay_id": workload.replay_id,
        "source_comparison_sha256": workload.source_comparison_sha256,
        "source_request_sha256": workload.source_request_sha256,
        "routes": traces,
    }
    attach_replay(ack_replay, replay, "replay", ack_details)

    tuned, audit = deduplicate_review_packets(acknowledged, workload.review_packets)
    workload_replay = replay_pair(baseline_request, baseline, tuned, revised)
    attach_replay(
        workload_replay,
        ack_replay,
        "ack_replay",
        {
            **ack_details,
            "replay_id": workload.workload_policy_revision,
            "source_comparison_sha256": receipt_digest(ack_replay["comparison"]),
            "source_request_sha256": receipt_digest(
                acknowledged.model_dump(mode="json")
            ),
            "workload_audit": audit,
        },
    )
    return {
        "matched": matched,
        "mismatched": mismatched,
        "replay": replay,
        "ack_replay": ack_replay,
        "workload_replay": workload_replay,
        **fresh_scenarios(
            fixture_path.with_suffix(".fresh.json"),
            workload.workload_policy_revision,
            fixture_path.with_suffix(".review_gate.json"),
            second_reading_path=fixture_path.with_suffix(".second_reading.json"),
        ),
    }


def build_pilot_dashboard(fixture_path: Path) -> str:
    json_text = json.dumps(pilot_scenarios(fixture_path), indent=2)
    return (
        "// Generated by python -m backend.pilot_dashboard.\n"
        f"const WATER_PILOT_SCENARIOS = {json_text};\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(build_pilot_dashboard(args.fixture), encoding="utf-8")


if __name__ == "__main__":
    main()
