"""Typed handoffs between the agents. Each one is checked when it is sent and again when it is received."""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from functools import lru_cache
from itertools import pairwise
from typing import Annotated, Any, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from hydroshield.agent_card import AgentCard
from hydroshield.roles import RoleCard, RoleId, TenantId

ACTIONS = {
    "REFER_WATER_QUALITY": "Acknowledge the case, then refer it to the water-quality analyst.",
    "CHECK_SENSOR_FEED": "Keep the case on hold and refer the feed fault to the OT lead.",
    "SEND_TO_SATELLITE_ANALYST": "Keep the scene on hold and send both water maps to a satellite analyst.",
    "REQUEST_FIELD_CHECK": "Keep the case on hold and ask the field verification lead to check the river.",
    "REQUEST_LAB_SAMPLE": "Keep the case on hold and ask the laboratory for a confirmation sample.",
    "REQUEST_MORE_EVIDENCE": "Ask for more evidence before anyone acts on this case.",
}
HANDOFFS = {
    "REFER_WATER_QUALITY": "Water-quality analyst",
    "CHECK_SENSOR_FEED": "OT lead",
    "SEND_TO_SATELLITE_ANALYST": "Satellite analyst",
    "REQUEST_FIELD_CHECK": "Field verification lead",
    "REQUEST_LAB_SAMPLE": "Qualified laboratory",
    "REQUEST_MORE_EVIDENCE": "Duty operator",
}
SCOPES = {
    "NO_QUESTION": "",
    "ANSWERED_BY_EVIDENCE": "The cited facts below are the evidence that relates to your question.",
    "NOT_IN_EVIDENCE": "The case evidence does not answer that question.",
    "SAFETY_OR_CONTROL": (
        "HydroShield cannot decide drinking-water safety, treatment or plant control. "
        "Contact the utility and its qualified laboratory."
    ),
}
CONCERNS = {
    "NONE": "No extra concern raised.",
    "MISSING_OR_STALE_DATA": "Some readings are missing or too old.",
    "SOURCES_DISAGREE": "The evidence sources do not agree with each other.",
    "ACTION_NOT_SUPPORTED": "The cited facts do not support the suggested action.",
}
AGENTS = {
    "evidence": ("Evidence agent", "Applies the fixed rule for the case and lists the checked facts.", False),
    "vision": ("Vision agent", "Asks the FastAPI model service whether the camera model may be used.", False),
    "satellite": ("Satellite agent", "Runs the trained SegFormer + LoRA model and compares it with a water index.", False),
    "triage": ("Triage agent", "Chooses one permitted next step and cites the facts for it.", True),
    "challenger": ("Challenger agent", "Looks for a reason to hold the triage choice.", True),
    "review": ("Review coordinator", "Puts the result together and waits for a person. Another program can ask it for a whole review.", False),
}
HOLD_ACTIONS = {"CHECK_SENSOR_FEED", "SEND_TO_SATELLITE_ANALYST", "REQUEST_FIELD_CHECK", "REQUEST_LAB_SAMPLE"}  # These steps always keep the hold.


# What the triage agent may ask for next.
NextMove = Literal["FINISH", "SECOND_CHECK"]


def _enum(name: str, values) -> type[StrEnum]:
    return StrEnum(name, {str(value).upper().replace(" ", "_").replace("-", "_"): value for value in values})


Action = _enum("Action", ACTIONS)
Role = _enum("Role", HANDOFFS.values())
Scope = _enum("Scope", SCOPES)
Concern = _enum("Concern", CONCERNS)
CheckedConcern = _enum("CheckedConcern", [*CONCERNS, "NOT_CHECKED"])
Agent = _enum("Agent", AGENTS)
Receiver = _enum("Receiver", [*AGENTS, "person"])
CaseState = _enum("CaseState", ["QUALIFIED", "HELD"])
DataClass = _enum("DataClass", ["SYNTHETIC", "PUBLIC_RESEARCH"])
Mode = _enum("Mode", ["RULES_ONLY", "AI_ASSISTED", "RULES_FALLBACK"])
Effort = _enum("Effort", ["RULES", "TRIAGE", "FULL"])
Outcome = _enum("Outcome", ["DONE", "RULES", "SKIPPED", "FAILED", "WAITING"])
Decision = _enum("Decision", ["APPROVE", "REJECT"])
AlertKind = _enum("AlertKind", ["CASE_HELD", "CASE_WAITING", "CASE_ACKNOWLEDGED", "SERVICE", "MODEL_REVISION"])
CardKind = _enum("CardKind", ["HOLD_REVIEW", "HANDOFF_WAITING", "CHALLENGER_CONCERN", "HANDOVER_CHECK", "ALERT", "DECISION_WAITING", "HANDED_OFF"])
Severity = _enum("Severity", ["info", "warning"])
HydroScope = _enum("HydroScope", ["ANSWERED", "INTRO", "SAFETY_OR_CONTROL", "NOT_IN_SOURCES"])
HydroMode = _enum("HydroMode", ["SOURCES_ONLY", "AI_ASSISTED"])

