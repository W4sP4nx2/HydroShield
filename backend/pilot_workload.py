"""Rehearse late acknowledgements and exact duplicate review suppression."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from hydroshield.evaluation.pilot_cohort import Digest, Identifier
from hydroshield.research_runs import receipt_digest

from .app.schemas import PilotMetricsRequest
from .pilot_replay import ReplayRoute


class ReviewPacket(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    review_id: Identifier
    packet_id: Identifier
    payload_sha256: Digest


class PilotWorkloadReplay(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1]
    replay_id: Identifier
    workload_policy_revision: Identifier
    source_comparison_sha256: Digest
    source_request_sha256: Digest
    acknowledgements: list[ReplayRoute] = Field(min_length=1)
    review_packets: list[ReviewPacket] = Field(min_length=1)


def replay_acknowledgements(
    fixture: PilotWorkloadReplay, request: PilotMetricsRequest, source: dict
) -> tuple[PilotMetricsRequest, list[dict]]:
    if fixture.source_comparison_sha256 != receipt_digest(source["comparison"]) or (
        fixture.source_request_sha256 != receipt_digest(request.model_dump(mode="json"))
    ):
        raise ValueError("acknowledgement replay belongs to different source records")

    cases = {case["case_id"]: case for case in source["case_drilldown"]["cases"]}
    remaining = {
        case_id
        for case_id, trace in cases.items()
        if trace["pilot"]["status"] in {"LATE", "UNACKNOWLEDGED"}
        and trace["pilot"]["independently_missed"] is False
    }
    events = {route.case_id: route for route in fixture.acknowledgements}
    if events.keys() != remaining or len(events) != len(fixture.acknowledgements):
        raise ValueError(
            "acknowledgement replay must bind every remaining timing exception"
        )

    reviews = {review.review_id: review for review in request.reviews}
    replay = request.model_copy(deep=True)
    traces = []
    for case in replay.cases:
        route = events.get(case.case_id)
        if route is None:
            continue
        trace = cases[case.case_id]
        if route.prior_case_evidence_sha256 != trace["case_evidence_sha256"]:
            raise ValueError("acknowledgement replay has stale case evidence")
        review = reviews.get(route.review_id)
        if (
            review is None
            or review.station_id != case.station_id
            or (review.observed_at_utc != case.anomaly_onset_utc)
        ):
            raise ValueError(
                "acknowledgement replay must reuse the original case review"
            )

        deadline = datetime.fromisoformat(trace["deadline_at_utc"])
        ack = route.operator_acknowledged_at_utc
        if (
            ack is None
            or not case.anomaly_onset_utc <= route.delivered_at_utc <= ack <= deadline
        ):
            raise ValueError(
                "acknowledgement replay requires separate ordered delivery and acknowledgement by deadline"
            )
        case.acknowledged_at_utc = ack
        traces.append(
            {**route.model_dump(mode="json"), "prior_outcome": trace["pilot"]}
        )

    return PilotMetricsRequest.model_validate(replay.model_dump()), traces


def deduplicate_review_packets(
    request: PilotMetricsRequest, evidence: list[ReviewPacket]
) -> tuple[PilotMetricsRequest, dict]:
    by_review = {packet.review_id: packet for packet in evidence}
    review_ids = {review.review_id for review in request.reviews}
    if len(by_review) != len(evidence) or not by_review.keys() <= review_ids:
        raise ValueError(
            "duplicate review evidence IDs or evidence without a source review"
        )

    first_packet_review = {}
    duplicates = {}
    for review in sorted(request.reviews, key=lambda review: review.observed_at_utc):
        packet = by_review.get(review.review_id)
        if packet is None:
            continue
        identity = (review.station_id, packet.packet_id, packet.payload_sha256)
        first = first_packet_review.setdefault(identity, review)
        if first.observed_at_utc < review.observed_at_utc:
            duplicates[review.review_id] = first.review_id

    # Check independent labels after the policy has made all of its decisions.
    warranted = {
        review.review_id
        for review in request.reviews
        if review.reference_requires_review
    }
    if warranted & duplicates.keys():
        raise ValueError("deduplication would remove a warranted review")

    false_reviews = [
        review for review in request.reviews if not review.reference_requires_review
    ]
    if any(review.review_id not in by_review for review in false_reviews):
        raise ValueError("the replay requires packet evidence for every false review")
    trace = [
        {
            **by_review[review.review_id].model_dump(mode="json"),
            "station_id": review.station_id,
            "observed_at_utc": review.model_dump(mode="json")["observed_at_utc"],
            "earlier_review_id": duplicates.get(review.review_id),
            "disposition": "SUPPRESS_EXACT_DUPLICATE"
            if review.review_id in duplicates
            else "KEEP_DISTINCT_PACKET",
        }
        for review in false_reviews
    ]
    kept = [review for review in request.reviews if review.review_id not in duplicates]
    result = PilotMetricsRequest.model_validate(
        {**request.model_dump(), "reviews": kept}
    )
    return result, {
        "false_review_trace": trace,
        "warranted_review_ids": sorted(warranted),
    }
