"""What the agents tell each other and what a person is told, as two typed records: a message and a case event."""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from hydroshield.roles import RoleId, TenantId

from .contracts import (
    CONTRACTS, CardSeen, CaseId, ConcernNote, Contract, Decision, Digest, EvidenceHandoff, HandoffRecord, Reason, ReviewId, ReviewResult,
    Text, TriageHandoff, VisionHandoff, read)
from .duty_contracts import CaseView, DutyNote, Findings
from .guardrail import GuardrailCheck
from .run_contracts import CasePlan, HumanChoice, ResearchHandoff, StepFailure, Time

EventKind = Literal["started", "evidence_checked", "ai_reviewed", "ai_skipped", "not_checked", "citation_dropped", "waiting_for_decision",
                    "decided", "handed_off", "acknowledged", "monitor_note", "refused", "case_acknowledged", "gap_flagged"]
Member = Literal["plan", "evidence", "vision", "satellite", "brief", "research", "triage", "challenger", "citations", "guardrail", "review", "person", "receiver",
                 "monitor"]
Chip = Literal["HOLD", "NO_HOLD", "AI_REVIEWED", "RULES_ONLY", "NOT_CHECKED", "CLAIM_DROPPED", "WAITING", "APPROVED", "REJECTED", "HANDED_OFF",
               "ACKNOWLEDGED", "LATE", "SEEN", "GAP"]
Engine = Literal["langgraph", "adk"]
EventId = Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]
# Where the bell puts each event. None means that the bell does not show it.
GROUPS: dict[str, str | None] = {
    "started": None, "evidence_checked": "FYI", "ai_reviewed": None, "ai_skipped": None, "not_checked": "REVIEW", "citation_dropped": "REVIEW",
    "waiting_for_decision": "DECIDE", "decided": None, "handed_off": "REVIEW", "acknowledged": None, "monitor_note": "REVIEW", "refused": "FYI",
    "case_acknowledged": None, "gap_flagged": None}  # The card of the waiting decision mentions a gap, so it adds no card.