CaseId = Annotated[str, Field(pattern=r"^[A-Z]{2,8}-[0-9]{2}$")]
FactId = Annotated[str, Field(pattern=r"^[A-Z][0-9]{1,2}$")]
Facts = dict[FactId, Annotated[str, Field(min_length=1, max_length=500)]]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
ReviewId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
Code = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_:.-]{0,59}$")]
Text = Annotated[str, Field(min_length=1, max_length=600)]


class Contract(BaseModel):
    """Our own messages: exact types, and an unknown field is an error."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class External(BaseModel):
    """Messages another company's or service's software writes. Only the named fields are read."""

    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)


class ContractError(RuntimeError):
    """An agent produced or received a message outside its contract."""

    def __init__(self, name: str) -> None:
        super().__init__("An agent handoff broke its contract and was stopped.")
        self.contract = name


Model = TypeVar("Model", bound=BaseModel)


def read(model: type[Model], value: Any) -> Model:
    """Check a message in its JSON form, the way another program would receive it."""
    return model.model_validate_json(json.dumps(value))


def checked(model: type[BaseModel], value: Any) -> dict:
    """Return the message unchanged when it meets its contract, or stop it."""
    try:
        return read(model, value).model_dump(mode="json", exclude_unset=True)
    except (ValidationError, TypeError, ValueError):
        raise ContractError(model.__name__) from None


class Usage(Contract):
    provider: str
    model: str
    latency_ms: int = Field(ge=0)
    tokens: int | None = None
    cost_usd: float | None = None
    cached: bool = False  # True when an earlier answer was reused, so no new request was made.


def clean_usage(usage: dict) -> dict:
    """A provider's token and cost figures are not under our control. Keep them only when they are numbers."""
    tokens, cost = usage.get("tokens"), usage.get("cost_usd")
    return {**usage, "provider": str(usage.get("provider")), "model": str(usage.get("model")),
            "tokens": tokens if type(tokens) is int else None,
            "cost_usd": float(cost) if type(cost) in (int, float) else None}


class AgentUsage(Usage):
    agent: Literal["research", "triage", "challenger"]


class EvidenceHandoff(Contract):
    case_id: CaseId
    state: CaseState
    facts: Facts = Field(min_length=1)
    default_action: Action
    allowed_actions: list[Action] = Field(min_length=1)
    evidence_sha256: Digest
    data_class: DataClass

    @model_validator(mode="after")
    def limits(self):
        if self.default_action not in self.allowed_actions or "C1" not in self.facts:
            raise ValueError("The default step must be permitted and fact C1 must be present.")
        if self.state == "HELD" and "REFER_WATER_QUALITY" in self.allowed_actions:
            raise ValueError("A held case cannot offer the step for a qualified case.")
        if self.case_id.startswith("SAT-") and self.state != "HELD":
            raise ValueError("A satellite scene always stays on hold.")
        return self


class VisionHandoff(Contract):
    status: Code
    blockers: list[Code]
    evidence_basis: Code
    fact: Text


class Reason(Contract):
    """One claim by the AI and the facts (R1, L1) or scenario sections (K1) it rests on."""

    claim: Text
    cites: list[FactId] = Field(min_length=1, max_length=6)


class TriageHandoff(Contract):
    action: Action
    cited_fact_ids: list[FactId] = Field(min_length=1, max_length=8)
    question_scope: Scope
    reasons: list[Reason] = Field(default_factory=list, max_length=6)
    next: NextMove = "FINISH"


class ChallengeHandoff(Contract):
    concern: Concern
    cited_fact_ids: list[FactId] = Field(min_length=1, max_length=8)


class TriageReply(TriageHandoff):
    usage: Usage


class ChallengeReply(ChallengeHandoff):
    usage: Usage


