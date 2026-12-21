"""Replay one historical turbidity rule and measure independently joined outcomes."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from operator import attrgetter
from zoneinfo import ZoneInfo

from .intake_arrival import report_intake_arrival
from .intake_replay_inputs import IntakeReplayInput, VerifiedEvent
from .pilot_times import acknowledgement_time_summary, classify_pilot_acknowledgement
from .turbidity_replay import SensorReplay, Slot, replay_sensor


def event_clock(
    event: VerifiedEvent, replay: SensorReplay
) -> tuple[str, datetime | None]:
    # replay_sensor emits ordered, non-overlapping episodes. Only the immediate
    # predecessor can carry into the search, and two matches prove ambiguity.
    episodes = replay.episodes
    pos = bisect_left(episodes, event.search_start, key=attrgetter("qualified_at"))
    if pos and episodes[pos - 1].last_qualified_at >= event.search_start:
        return "EPISODE_CARRIED_IN", None
    if pos + 1 < len(episodes) and episodes[pos + 1].qualified_at <= event.search_end:
        return "MULTIPLE_CANDIDATES", None
    match = episodes[pos] if pos < len(episodes) and episodes[pos].qualified_at <= event.search_end else None
    first = bisect_left(replay.stamps, event.search_start)
    end = bisect_right(
        replay.stamps, match.qualified_at if match else event.search_end
    )
    lookback = first - replay.required_readings + 1
    if (
        first == end
        or lookback < 0
        or any(status != "usable" for status, _ in replay.slots[lookback:end])
    ):
        return "INSUFFICIENT_READINGS", None
    if match is None:
        return "NO_QUALIFICATION_ON_COMPLETE_WINDOW", None
    return "QUALIFIED", match.qualified_at


def linked_case_rows(study: IntakeReplayInput, sensor: SensorReplay) -> list[dict]:
    first_ack: dict[str, datetime] = {}
    for entry in sorted(
        study.acknowledgement_entries, key=lambda item: item.occurred_at
    ):
        if (
            entry.action == "human_acknowledgement"
            and entry.authenticated
            and entry.role in {"duty_operator", "water_quality_analyst"}
        ):
            first_ack.setdefault(entry.case_id, entry.occurred_at.astimezone(UTC))
    horizon = study.acknowledgement_window_minutes
    followup = timedelta(minutes=horizon)
    cases = []
    for event in sorted(study.verified_events, key=lambda item: item.search_start):
        clock, qualified = event_clock(event, sensor)
        ack = first_ack.get(event.case_id)
        ack_status, delay, mature = "CLOCK_UNRESOLVED", None, None
        if qualified is not None:
            mature = study.observation_end - qualified >= followup
            if ack is not None and ack < qualified:
                ack_status = "ACK_PRECEDES_QUALIFICATION"
            elif event.acknowledgement_log == "unavailable":
                ack_status = "ACK_LOG_UNAVAILABLE"
            else:
                ack_status, delay = classify_pilot_acknowledgement(
                    qualified,
                    ack,
                    acknowledgement_window_minutes=horizon,
                    observation_end_utc=study.observation_end,
                )
        cases.append(
            {
                "case_id": event.case_id,
                "qualification_status": clock,
                "qualified_at_utc": qualified,
                "first_human_ack_at_utc": ack,
                "acknowledgement_status": ack_status,
                "delay_minutes": delay,
                "mature": mature,
                "review_maturity_basis": (
                    "RULE_QUALIFICATION"
                    if qualified is not None
                    else "VERIFIED_EVENT_SEARCH_END"
                ),
                "review_followup_mature": (
                    mature
                    if mature is not None
                    else study.observation_end - event.search_end >= followup
                ),
            }
        )
    return cases


def acknowledgement_report(study: IntakeReplayInput, cases: list[dict]) -> dict:
    statuses = {"ON_TIME", "LATE", "UNACKNOWLEDGED", "PENDING"}
    usable = [case for case in cases if case["acknowledgement_status"] in statuses]
    mature = [case for case in cases if case["mature"] is True]
    unknown_mature = sum(
        case["acknowledgement_status"] not in statuses for case in mature
    )
    unresolved = sum(case["mature"] is None for case in cases)
    summary = acknowledgement_time_summary(
        [case["case_id"] for case in usable],
        [study.point_id] * len(usable),
        [case["qualified_at_utc"].isoformat() for case in usable],
        [
            ack.isoformat() if (ack := case["first_human_ack_at_utc"]) else None
            for case in usable
        ],
        acknowledgement_window_minutes=study.acknowledgement_window_minutes,
        observation_end_utc=study.observation_end,
    )
    timely = summary["acknowledged_cases"]
    return {
        "resolved_mature_cases": len(mature),
        "pending_followup_cases": sum(case["mature"] is False for case in cases),
        "mature_cases_with_unknown_acknowledgement": unknown_mature,
        "unresolved_qualification_cases": unresolved,
        "coverage": timely / len(mature)
        if mature and not unknown_mature and not unresolved
        else None,
        "coverage_bounds_among_resolved_mature_cases": (
            [timely / len(mature), (timely + unknown_mature) / len(mature)]
            if mature
            else None
        ),
        "observed_case_summary": summary,
    }


def review_report(study: IntakeReplayInput, cases: list[dict]) -> dict:
    """Count missed reviews independently of an event's acknowledgement clock."""
    if study.adjudicated_reviews is None:
        return {"status": "COMPLETE_ADJUDICATED_REVIEW_LOG_REQUIRED", "metrics": None}
    unique = {}
    for review in study.adjudicated_reviews:
        if unique.setdefault(review.review_id, review) != review:
            raise ValueError(
                "repeated review IDs must have identical adjudication and timestamps"
            )
    reviewed_cases = {
        review.case_id for review in unique.values() if review.requires_review
    }
    mature = [case for case in cases if case["mature"] is True]
    mature_reviews = [case for case in cases if case["review_followup_mature"]]
    missed_reviews = [
        case for case in mature_reviews if case["case_id"] not in reviewed_cases
    ]
    days = len(study.eligible_local_days)
    reviews_in_calendar = [
        review for review in unique.values() if review.surfaced_at < study.schedule.end
    ]
    false_reviews = sum(not review.requires_review for review in reviews_in_calendar)
    return {
        "status": "MEASURED",
        "metrics": {
            "eligible_local_station_days": days,
            "unique_review_episodes": len(reviews_in_calendar),
            "linked_review_episodes_in_followup": len(unique)
            - len(reviews_in_calendar),
            "false_review_episodes": false_reviews,
            "false_reviews_per_station_day": false_reviews / days,
            "reviews_per_station_day": len(reviews_in_calendar) / days,
            "resolved_mature_cases": len(mature),
            "missed_among_resolved_mature_cases": sum(
                case["mature"] is True for case in missed_reviews
            ),
            "mature_review_cases": len(mature_reviews),
            "mature_review_cases_using_search_end": sum(
                case["qualified_at_utc"] is None for case in mature_reviews
            ),
            "pending_review_followup_cases": len(cases) - len(mature_reviews),
            "missed_event_count": len(missed_reviews),
        },
    }


