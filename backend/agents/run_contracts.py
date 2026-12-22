"""Typed plan, memory, trace and label messages for one review run."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from hydroshield.roles import RoleId, TenantId

from .contracts import (
    CONTRACTS, Action, CaseId, CheckedConcern, Code, Concern, Contract, DataClass, Decision, Digest, Effort, FactId, Mode, NextMove,
    Reason, ReviewId, Scope, Text)

# Runs from before the agents had tools also used "scenarios" and "lookup".
Node = Literal["plan", "evidence", "satellite", "vision", "scenarios", "brief", "research", "triage", "lookup", "challenger", "citations",
               "guardrail", "review", "person"]
ToolName = Literal["get_case_facts", "search_scenarios", "get_satellite_result", "get_camera_status", "get_recall_memory",
                   "search_background", "propose_action", "raise_concern"]
FailureReason = Literal["WRONG_STEP", "WRONG_FACT", "BAD_CITATION", "INCOMPLETE", "HOLD_PROBLEM", "UNCLEAR", "OTHER"]
Time = Annotated[str, Field(pattern=r"^\d{4}-\d\d-\d\dT[\d:.]+\+00:00$")]


class PlannedBlock(Contract):
    block: Node
    why: Text


class CasePlan(Contract):
    """The coordinator's plan: which blocks run, why, and how much AI the case may use."""

    trace_id: ReviewId
    case_id: CaseId
    blocks: list[PlannedBlock] = Field(min_length=4)
    effort: Effort
    effort_reason: Text
    token_cap: int = Field(gt=0)

    @model_validator(mode="after")
    def limits(self):
        names = [item.block for item in self.blocks]
        if names[-1] != "person" or len(set(names)) != len(names):
            raise ValueError("Each block runs once, and a person comes last.")
        if ("triage" in names) != (self.effort != "RULES") or ("challenger" in names) != (self.effort == "FULL"):
            raise ValueError("The blocks must match the effort level.")
        return self


class Passage(Contract):
    source: Text
    heading: Text
    text: str = Field(min_length=1, max_length=4000)


class ResearchHandoff(Contract):
    """What the research team hands to triage. It has no field for a step, a hold or an answer."""

    passages: dict[FactId, Passage]
    background: list[Passage]


class ToolArgs(BaseModel):
    """What an agent may send to a tool. An unknown field is an error."""

    model_config = ConfigDict(extra="forbid")


class NoArgs(ToolArgs):
    """For the read tools. The run fixes the case, the tenant and the role, so an agent cannot name another one."""


class SearchArgs(ToolArgs):
    query: str = Field(min_length=1, max_length=200, description="A short search, such as: stale sensor rule")


class ProposeArgs(ToolArgs):
    """Triage's final tool. Each case narrows `action` to its permitted steps. There is no approve, reject or hold field."""

    action: Action
    cited_fact_ids: list[FactId] = Field(min_length=1, max_length=8, description="IDs of facts that a tool returned, such as C1")
    question_scope: Scope
    reasons: list[Reason] = Field(default_factory=list, max_length=6)
    next: NextMove = "FINISH"


class ConcernArgs(ToolArgs):
    """The challenger's final tool. NONE adds nothing. Any other value adds a hold."""

    concern: Concern
    cited_fact_ids: list[FactId] = Field(min_length=1, max_length=8, description="IDs of facts that a tool returned, such as C1")


class RunSettings(Contract):
    """The LangGraph config of one run. It never holds a key or a question."""

    thread_id: ReviewId
    trace_id: ReviewId
    tenant: TenantId
    role: RoleId
    provider: Literal["OpenRouter", "Gemini", "Groq", "Own server"] | None
    token_cap: int = Field(gt=0)


class RecallQuery(Contract):
    case_id: CaseId
    limit: int = Field(default=3, ge=1, le=5)


class ArchiveQuery(Contract):
    text: str = Field(min_length=1, max_length=300)
    limit: int = Field(default=2, ge=1, le=3)


class AgentNote(Contract):
    """The only thing an agent may add to memory. It has no hold, action or decision field."""

    agent: Literal["challenger", "citations"]
    case_id: CaseId
    trace_id: ReviewId
    text: str = Field(min_length=1, max_length=200)


class TierUse(Contract):
    tier: Literal["core", "recall", "archival"]
    chars: int = Field(ge=0)
    budget: int = Field(gt=0)
    items: int = Field(ge=0)
    left_out: int = Field(ge=0)

    @model_validator(mode="after")
    def limits(self):
        if self.chars > self.budget:
            raise ValueError("A memory tier is over its budget.")
        return self


class StepFailure(Contract):
    """Why an AI call failed: a fixed category and the provider's status number. Never its text, the key or the prompt."""

    category: Literal["QUOTA", "RATE_LIMIT", "OVERLOADED", "INVALID_KEY", "TIMEOUT", "CONNECTION", "BAD_ANSWER", "TOKEN_LIMIT", "OTHER"]
    provider_status: int | None = Field(default=None, ge=100, le=599)