class ConcernNote(Contract):
    code: CheckedConcern
    text: Text
    cited: list[FactId]


class VisionSummary(Contract):
    status: Code
    blockers: list[Code]


class TraceStep(Contract):
    """One handoff: what an agent read and suggested, who gets it next, and whether the case is on hold."""

    agent: Agent
    outcome: Outcome
    engine: Text
    read: Text
    detail: Text
    hands_to: Receiver
    hold: bool


class ReviewResult(Contract):
    review_id: ReviewId
    case_id: CaseId
    case_state: CaseState
    evidence_sha256: Digest
    data_class: DataClass
    mode: Mode
    notice: str
    action: Action
    action_text: Text
    answer: str
    cited: list[FactId] = Field(min_length=1)
    concern: ConcernNote | None
    hold: bool
    vision: VisionSummary
    effort: Effort
    reasons: list[Reason] = Field(max_length=3)  # Only claims that passed the citation check.
    claims_dropped: int = Field(ge=0)
    usage: list[AgentUsage]
    human_decision: Literal["AWAITING"]
    facts: Facts
    trace: list[TraceStep] = Field(min_length=4)

    @model_validator(mode="after")
    def limits(self):
        holds = [self.case_state == "HELD", *(step.hold for step in self.trace), self.hold]
        if any(before and not after for before, after in pairwise(holds)):
            raise ValueError("A handoff cannot clear a hold.")
        if not self.hold and (self.action in HOLD_ACTIONS or (self.concern and self.concern.code != "NONE")):
            raise ValueError("This step or concern needs a hold.")
        route = [*(step.agent.value for step in self.trace), "person"]
        if any(step.hands_to != receiver for step, receiver in zip(self.trace, route[1:], strict=True)):
            raise ValueError("Each step must hand to the next one, and the last to a person.")
        if self.reasons and self.mode != "AI_ASSISTED":
            raise ValueError("Only an AI answer has claims.")
        if not set(self.cited) <= self.facts.keys() or self.action_text != ACTIONS[self.action]:
            raise ValueError("Cited facts and the step text must match the case.")
        return self


class ReviewRequest(Contract):
    case_id: str = Field(min_length=1, max_length=40)
    question: str = Field(default="", max_length=300)


class ReviewStart(ReviewRequest):
    """What the dashboard sends to POST /agents/api/review."""

    engine: Literal["langgraph", "adk"] = "langgraph"


class AgentTask(ReviewRequest):
    action: Action | None = None


class DecisionRequest(Contract):
    review_id: str = Field(min_length=1, max_length=32)
    decision: Decision
    reviewer: str = Field(min_length=1, max_length=40, pattern=r"^[\w .-]+$")


