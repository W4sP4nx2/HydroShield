"""Compare two workflow arms replayed against the same registered intake evidence."""

from datetime import datetime
from statistics import median

from hydroshield.evaluation.intake_replay import evaluate_intake
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput
from hydroshield.evaluation.pilot_cohort import PilotCohortScope, bind_pilot_cohort
from hydroshield.evaluation.pilot_comparison import (
    FixedHorizonReport,
    PilotCohortMismatch,
    compare_pilot_reports,
)
from hydroshield.research_runs import receipt_digest


def shared_inputs(study: IntakeReplayInput) -> dict:
    common = study.model_dump(
        mode="json",
        include={
            "data_class",
            "site_name",
            "point_id",
            "local_timezone",
            "schedule",
            "rule",
            "acknowledgement_window_minutes",
            "observation_end",
        },
    )
    common["eligible_local_days"] = sorted(
        day.isoformat() for day in study.eligible_local_days
    )
    common["verified_case_roster"] = [
        event.model_dump(mode="json", exclude={"acknowledgement_log"})
        for event in sorted(study.verified_events, key=lambda item: item.case_id)
    ]
    common["source_revisions"] = {
        name: study.source_revisions[name]
        for name in ("readings", "rule", "events", "calendar")
    }
    rows = sorted(
        (
            row.observed_at.isoformat(),
            row.point_id,
            row.unit,
            row.quality,
            row.value is None,
            row.value or 0.0,
            row.ingested_at.isoformat() if row.ingested_at else "",
        )
        for row in study.readings
    )
    common["sensor_history_sha256"] = receipt_digest({"readings": rows})
    return common


def missing_evidence(result: dict) -> list[str]:
    ack = result["acknowledgement"]
    missing = []
    if ack["unresolved_qualification_cases"]:
        missing.append("UNRESOLVED_QUALIFICATION_CLOCKS")
    if ack["mature_cases_with_unknown_acknowledgement"]:
        missing.append("UNKNOWN_MATURE_ACKNOWLEDGEMENTS")
    if result["historical_review_workload"]["metrics"] is None:
        missing.append("COMPLETE_ADJUDICATED_REVIEW_LOG_REQUIRED")
    if result["data_class"] == "utility_historical":
        arrivals = result["input_arrival"]
        if arrivals["reading_rows_without_arrival"]:
            missing.append("INTAKE_INPUT_ARRIVAL_CLOCK_INCOMPLETE")
        if arrivals["qualified_cases_arriving_after_cutoff"]:
            missing.append("QUALIFYING_INPUTS_ARRIVED_AFTER_OBSERVATION_CUTOFF")
    return missing


def hydroshield_timing_gaps(study: IntakeReplayInput, result: dict) -> list[str]:
    proved_arrivals = {
        row["case_id"]: row["qualifying_values_proven_available_at_utc"]
        for row in result["input_arrival"]["qualified_case_arrivals"]
    }
    first_review: dict[str, datetime] = {}
    for review in study.adjudicated_reviews or ():
        if review.requires_review and review.case_id is not None:
            first_review[review.case_id] = min(
                first_review.get(review.case_id, review.surfaced_at), review.surfaced_at
            )

    gaps = set()
    for row in result["case_results"]:
        case_id = row["case_id"]
        arrival = proved_arrivals.get(case_id)
        surfaced = first_review.get(case_id)
        ack = row["first_human_ack_at_utc"]
        if ack is not None and arrival is not None and ack < arrival:
            gaps.add("ACKNOWLEDGEMENT_BEFORE_REPLAY_INPUTS")
        elif surfaced is not None and arrival is not None and surfaced < arrival:
            gaps.add("LINKED_REVIEW_BEFORE_REPLAY_INPUTS")
        elif ack is not None and surfaced is None:
            gaps.add("ACKNOWLEDGEMENT_WITHOUT_LINKED_REVIEW")
        elif ack is not None and surfaced is not None and ack < surfaced:
            gaps.add("ACKNOWLEDGEMENT_BEFORE_LINKED_REVIEW")
    return sorted(gaps)