def fingerprint(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


class CaseEvent(Contract):
    """One thing that happened to a case. It has no field that could decide, release or change anything."""

    id: EventId
    case_id: CaseId
    run_id: ReviewId
    tenant_id: TenantId
    kind: EventKind
    from_step: Member
    to_role: RoleId | None
    hold: bool | None  # Whether this step set or kept a hold. None when the step says nothing about it.
    group: Literal["DECIDE", "REVIEW", "FYI"] | None
    fingerprint: Digest  # Of the message that this event stands for.
    created_at: Time

    @model_validator(mode="after")
    def limits(self):
        if self.group != GROUPS[self.kind]:
            raise ValueError("Each kind of event has one fixed group.")
        if (self.kind == "waiting_for_decision") != (self.to_role == RoleId.SUPERVISOR and self.group == "DECIDE"):
            raise ValueError("Only a waiting decision goes to Decide now, and only to the supervisor.")
        return self


class CitationCheck(Contract):
    """What the citation check passes on: the claims that their sources support."""

    reasons: list[Reason]
    dropped: int = Field(ge=0)


class Refusal(Contract):
    """An attempt that the service refused. Nothing changed."""

    reason: Literal["WRONG_ROLE", "ALREADY_DECIDED", "HOLD_RELEASE", "RULE_NOT_MET"]
    role: RoleId
    attempted: Decision | Literal["RELEASE_HOLD", "ACKNOWLEDGE", "FLAG_GAP"]
    status: int = Field(ge=400, le=499)


class MonitorNote(Contract):
    title: Text
    text: Text


MESSAGES: dict[str, type[BaseModel]] = {model.__name__: model for model in (
    CasePlan, EvidenceHandoff, VisionHandoff, ResearchHandoff, TriageHandoff, ConcernNote, CitationCheck, GuardrailCheck, ReviewResult, HumanChoice, HandoffRecord, CardSeen,
    StepFailure, Refusal, MonitorNote, DutyNote)}
MessageKind = Literal["CasePlan", "EvidenceHandoff", "VisionHandoff", "ResearchHandoff", "TriageHandoff", "ConcernNote", "CitationCheck", "GuardrailCheck", "ReviewResult",
                      "HumanChoice", "HandoffRecord", "CardSeen", "StepFailure", "Refusal", "MonitorNote", "DutyNote"]


TITLES: dict[str, str] = {
    "plan": "Orchestrator", "evidence": "Evidence", "vision": "Camera", "satellite": "Satellite", "brief": "Brief", "research": "Research team", "triage": "Triage",
    "challenger": "Challenger", "citations": "Citation check", "guardrail": "Guardrail", "review": "Review coordinator", "person": "Person", "receiver": "Receiving team",
    "monitor": "Handover monitor"}
# Who may speak to whom. The steps of the graph come first, then the people. A test compares this with real runs.
EDGES: dict[str, tuple[str, ...]] = {
    "plan": ("evidence", "vision", "satellite"), "evidence": ("brief",), "vision": ("brief",), "satellite": ("brief",),
    "brief": ("research", "triage", "guardrail"), "research": ("triage",), "triage": ("challenger", "citations", "guardrail"), "challenger": ("citations",), "citations": ("guardrail",),
    "guardrail": ("review",),
    "review": ("person",), "person": ("review", "receiver"), "receiver": ("monitor",), "monitor": ("person",)}
# Runs from before the guardrail step went straight to the review. Their conversations must still open.
OLD_EDGES = {name: "review" for name in ("brief", "triage", "citations")}
Pattern = Literal["SPECIALIST", "HANDOFF", "CRITIC", "GUARDRAIL", "PERSON"]
Settles = Literal["RULES", "AI", "PERSON"]
# The job on the support desk, the pattern it stands for, and who settles the step. AI only ever suggests.
DUTIES: dict[str, tuple[str, Pattern, Settles]] = {
    "plan": ("Dispatcher", "HANDOFF", "RULES"), "evidence": ("Intake reader", "SPECIALIST", "RULES"), "vision": ("Camera reader", "SPECIALIST", "RULES"),
    "satellite": ("Satellite reader", "SPECIALIST", "RULES"), "research": ("Librarians", "SPECIALIST", "AI"), "triage": ("Desk analyst", "SPECIALIST", "AI"), "brief": ("Fact clerk", "HANDOFF", "RULES"),
    "review": ("Case summary", "HANDOFF", "RULES"), "challenger": ("Second opinion", "CRITIC", "AI"), "citations": ("Quality check", "CRITIC", "RULES"),
    "monitor": ("Handover watch", "CRITIC", "RULES"), "guardrail": ("Limit check", "GUARDRAIL", "RULES"),
    "person": ("Operator and supervisor", "PERSON", "PERSON"), "receiver": ("Follow-up", "PERSON", "PERSON")}
# What each receiver is asked to do, and the typed message it answers with. None: nothing is expected back.
ASKS: dict[str, tuple[str, str | None]] = {
    "evidence": ("Apply the fixed rule to the readings.", "EvidenceHandoff"), "vision": ("Say whether the camera model may be used.", "VisionHandoff"),
    "satellite": ("Compare the two water maps of this scene.", "EvidenceHandoff"), "brief": ("Join the results into one set of facts.", "EvidenceHandoff"),
    "research": ("Find the rules and sections this case needs.", "ResearchHandoff"),
    "triage": ("Propose one permitted step and cite facts.", "TriageHandoff"), "challenger": ("Look for a reason to hold this step.", "ConcernNote"),
    "citations": ("Check each claim against its sources.", "CitationCheck"), "guardrail": ("Repeat the limits before a person sees the case.", "GuardrailCheck"),
    "review": ("Put the result together for a person.", "ReviewResult"),
    "person": ("Acknowledge, forward or flag a gap.", "HumanChoice"), "receiver": ("Mark the handoff as received.", "CardSeen"),
    "monitor": ("Watch for late or missing handovers.", None)}
TOLD = {"HumanChoice": "Record this decision.", "Refusal": "Read why this was refused.", "MonitorNote": "Look at this handover.", "DutyNote": "Record this note."}  # These end a request.


class AiUsed(Contract):
    """Whether a real AI model wrote the message, or the fixed rules did."""

    source: Literal["AI", "REUSED_AI", "FAILED_AI"]
    provider: str | None
    model: str | None
    latency_ms: int = Field(ge=0)
    tokens: int | None


class SavedMessage(Contract):
    """One handoff, as the receiver got it. The payload is checked against its own contract again here."""

    id: EventId
    run_id: ReviewId
    case_id: CaseId
    position: int = Field(ge=1, le=99)
    from_agent: Member
    to_agents: list[Member] = Field(min_length=1, max_length=2)
    kind: MessageKind
    summary: Text
    steps: list[Text] = Field(max_length=24)  # What the sender did: rule checks and tool calls from the record. Never a model's hidden reasoning.
    payload: dict[str, Any]
    fingerprint: Digest
    hold: bool | None
    ai: AiUsed | None  # None: plain code or a person.
    found: Findings | None = None  # Only from the evidence and satellite agents.
    created_at: Time

    @model_validator(mode="after")
    def limits(self):
        read(MESSAGES[self.kind], self.payload)
        if self.fingerprint != fingerprint(self.payload):
            raise ValueError("The payload does not match its fingerprint.")
        if not set(self.to_agents) <= {*EDGES[self.from_agent], OLD_EDGES.get(self.from_agent)}:
            raise ValueError("That agent may not send to that receiver.")
        return self


class Ask(Contract):
    """What one receiver is asked to do, and the typed message that is expected back."""

    to_agent: Member
    intent: Text
    expects: MessageKind | None


class TeamMessage(SavedMessage):
    """A saved handoff with its place in the conversation: what it asks, and which message it answers."""

    asks: list[Ask] = Field(min_length=1, max_length=2)
    in_reply_to: list[EventId] = Field(max_length=2)


class Conversation(Contract):
    """Every message of one run, in order."""

    run_id: ReviewId
    case_id: CaseId
    engine: Engine
    chips: list[Chip]
    waiting: bool  # True until a person decides.
    view: CaseView  # Reading, rule and human decision.
    messages: list[TeamMessage] = Field(min_length=1)


class CaseEventFeed(Contract):
    events: list[CaseEvent]
    cursor: int = Field(ge=0)  # Send it back as `since` to get only newer events. Notes from the monitor are always included.


class CaseEventQuery(BaseModel):
    """The query string of GET /agents/api/case-events."""

    model_config = ConfigDict(extra="forbid")

    case_id: CaseId | None = None
    since: int = Field(default=0, ge=0)


CONTRACTS.update({
    "case-event": (CaseEvent, "Each step, through one function", "Case chips, the bell and the pop-up", "Fixed kinds. No field can decide or release."),
    "case-event-feed": (CaseEventFeed, "Record log", "Agentic actions page", "Only this visitor's events."),
    "case-event-query": (CaseEventQuery, "Agentic actions page", "Record log", "The query string."),
    "team-message": (TeamMessage, "Each agent", "The next agent and the conversation view", "The payload must pass its own contract."),
    "conversation": (Conversation, "Record log", "Agentic actions page", "Every message of one run, in order."),
    "citation-check": (CitationCheck, "Citation check", "Guardrail", "Only claims that their sources support."),
    "guardrail-check": (GuardrailCheck, "Guardrail", "Review coordinator", "Plain code. A blocked limit adds a hold. Nothing clears one."),
    "refusal": (Refusal, "Review coordinator", "The person who tried, and the supervisor", "Nothing changed."),
})