def record_digest(record: dict) -> str:
    body = {name: value for name, value in record.items() if name != "record_sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


class Receipt(Contract):
    recorded_at_utc: str = Field(pattern=r"^\d{4}-\d\d-\d\dT[\d:.]+\+00:00$")
    reviewer: str = Field(min_length=1, max_length=40)
    decision: Decision
    execution_mode: Literal["LOCAL_SIMULATION"]
    handoff_to: Role | None
    review_id: ReviewId
    case_id: CaseId
    evidence_sha256: Digest
    mode: Mode
    action: Action
    hold: bool
    cited: list[FactId] = Field(min_length=1)
    reviewer_role: RoleId | None = None  # Receipts from before roles existed have neither of these two.
    tenant: TenantId | None = None
    record_sha256: Digest

    @model_validator(mode="after")
    def limits(self):
        if self.handoff_to != (HANDOFFS[self.action] if self.decision == "APPROVE" else None):
            raise ValueError("Only an approved step is handed on, and only to its own role.")
        if self.action in HOLD_ACTIONS and not self.hold:
            raise ValueError("A decision cannot clear a hold.")
        if self.record_sha256 != record_digest(self.model_dump(mode="json", exclude_unset=True)):
            raise ValueError("The receipt does not match its own hash.")
        return self


def receipt_for(review: dict, decision: str, reviewer: str, at: str, role: str, tenant: str) -> dict:
    """Turn one checked review and one human decision into a receipt. The hold is copied, never chosen."""
    review = checked(ReviewResult, review)
    record = {
        "recorded_at_utc": at, "reviewer": reviewer, "decision": decision, "execution_mode": "LOCAL_SIMULATION",
        "handoff_to": HANDOFFS[review["action"]] if decision == "APPROVE" else None,
        **{name: review[name] for name in ("review_id", "case_id", "evidence_sha256", "mode", "action", "hold", "cited")},
        "reviewer_role": role, "tenant": tenant,
    }
    return checked(Receipt, {**record, "record_sha256": record_digest(record)})


class Alert(Contract):
    id: str = Field(pattern=r"^[0-9a-f]{16}$")
    kind: AlertKind
    severity: Severity
    source: Text
    message: Text
    created_at: str = Field(pattern=r"^\d{4}-\d\d-\d\d")
    needs_person: bool


class HandoffRecord(Contract):
    """An approved step and the role it was handed to. Nothing is sent: this is a simulation."""

    review_id: ReviewId
    case_id: CaseId
    action: Action
    handoff_to: Role
    hold: bool
    execution_mode: Literal["LOCAL_SIMULATION"]
    approved_by: str = Field(min_length=1, max_length=40)
    approver_role: RoleId | None = None
    tenant: TenantId | None = None
    receipt_sha256: Digest

    @model_validator(mode="after")
    def limits(self):
        if self.handoff_to != HANDOFFS[self.action] or (self.action in HOLD_ACTIONS and not self.hold):
            raise ValueError("A step goes only to its own role, and a handoff cannot clear a hold.")
        return self


class ActionCard(Contract):
    """One question or action that needs a person."""

    id: str = Field(pattern=r"^[0-9a-f]{16}$")
    kind: CardKind
    title: Text
    detail: Text
    case_id: CaseId | None
    review_id: ReviewId | None
    hold: bool
    created_at: str = Field(pattern=r"^\d{4}-\d\d-\d\d")
    roles: list[RoleId] = Field(default_factory=list)  # Who the card is for.
    tenant: TenantId | None = None
    group: Literal["DECIDE", "REVIEW", "FYI"] = "REVIEW"  # What the current role must do with it.
    updates: int = Field(default=1, ge=1)  # How many open notes about the case this card stands for.
    popup: bool = False  # The first waiting decision of a case, for the role that can decide. The page shows it once.

    @model_validator(mode="after")
    def limits(self):
        if self.kind in ("HOLD_REVIEW", "CHALLENGER_CONCERN") and not self.hold:
            raise ValueError("This card belongs to a case on hold.")
        if self.popup and (self.kind != "DECISION_WAITING" or self.group != "DECIDE"):
            raise ValueError("Only a waiting decision may open a pop-up.")
        if (self.kind == "ALERT") != (self.case_id is None):
            raise ValueError("Only an alert has no case to open.")
        return self


class CardFeed(Contract):
    """At most one card for each case. Only the cards that ask for work are counted."""

    cards: list[ActionCard]
    unread: int = Field(ge=0)

    @model_validator(mode="after")
    def totals(self):
        if self.unread != sum(card.group != "FYI" for card in self.cards):
            raise ValueError("The count must match the cards that ask for work.")
        cases = [card.case_id for card in self.cards if card.case_id]
        if len(cases) != len(set(cases)):
            raise ValueError("A case has one card.")
        return self


class CardAck(Contract):
    card_id: str = Field(pattern=r"^[0-9a-f]{16}$")


class CardSeen(CardAck):
    """A person has seen a card. The case keeps its hold."""

    case_id: CaseId | None
    hold: bool
    role: RoleId | None = None
    tenant: TenantId | None = None


class IntakeStep(Contract):
    """Where a case stands on the intake page, so its alert can follow. OPEN means nobody has acted. No name and no new evidence."""

    case_id: Literal["INTAKE-01", "INTAKE-02"]
    step: Literal["OPEN", "ACKNOWLEDGED", "REFERRED"]

    @model_validator(mode="after")
    def held_case(self):
        if self.case_id == "INTAKE-02" and self.step == "ACKNOWLEDGED":
            raise ValueError("A case on hold cannot be acknowledged.")
        return self


class IntakeRecord(IntakeStep):
    """The step with the role that took it. The case keeps its hold."""

    role: RoleId
    tenant: TenantId


class StoreCheck(Contract):
    """The result of recomputing the record log's hash chain."""

    status: Literal["INTACT", "BROKEN"]
    store: Literal["SQLite", "Postgres"]
    rows: int = Field(ge=0)
    head_sha256: Digest
    first_broken_row: int | None
    matches_saved: bool | None


class AlertFeed(Contract):
    alerts: list[Alert]
    open: int = Field(ge=0)
    needs_person: int = Field(ge=0)

    @model_validator(mode="after")
    def totals(self):
        if self.open != len(self.alerts) or self.needs_person != sum(item.needs_person for item in self.alerts):
            raise ValueError("The totals must match the alerts.")
        return self


class HydroTurn(Contract):
    role: Literal["user", "hydro"]
    text: str = Field(max_length=600)


class SharedRecords(Contract):
    """How full the shared store of the public site is. Numbers only."""

    visitors: int = Field(ge=0)
    kept_kb: int = Field(ge=0)
    limit_kb: int = Field(ge=0)
    redis_memory_kb: int = Field(ge=0)
    commands_per_second: int = Field(ge=0)
    connections: int = Field(ge=0)
    removed_early: int = Field(ge=0)
    hours: int = Field(ge=0)


class HydroQuestion(Contract):
    message: str = Field(min_length=1, max_length=300)
    history: list[HydroTurn] = Field(default_factory=list, max_length=6)
    language: Literal["en", "pt-BR", "th"] = "en"
    model: str = Field(default="", max_length=80)  # One of backend/agents/models.py. Empty means the usual model.


class HydroDraft(Contract):
    """What the AI may return to Hydro, before its citations and numbers are checked."""

    answer: str = Field(max_length=1200)
    citations: list[int]
    scope: Literal["ANSWERED", "SAFETY_OR_CONTROL", "NOT_IN_SOURCES"]


class HydroSource(Contract):
    source: Text
    heading: Text


class HydroUsage(Contract):
    provider: str
    model: str
    latency_ms: int = Field(ge=0)
    cached: bool = False
    tokens: int | None = None


class HydroStep(Contract):
    """What one agent of the Hydro team did. Counts only."""

    agent: Literal["rules", "cases", "operations", "background", "records", "gauges", "papers", "writer", "critic"]
    searches: int = Field(ge=0, le=2)
    kept: int = Field(ge=0, le=12)  # Sections kept, cited or checked.


class HydroAnswer(Contract):
    """Hydro explains. It has no action, decision or hold field, so it cannot change a case."""

    answer: str = Field(min_length=1, max_length=3000)
    scope: HydroScope
    mode: HydroMode
    label: str
    notice: str
    sources: list[HydroSource]
    suggestions: list[str]
    usage: HydroUsage | None
    team: list[HydroStep] = Field(default_factory=list, max_length=8)  # Empty when no AI answered.

    @model_validator(mode="after")
    def limits(self):
        if (self.scope == "ANSWERED") != bool(self.sources):
            raise ValueError("An answer names its scenario, and a refusal names none.")
        return self


class SatelliteImage(Contract):
    id: str = Field(pattern=r"^COPERNICUS/S2(_SR)?_HARMONIZED/\w+$")
    taken_at_utc: str
    tile_cloud_percent: float = Field(ge=0, le=100)


class ImageSource(Contract):
    source: Literal["Saved copy from Sen1Floods11", "Google Earth Engine"]
    collection: str | None = None
    level: str | None = None
    images: list[SatelliteImage] | None = None
    cloud_mask: str | None = None
    clear_share: float | None = Field(default=None, ge=0, le=1)
    pixel_sha256: Digest | None = None
    fetched_at_utc: str | None = None

    @model_validator(mode="after")
    def traceable(self):
        if self.source == "Google Earth Engine" and not (self.images and self.pixel_sha256 and self.collection):
            raise ValueError("A live image must name its collection, image and pixel hash.")
        return self


Share = Annotated[float, Field(ge=0, le=1)]


class ExpertComparison(Contract):
    model_iou: Share
    index_iou: Share


class SceneView(Contract):
    label: Text
    src: str = Field(pattern=r"^data:image/png;base64,")


class SatelliteScene(Contract):
    scene_id: CaseId
    status: Literal["RESEARCH_ONLY"]
    title: Text
    observed: Text
    latency_ms: int = Field(ge=0)
    model_source: Text
    model_water: Share
    index_water: Share
    agreement: Share
    evidence_sha256: Digest
    provenance: ImageSource
    source_notice: str
    reference: ExpertComparison
    images: list[SceneView] = Field(min_length=1)


class MessagePart(Contract):
    data: AgentTask
    mediaType: str | None = None
    filename: str | None = None
    metadata: dict[str, Any] | None = None


class AgentMessage(Contract):
    role: Literal["ROLE_USER"]
    parts: list[MessagePart] = Field(min_length=1, max_length=1)
    messageId: str = Field(min_length=1, max_length=128)
    contextId: str | None = Field(default=None, max_length=128)
    taskId: str | None = Field(default=None, max_length=128)
    referenceTaskIds: list[str] | None = None
    extensions: list[str] | None = None
    metadata: dict[str, Any] | None = None


class AgentRequest(Contract):
    """An A2A 1.0 request. Its optional standard fields are listed, accepted and not acted on."""

    message: AgentMessage
    configuration: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None


class ReadinessReport(External):
    service_status: Code
    blockers: list[Code]
    evidence_basis: Code | None = None


class PushedEvent(External):
    scope: Literal["repo.content"]


class PushedRepo(External):
    name: str
    type: Literal["model"]
    headSha: str = Field(pattern=r"^[0-9a-f]{40}$")


class ModelPush(External):
    event: PushedEvent
    repo: PushedRepo


REPLIES: dict[str, type[Contract]] = {
    "evidence": EvidenceHandoff, "satellite": EvidenceHandoff, "vision": VisionHandoff,
    "triage": TriageReply, "challenger": ChallengeReply, "review": ReviewResult,
}
# name: (model, sender, receiver, the rule that JSON Schema alone cannot show)
CONTRACTS: dict[str, tuple[type[BaseModel], str, str, str]] = {
    "agent-card": (AgentCard, "Every agent", "Any A2A client", "Streaming and push are always off."),
    "agent-request": (AgentRequest, "Any A2A client", "Every agent", "One message with one JSON part."),
    "review-request": (ReviewStart, "Person", "Review coordinator", ""),
    "evidence": (EvidenceHandoff, "Evidence or Satellite", "Triage", "A held case cannot offer the step for a qualified case. A satellite scene is always held."),
    "vision": (VisionHandoff, "Vision", "Triage", "Status and blockers are short codes, never free text."),
    "triage": (TriageHandoff, "Triage", "Challenger", "The step and facts must be permitted for this case."),
    "triage-reply": (TriageReply, "Triage", "Any A2A client", "The triage handoff plus AI usage."),
    "challenge": (ChallengeHandoff, "Challenger", "Review coordinator", "A concern can add a hold. It cannot remove one."),
    "challenge-reply": (ChallengeReply, "Challenger", "Any A2A client", "The challenge handoff plus AI usage."),
    "review": (ReviewResult, "Review coordinator", "Person and dashboard", "No step in the chain can clear a hold. The last step always hands to a person."),
    "decision-request": (DecisionRequest, "Person", "Review coordinator", ""),
    "receipt": (Receipt, "Review coordinator", "Receipt ledger and dashboard", "The hold is copied from the review. The hash must match. A rejected step has no handoff."),
    "satellite-scene": (SatelliteScene, "Satellite", "Person", "A live image must name its collection, image and pixel hash."),
    "alert-feed": (AlertFeed, "Alerts", "Person", "The totals must match the list."),
    "handoff": (HandoffRecord, "Review coordinator", "The named role, and the record log", "Only an approved step is handed on. It carries the hold with it."),
    "role-card": (RoleCard, "Every server", "Person", "No role can release a hold. Nobody can both acknowledge and approve."),
    "action-card": (ActionCard, "Alerts or Challenger", "Person", "A card about a held case always shows the hold."),
    "card-feed": (CardFeed, "Alerts or Challenger", "Notification bell", "The count must match the cards."),
    "card-seen": (CardAck, "Person", "Notification bell", "Seeing a card never changes the case or its hold."),
    "intake-step": (IntakeStep, "Intake page", "Alerts", "It can close a waiting alert. It cannot clear a hold."),
    "store-check": (StoreCheck, "Record log", "Person", "Broken means a row was changed, removed or reordered."),
    "hydro-question": (HydroQuestion, "Person", "Hydro", ""),
    "hydro-answer": (HydroAnswer, "Hydro", "Person", "No action or hold field, so Hydro cannot change a case."),
}


@lru_cache
def describe(name: str) -> dict:
    model, sender, receiver, rule = CONTRACTS[name]
    return {"name": name, "model": model.__name__, "sent_by": sender, "received_by": receiver, "rule": rule,
            "extra_fields": "forbidden", "schema": model.model_json_schema(by_alias=True)}