def workflow_metrics(result: dict) -> dict:
    ack = result["acknowledgement"]
    observed = ack["observed_case_summary"]
    workload = result["historical_review_workload"]["metrics"] or {}
    return {
        "mature_cases_with_resolved_clock": ack["resolved_mature_cases"],
        "pending_followup_cases": ack["pending_followup_cases"],
        "unresolved_qualification_cases": ack["unresolved_qualification_cases"],
        "mature_cases_with_unknown_acknowledgement": ack[
            "mature_cases_with_unknown_acknowledgement"
        ],
        "on_time_acknowledgements": observed["acknowledged_cases"],
        "late_acknowledgements": observed["late_acknowledgement_cases"],
        "complete_log_with_no_acknowledgement": observed[
            "no_acknowledgement_record_cases"
        ],
        "timely_coverage": ack["coverage"],
        "median_on_time_minutes": observed["median_acknowledgement_minutes"],
        "p90_on_time_minutes": observed["p90_acknowledgement_minutes"],
        "slowest_on_time_minutes": observed["slowest_acknowledgement_minutes"],
        "missed_events": workload.get("missed_event_count"),
        "false_reviews": workload.get("false_review_episodes"),
        "false_reviews_per_station_day": workload.get("false_reviews_per_station_day"),
        "total_reviews": workload.get("unique_review_episodes"),
        "total_reviews_per_station_day": workload.get("reviews_per_station_day"),
    }


def fixed_horizon_report(study: IntakeReplayInput, result: dict) -> FixedHorizonReport:
    case_rows = result["case_results"]
    binding = bind_pilot_cohort(
        PilotCohortScope(site_id=study.point_id, rule_revision=study.rule.revision),
        cases=(
            (row["case_id"], study.point_id, row["qualified_at_utc"])
            for row in case_rows
        ),
        station_days=((study.point_id, day) for day in study.eligible_local_days),
        observation_end_utc=study.observation_end,
    )
    ack = result["acknowledgement"]
    workload = result["historical_review_workload"]["metrics"]
    return FixedHorizonReport.model_validate(
        {
            "metric_contract_version": "1.2",
            "cohort_binding": binding,
            "acknowledgement": {
                **ack["observed_case_summary"],
                # A registered pending case belongs to the roster even if its log is unavailable.
                "total_cases": len(case_rows),
                "pending_followup_cases": ack["pending_followup_cases"],
            },
            "review_burden": {
                "station_days": workload["eligible_local_station_days"],
                "false_review_count": workload["false_review_episodes"],
                "total_review_count": workload["unique_review_episodes"],
            },
            "missed_event_count": workload["missed_event_count"],
        }
    )


def paired_acknowledgements(baseline: dict, hydroshield: dict) -> dict:
    def on_time(result):
        return {
            row["case_id"]: row["delay_minutes"]
            for row in result["case_results"]
            if row["acknowledgement_status"] == "ON_TIME"
        }

    before, after = on_time(baseline), on_time(hydroshield)
    matches = before.keys() & after.keys()
    if not matches:
        return {"cases": 0, "median_minutes_saved": None}
    return {
        "cases": len(matches),
        "median_minutes_saved": median(
            before[case_id] - after[case_id] for case_id in matches
        ),
    }


def compare_intake_workflows(
    baseline: IntakeReplayInput, hydroshield: IntakeReplayInput
) -> dict:
    common = shared_inputs(baseline)
    proposed = shared_inputs(hydroshield)
    mismatches = tuple(name for name in common if common[name] != proposed[name])
    if mismatches:
        raise PilotCohortMismatch(
            mismatches, f"intake cohort mismatch: {', '.join(mismatches)}"
        )
    before, after = evaluate_intake(baseline), evaluate_intake(hydroshield)
    missing = {
        "existing_workflow": missing_evidence(before),
        "hydroshield": missing_evidence(after),
    }
    if baseline.data_class == "utility_historical" and not missing["hydroshield"]:
        missing["hydroshield"].extend(hydroshield_timing_gaps(hydroshield, after))

    comparison = None
    if not any(missing.values()):
        comparison = compare_pilot_reports(
            fixed_horizon_report(baseline, before),
            fixed_horizon_report(hydroshield, after),
        )
    return {
        "schema_version": 1,
        "data_class": baseline.data_class,
        "site_name": baseline.site_name,
        "rule_revision": baseline.rule.revision,
        "calendar_basis": {"local_timezone": baseline.local_timezone},
        "eligible_local_station_days": len(baseline.eligible_local_days),
        "verified_cases": len(baseline.verified_events),
        "acknowledgement_window_minutes": baseline.acknowledgement_window_minutes,
        "shared_inputs_sha256": receipt_digest(common),
        "input_timing": {
            "acknowledgement_clock": "SOURCE_QUALIFICATION_TIME",
            **{
                key: value for key, value in before["input_arrival"].items()
                if key != "qualified_case_arrivals"
            },
        },
        "decision": comparison["decision"] if comparison else "INSUFFICIENT_EVIDENCE",
        "workflow_metrics": {
            "existing_workflow": workflow_metrics(before),
            "hydroshield": workflow_metrics(after),
        },
        "paired_on_time_acknowledgements": paired_acknowledgements(before, after),
        "missing_evidence": missing,
        "comparison": comparison,
    }
