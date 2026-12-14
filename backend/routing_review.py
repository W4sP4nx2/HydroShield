"""Typed A2A envelopes and the deterministic synthetic routing reviewer."""

from __future__ import annotations

from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field

from hydroshield.evaluation.pilot_cohort import Digest, Identifier
from hydroshield.research_runs import receipt_digest

from .app.schemas import AuditRecordProposal
from .pilot_case_detail import PilotCaseTrace


class RoutingModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class RoutingTicket(RoutingModel):
    schema_version: Literal[1]
    purpose: Literal["REVIEW_MISSED_ROUTE"]
    case_id: Identifier
    matched_cohort_sha256: Digest
    case_evidence_sha256: Digest


class TicketPart(RoutingModel):
    data: RoutingTicket
    media_type: str | None = Field(default=None, alias="mediaType")


class RoutingMessage(RoutingModel):
    message_id: Identifier = Field(alias="messageId")
    role: Literal["ROLE_USER"]
    parts: tuple[TicketPart] = Field(min_length=1, max_length=1, strict=False)


class RoutingSendConfiguration(RoutingModel):
    accepted_output_modes: list[str] = Field(default_factory=list, alias="acceptedOutputModes")
    return_immediately: bool = Field(default=False, alias="returnImmediately")
    history_length: int | None = Field(default=None, alias="historyLength", ge=0)
    push_notification: dict[str, object] | None = Field(
        default=None, alias="taskPushNotificationConfig",
    )


class SendRoutingMessage(RoutingModel):
    message: RoutingMessage
    configuration: RoutingSendConfiguration = Field(default_factory=RoutingSendConfiguration)


class RoutingFinding(RoutingModel):
    ticket: RoutingTicket
    evidence: PilotCaseTrace
    recommendation: Literal["RECONCILE_ROUTING_LOG"]
    outcome: Literal["HUMAN_REVIEW_REQUIRED"]
    summary: str


class FindingPart(RoutingModel):
    data: RoutingFinding
    media_type: Literal["application/json"] = Field(
        default="application/json", serialization_alias="mediaType",
    )


class RoutingArtifact(RoutingModel):
    artifact_id: str = Field(serialization_alias="artifactId")
    name: str = "Synthetic routing finding"
    parts: tuple[FindingPart]


class CompletedRoutingStatus(RoutingModel):
    state: Literal["TASK_STATE_COMPLETED"] = "TASK_STATE_COMPLETED"


class RoutingTask(RoutingModel):
    id: str
    context_id: str = Field(serialization_alias="contextId")
    status: CompletedRoutingStatus
    artifacts: tuple[RoutingArtifact]


class SendRoutingResponse(RoutingModel):
    task: RoutingTask


class RecordRoutingAudit(RoutingModel):
    proposal_sha256: Digest


class ApproveRoutingAudit(RecordRoutingAudit):
    confirmed: Literal[True]


def routing_evidence(
    rows: list[dict],
) -> dict[str, tuple[RoutingTicket, PilotCaseTrace]]:
    registered = {}
    for row in rows:
        case = PilotCaseTrace.model_validate(
            {key: value for key, value in row.items() if key != "case_evidence_sha256"}
        )
        if case.pilot.independently_missed is not True:
            continue
        digest = receipt_digest(case.model_dump(mode="json"))
        if digest != row["case_evidence_sha256"]:
            raise ValueError("routing handoff evidence digest mismatch")
        registered[case.case_id] = (
            RoutingTicket(
                schema_version=1,
                purpose="REVIEW_MISSED_ROUTE",
                case_id=case.case_id,
                matched_cohort_sha256=case.matched_cohort_sha256,
                case_evidence_sha256=digest,
            ),
            case,
        )
    return registered


def routing_finding(ticket: RoutingTicket, evidence: PilotCaseTrace) -> RoutingFinding:
    return RoutingFinding(
        ticket=ticket,
        evidence=evidence,
        recommendation="RECONCILE_ROUTING_LOG",
        outcome="HUMAN_REVIEW_REQUIRED",
        summary=(
            f"Reconcile the routing log for {ticket.case_id} against its registered "
            "intake deadline. The synthetic adjudication records a missed route."
        ),
    )


def routing_proposal(finding: RoutingFinding) -> AuditRecordProposal:
    return AuditRecordProposal(
        record_type="EVIDENCE_NOTE",
        status="NEEDS_HUMAN_REVIEW",
        note=finding.summary,
        evidence_ids=[
            finding.ticket.case_id,
            finding.ticket.case_evidence_sha256,
            finding.ticket.matched_cohort_sha256,
        ],
    )


def routing_task(run_id: str, finding: RoutingFinding) -> RoutingTask:
    ticket = finding.ticket
    context_id = uuid5(
        NAMESPACE_URL, f"hydroshield-routing:{run_id}:{ticket.matched_cohort_sha256}"
    )
    task_id = uuid5(context_id, ticket.case_evidence_sha256)
    return RoutingTask(
        id=str(task_id),
        context_id=str(context_id),
        status=CompletedRoutingStatus(),
        artifacts=(
            RoutingArtifact(
                artifact_id=str(uuid5(task_id, "routing-finding")),
                parts=(FindingPart(data=finding),),
            ),
        ),
    )