def evaluate_intake(study: IntakeReplayInput) -> dict:
    schedule, rule = study.schedule, study.rule
    grouped: dict[datetime, list[Slot]] = defaultdict(list)
    for row in study.readings:
        grouped[row.observed_at.astimezone(UTC)].append((row.quality, row.value))
    sensor = replay_sensor(
        grouped,
        start=schedule.start.astimezone(UTC),
        end=schedule.end.astimezone(UTC),
        step=schedule.step,
        required_readings=rule.required_readings(schedule.interval_seconds),
        threshold=rule.threshold,
        inclusive=rule.comparison == ">=",
    )
    cases = linked_case_rows(study, sensor)
    eligible_days = set(study.eligible_local_days)
    zone = ZoneInfo(study.local_timezone)
    for case in cases:
        qualified = case["qualified_at_utc"]
        if (
            qualified is not None
            and qualified.astimezone(zone).date() not in eligible_days
        ):
            raise ValueError(
                "a reconstructed qualification falls outside the eligible calendar"
            )
    qualification_counts = Counter(case["qualification_status"] for case in cases)
    detected = qualification_counts["QUALIFIED"]
    replayable = detected + qualification_counts["NO_QUALIFICATION_ON_COMPLETE_WINDOW"]
    return {
        "data_class": study.data_class,
        "site_name": study.site_name,
        "point_id": study.point_id,
        "authorization_reference": study.authorization_reference,
        "source_revisions": study.source_revisions,
        "local_timezone": study.local_timezone,
        "schedule": schedule.model_dump(mode="json"),
        "rule": rule.model_dump(mode="json"),
        "observation_end_utc": study.observation_end.astimezone(UTC),
        "cohort": {
            "eligible_local_days": sorted(study.eligible_local_days),
            "verified_case_count": len(cases),
            "qualification_status_counts": dict(qualification_counts),
            "detected_verified_cases": detected,
            "verified_cases_with_evaluable_sensor_windows": replayable,
            "event_detection_fraction_among_evaluable_cases": detected / replayable
            if replayable
            else None,
        },
        "sensor_replay": {
            **sensor.summary(),
            "raw_reading_rows": len(study.readings),
            "repeated_timestamps": sum(len(rows) > 1 for rows in grouped.values()),
        },
        "input_arrival": report_intake_arrival(study, sensor, cases),
        "acknowledgement": acknowledgement_report(study, cases),
        "historical_review_workload": review_report(study, cases),
        "case_results": cases,
    }