class ModelCall(Contract):
    """One AI call. Never its text."""

    provider: str | None
    model: str | None
    latency_ms: int = Field(ge=0)
    tokens: int | None
    cached: bool = False
    error_category: str | None = Field(default=None, pattern=r"^[A-Z_]{3,20}$")
    provider_status: int | None = Field(default=None, ge=100, le=599)


class RunStep(Contract):
    """One step of a run. Field names only: prompts, questions and keys are never recorded."""

    block: Node
    outcome: Literal["DONE", "FAILED", "TIMED_OUT"]
    latency_ms: int = Field(ge=0)
    received: list[Code]
    hands_to: list[Node]
    tools: list[ToolName] = Field(default_factory=list, max_length=40)  # What an agent called, in order.
    tool: Literal["SEARCH_SCENARIOS", "READ_HISTORY"] | None = None  # Only in runs from before the agents had tools.
    model: str | None = None
    provider: str | None = None
    tokens: int | None = None
    cached: bool = False
    failure: StepFailure | None = None
    calls: list[ModelCall] = Field(default_factory=list, max_length=8)
    payload_sha256: Digest | None = None  # What the step handed on, as a fingerprint.
    hold: bool | None = None  # Only when the step set it.


class CitedSource(Contract):
    id: FactId
    kind: Literal["fact", "scenario", "background"]  # Background was read for context. It supports no claim and no step.
    source: Text


class RunRecord(Contract):
    """The trace of one run, written when the case reaches a person."""

    trace_id: ReviewId
    case_id: CaseId
    data_class: DataClass
    started_at: Time
    finished_at: Time
    plan: CasePlan
    steps: list[RunStep] = Field(min_length=4)
    mode: Mode
    effort: Effort
    action: Action
    concern: CheckedConcern | None
    hold: bool
    question_asked: bool
    sources: list[CitedSource]
    claims_kept: int = Field(ge=0)
    claims_dropped: int = Field(ge=0)
    tokens: int = Field(ge=0)
    token_cap: int = Field(gt=0)
    memory: list[TierUse]
    evidence_sha256: Digest
    result_sha256: Digest
    tenant: TenantId | None = None
    role: RoleId | None = None  # Who started the run. Older runs have none.
    engine: Literal["langgraph", "adk"] | None = None  # Which framework started the steps. Older runs have none, and used LangGraph.


class HumanChoice(Contract):
    """What a person sends to a waiting run. There is no hold field, so it cannot clear one."""

    decision: Decision
    role: RoleId
    reviewer: str = Field(min_length=1, max_length=40)
    at: Time


class LabelRequest(Contract):
    label: Literal["GOOD", "BAD"]
    reason: FailureReason | None = None
    note: str = Field(default="", max_length=300)

    @model_validator(mode="after")
    def limits(self):
        if (self.label == "BAD") != (self.reason is not None):
            raise ValueError("A bad run needs a reason, and a good run has none.")
        return self


class RunLabel(LabelRequest):
    """A person's verdict on one run. The latest label for a run counts."""

    trace_id: ReviewId
    case_id: CaseId


class RunSummary(Contract):
    trace_id: ReviewId
    case_id: CaseId
    finished_at: Time
    mode: Mode
    effort: Effort
    action: Action
    hold: bool
    tokens: int
    decision: Decision | None
    label: Literal["GOOD", "BAD"] | None
    reason: FailureReason | None


class FailureGroup(Contract):
    reason: FailureReason
    runs: int = Field(gt=0)
    cases: list[CaseId]


class RunFeed(Contract):
    runs: list[RunSummary]
    labelled: int = Field(ge=0)
    failures: list[FailureGroup]


class RunDetail(Contract):
    run: RunRecord
    decision: Decision | None
    label: RunLabel | None


# Published with the other message types at /api/contracts.
CONTRACTS.update({
    "case-plan": (CasePlan, "Review coordinator", "Every agent and the record log", "The blocks match the effort level. A person always comes last."),
    "run-trace": (RunRecord, "Review coordinator", "The record log and dashboard", "Field names, models and tokens. Never a prompt, question or key."),
    "research-handoff": (ResearchHandoff, "Research team", "Triage", "Sections from the search index, word for word. No step, hold or answer."),
    "run-settings": (RunSettings, "Review coordinator", "LangGraph config", "No key and no question."),
    "tool-read": (NoArgs, "Triage or Challenger", "Read tools", "No fields: the run fixes the case, tenant and role."),
    "tool-search-scenarios": (SearchArgs, "Triage or Challenger", "Scenario library", "Read only. A satellite scene never gets this tool."),
    "tool-search-background": (SearchArgs, "Triage or Challenger", "UN background pages", "Context only. It can't support a claim, a step or a hold."),
    "tool-propose-action": (ProposeArgs, "Triage", "Review coordinator", "Permitted steps only. It cannot approve, reject or change a hold."),
    "tool-raise-concern": (ConcernArgs, "Challenger", "Review coordinator", "It can add a hold. It cannot remove one."),
    "agent-note": (AgentNote, "Challenger", "Memory of this case", "No hold, action or decision field, so a note cannot change a case."),
    "human-choice": (HumanChoice, "Person", "The waiting run", "No hold field, so a decision cannot clear one."),
    "run-label": (RunLabel, "Person", "The record log and evals", "A bad run needs a reason. A label never changes the case."),
})
