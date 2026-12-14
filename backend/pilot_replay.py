"""Apply separately logged synthetic route and acknowledgement events to a new arm."""

from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from hydroshield.evaluation.pilot_cohort import Digest, Identifier
from hydroshield.research_runs import receipt_digest

from .app.schemas import PilotMetricsRequest, PilotReviewOutcome
from .pilot_case_detail import PilotCaseAdjudication


class ReplayRoute(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    case_id: Identifier
    prior_case_evidence_sha256: Digest
    delivered_at_utc: AwareDatetime
    review_id: str = Field(min_length=1, max_length=128)
    operator_acknowledged_at_utc: AwareDatetime | None


class PilotRoutingReplay(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1]
    replay_id: Identifier
    source_comparison_sha256: Digest
    routes: list[ReplayRoute] = Field(min_length=1)


def apply_replay(
    replay: PilotRoutingReplay,
    original: PilotMetricsRequest,
    adjudication: PilotCaseAdjudication,
    matched: dict,
) -> tuple[PilotMetricsRequest, PilotCaseAdjudication]:
    if replay.source_comparison_sha256 != receipt_digest(matched["comparison"]):
        raise ValueError("the replay belongs to a different source comparison")
    if replay.replay_id == adjudication.adjudication_revision:
        raise ValueError("the replay requires a new revision")

    board = {entry["case_id"]: entry for entry in matched["case_drilldown"]["cases"]}
    routes = {route.case_id: route for route in replay.routes}
    if len(routes) != len(replay.routes) or routes.keys() != set(
        adjudication.pilot_missed_case_ids
    ):
        raise ValueError("replay cases must match the independently adjudicated misses")

    review_ids = {review.review_id for review in original.reviews}
    request = original.model_copy(deep=True)
    for case in request.cases:
        route = routes.get(case.case_id)
        if route is None:
            continue
        trace = board[case.case_id]
        if route.prior_case_evidence_sha256 != trace["case_evidence_sha256"]:
            raise ValueError("replay has stale original case evidence")
        if case.acknowledged_at_utc is not None:
            raise ValueError("replay cannot replace a recorded acknowledgement")
        deadline = datetime.fromisoformat(trace["deadline_at_utc"])
        if not case.anomaly_onset_utc <= route.delivered_at_utc <= deadline:
            raise ValueError(
                "a corrected route must be delivered by the original deadline"
            )
        ack = route.operator_acknowledged_at_utc
        if ack is not None and ack < route.delivered_at_utc:
            raise ValueError("a replay acknowledgement cannot precede delivery")
        if route.review_id in review_ids:
            raise ValueError("replay review IDs must be new and unique")
        review_ids.add(route.review_id)
        case.acknowledged_at_utc = ack
        request.reviews.append(
            PilotReviewOutcome(
                review_id=route.review_id,
                station_id=case.station_id,
                observed_at_utc=route.delivered_at_utc,
                reference_requires_review=True,
            )
        )

    # Timely routing resolves the routing adjudication. Only a separate operator
    # event changes acknowledgement coverage. Each delivered review adds workload.
    request.missed_event_count = original.missed_event_count - len(routes)
    revised_adjudication = adjudication.model_copy(
        update={
            "adjudication_revision": replay.replay_id,
            "pilot_missed_case_ids": [],
        }
    )
    return PilotMetricsRequest.model_validate(
        request.model_dump()
    ), revised_adjudication
