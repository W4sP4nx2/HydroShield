"""The review as a LangGraph graph: plan, read in parallel, research, choose, challenge, check citations and limits, then wait for a person.

The path depends on the case. The coordinator picks the reads and the effort. The research team finds the scenario sections
(research.py), so triage only reasons over them. Triage and challenger are LangGraph agents that call typed tools (tool_agents.py). Triage may finish or ask for a second check. Code sets the least that must run.

Each node receives only the fields in its own input model, and may write only the fields in WRITES.
The hold moves one way: its reducer keeps it once any step sets it. The person step records a decision and
has no way to clear it either. The API key and the question travel in the run context, which is never saved.
The LangGraph config carries the plain settings of a run: tenant, role, provider, token cap and trace ID.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as StepTimeout
from dataclasses import dataclass, field
from datetime import datetime, timezone
from operator import add
from time import monotonic, perf_counter
from typing import Annotated, Any
from uuid import uuid4

from langgraph.config import get_config
from langgraph.errors import GraphInterrupt
from langgraph.graph import START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt
from langsmith import tracing_context
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, TypeAdapter

from hydroshield.events import EventLog
from hydroshield.roles import Permission, RoleId, need

from . import citations, guardrail, team
from .cache import ToolCache
from .checkpoints import CheckpointStore
from .contracts import (
    ACTIONS, CONCERNS, SCOPES, AgentUsage, ConcernNote, EvidenceHandoff, Reason, Receipt, ReviewResult, TriageHandoff,
    VisionHandoff, checked, receipt_for)
from .crew import AgentInputError, Crew
from .guardrail import GuardrailCheck
from .knowledge import Knowledge, KnowledgeUnavailable
from .memory import CaseMemory
from .openrouter import ProviderError
from .research import FILES, SPECIALISTS
from .run_contracts import CasePlan, HumanChoice, Passage, RunRecord, RunSettings, RunStep, TierUse
from .store import Item, RecordLog, tenant_of
from .tool_agents import Budget, Desk

TOKEN_CAP = 12000  # For one run, over every AI call of both agents.
AI_SECONDS = 30  # No new AI call starts after this. The hosted function stops at 60 seconds.
RESEARCH_TOKENS, RESEARCH_SECONDS, RESEARCH_TASKS = 5000, 12, 2  # The rest of the run is kept for triage and the challenger.
TIMEOUTS = {"evidence": 5, "satellite": 30, "vision": 6}
LEVELS = ("RULES", "TRIAGE", "FULL")
_READERS = ThreadPoolExecutor(max_workers=8, thread_name_prefix="read")


class RunStopped(RuntimeError):
    """A step failed. The finished steps are saved, so the run can continue."""

    def __init__(self, trace_id: str) -> None:
        super().__init__("A step did not finish. The finished steps are saved. Continue the run to retry the rest.")
        self.trace_id = trace_id


class RunNotFound(RuntimeError):
    """No run with this ID for this visitor."""


class AlreadyDecided(RuntimeError):
    """A run takes one decision."""


def _digest(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is(model: type[BaseModel]) -> AfterValidator:
    """Keep the JSON form in the state, checked against its contract each time a step reads it."""
    return AfterValidator(lambda value: checked(model, value))


def keep_hold(before: bool, after: bool) -> bool:
    return before or after


def keep_highest(before: str, after: str) -> str:
    return max(before or LEVELS[0], after, key=LEVELS.index)  # LangGraph starts a text field as "".


def write_once(before: Any, after: Any) -> Any:
    if before:
        raise AlreadyDecided
    return after


Hold = Annotated[bool, keep_hold]
Evidence = Annotated[dict, _is(EvidenceHandoff)]
Choice = Annotated[dict, _is(TriageHandoff)]
Concern = Annotated[dict, _is(ConcernNote)]
Passages = dict[str, Annotated[dict, _is(Passage)]]


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class RunState(Fields):
    trace_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    scope: str
    case_id: str
    asked: bool = False  # Whether there was a question. Its text is not saved.
    started_at: str = ""
    case_plan: Annotated[dict, _is(CasePlan)] | None = None
    packet: Evidence | None = None
    camera: Annotated[dict, _is(VisionHandoff)] | None = None
    passages: Passages = {}
    background: Annotated[list[Annotated[dict, _is(Passage)]], add] = []  # Read for context. Never a source for a claim.
    core: dict[str, bool | int | str] = {}  # Core memory beside the facts: hold, effort, open concerns.
    memory_use: Annotated[list[Annotated[dict, _is(TierUse)]], add] = []
    held: Hold = False
    effort: Annotated[str, keep_highest] = "RULES"
    choice: Choice | None = None
    concern: Concern | None = None
    mode: str = "RULES_ONLY"
    notice: str = "No API key. The fixed rules chose this step."
    usage: Annotated[list[Annotated[dict, _is(AgentUsage)]], add] = []
    reasons: list[Annotated[dict, _is(Reason)]] = []
    dropped: int = 0
    guard: Annotated[dict, _is(GuardrailCheck)] | None = None
    steps: Annotated[list[Annotated[dict, _is(RunStep)]], add] = []
    result: Annotated[dict, _is(ReviewResult)] | None = None
    receipt: Annotated[Annotated[dict, _is(Receipt)] | None, write_once] = None


# The input filter for each handoff: a step never sees the rest of the state.
class PlanInput(Fields):
    trace_id: str
    case_id: str
    asked: bool


class ReadInput(Fields):
    case_id: str


class BriefInput(Fields):
    case_id: str
    case_plan: dict
    packet: Evidence
    camera: dict | None
    held: bool


class ResearchInput(Fields):
    packet: Evidence


class TriageInput(Fields):
    trace_id: str
    packet: Evidence
    core: dict
    passages: Passages
    background: list[dict]
    usage: list[dict]


class ChallengerInput(Fields):
    trace_id: str
    packet: Evidence
    choice: Choice
    usage: list[dict]


class CitationsInput(Fields):
    trace_id: str
    packet: Evidence
    passages: Passages
    choice: Choice


class GuardInput(Fields):
    case_id: str
    packet: Evidence
    passages: Passages
    choice: Choice | None
    concern: Concern | None
    held: bool
    usage: list[dict]
    reasons: list[dict]


class ReviewInput(Fields):
    trace_id: str
    case_id: str
    asked: bool
    started_at: str
    case_plan: dict
    packet: Evidence
    camera: dict | None
    passages: Passages
    background: list[dict]
    memory_use: list[dict]
    held: bool
    effort: str
    choice: Choice | None
    concern: Concern | None
    mode: str
    notice: str
    usage: list[dict]
    reasons: list[dict]
    dropped: int
    steps: list[dict]


class PersonInput(Fields):
    trace_id: str
    result: Annotated[dict, _is(ReviewResult)]


WRITES = {
    "plan": {"case_plan", "effort"}, "evidence": {"packet", "held"}, "satellite": {"packet", "camera", "held"},
    "vision": {"camera"}, "brief": {"packet", "core", "memory_use", "mode", "notice"},
    "research": {"passages", "background", "memory_use", "usage"},
    "triage": {"choice", "passages", "background", "memory_use", "mode", "notice", "usage", "effort"},
    "challenger": {"concern", "background", "held", "memory_use", "usage"},
    "citations": {"reasons", "dropped"}, "guardrail": {"guard", "held"}, "review": {"result"}, "person": {"receipt"},
}
READS: dict[str, type[Fields]] = {
    "plan": PlanInput, "evidence": ReadInput, "satellite": ReadInput, "vision": ReadInput, "brief": BriefInput, "research": ResearchInput, "triage": TriageInput,
    "challenger": ChallengerInput, "citations": CitationsInput, "guardrail": GuardInput, "review": ReviewInput,
    "person": PersonInput}
_FIELDS = {name: TypeAdapter(Annotated[field.annotation, *field.metadata] if field.metadata else field.annotation)
           for name, field in RunState.model_fields.items()}


@dataclass(frozen=True)
class RunContext:
    """Lives for one call. LangGraph does not save it."""

    scope: str
    key: SecretStr | None = field(default=None, repr=False)
    question: str = field(default="", repr=False)
    role: RoleId = RoleId.EVERYONE
    deadline: float = field(default_factory=lambda: monotonic() + AI_SECONDS)
    engine: str = "langgraph"  # Which framework starts the steps. The steps are the same.
    request_id: str | None = None


class Flow:
    def __init__(self, crew: Crew, store: RecordLog, knowledge: Knowledge, *, token_cap: int = TOKEN_CAP,
                 log: EventLog | None = None) -> None:
        self.log = log or EventLog("agents", "demo")
        self.crew, self.store, self.knowledge, self.token_cap = crew, store, knowledge, token_cap
        self._saver = CheckpointStore(store)
        graph = StateGraph(RunState, context_schema=RunContext)
        for name, reads in READS.items():
            graph.add_node(name, self._node(name), input_schema=reads,
                           destinations=tuple(WRITES))
        # One way in: a run that another engine finished goes straight to the person, and no step runs again.
        graph.add_conditional_edges(START, lambda state: "person" if state.result else "plan", ["plan", "person"])
        self.cache = ToolCache()
        self._graph = graph.compile(checkpointer=self._saver)

    # ---- running ----------------------------------------------------------------------------------------------

    def start(self, case_id: str, context: RunContext) -> dict:
        self.crew.check_case(case_id)
        self._saver.prune()
        trace_id = context.request_id or uuid4().hex
        state = RunState(trace_id=trace_id, scope=context.scope, case_id=case_id, asked=bool(context.question), started_at=_now())
        return self._invoke(state.model_dump(), trace_id, context)  # Every field is sent, so its starting value is known.

    def park(self, state: dict, context: RunContext) -> None:
        """Keep a run that another engine finished, so that it waits for a person like any other run."""
        self._run(state, state["trace_id"], context)

    def resume(self, trace_id: str, context: RunContext) -> dict:
        """Continue after the last finished step. A run that already waits for a person is returned as it is."""
        saved = self._saved(trace_id, context.scope)
        if saved.values.get("result"):
            return saved.values["result"]
        if saved.values["asked"] and not context.question:
            raise AgentInputError("Send your question again to continue. Questions are not saved.")
        return self._invoke(None, trace_id, context)

    def saved_result(self, trace_id: str, scope: str) -> dict:
        """Return the finished result of a run, while its checkpoint is kept."""
        if not (result := self._saved(trace_id, scope).values.get("result")):
            raise RunNotFound
        return result

    def decide(self, trace_id: str, choice: dict, scope: str) -> dict:
        from hydroshield import cluster
        if cluster.enabled():
            from backend.cluster.db import transaction
            with transaction() as db:
                db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (trace_id,))
                row = db.execute("""SELECT body FROM agent_records WHERE kind='receipt'
                                    AND item_key=%s AND scope=%s""", (trace_id, scope)).fetchone()
                if row:
                    receipt = Receipt.model_validate_json(row["body"]).model_dump(mode="json")
                    if (receipt["decision"], receipt["reviewer"], receipt["reviewer_role"]) == (
                            choice["decision"], choice["reviewer"], choice["role"]):
                        return receipt
                    raise AlreadyDecided
                return self._decide(trace_id, choice, scope)
        return self._decide(trace_id, choice, scope)

    def _decide(self, trace_id: str, choice: dict, scope: str) -> dict:
        saved = self._saved(trace_id, scope)
        if saved.next != ("person",):
            raise AlreadyDecided
        choice = checked(HumanChoice, choice)
        need(choice["role"], Permission(choice["decision"].lower()))  # LangGraph keeps a sent answer, so refuse it before sending.
        self._run(Command(resume=choice), trace_id, RunContext(scope, role=RoleId(choice["role"])))
        return self._saved(trace_id, scope).values["receipt"]

    def _saved(self, trace_id: str, scope: str) -> Any:
        saved = self._graph.get_state(self._config(trace_id))
        if not saved.values or saved.values["scope"] != scope:
            raise RunNotFound
        return saved

    @staticmethod
    def _config(trace_id: str) -> dict:
        return {"configurable": {"thread_id": trace_id}}

    def settings(self, trace_id: str, context: RunContext) -> dict:
        """The config of one run, without the key."""
        provider = self.crew.router.find(context.key) if context.key else None
        return {"configurable": checked(RunSettings, {
            "thread_id": trace_id, "trace_id": trace_id, "tenant": tenant_of(context.scope), "role": context.role,
            "provider": provider.name if provider else None, "token_cap": self.token_cap})}

    def _run(self, value: Any, trace_id: str, context: RunContext) -> dict:
        config = self.settings(trace_id, context)
        with tracing_context(enabled=False):  # Case data never goes to a tracing company, whatever the environment says.
            return self._graph.invoke(value, config, context=context, durability="sync")

    def _invoke(self, value: Any, trace_id: str, context: RunContext) -> dict:
        try:
            return self._run(value, trace_id, context)["result"]
        except StepTimeout:
            raise RunStopped(trace_id) from None

    def _node(self, name: str) -> Callable:
        def run(state: BaseModel, runtime: Runtime[RunContext]) -> Command:
            update, goto = self.step(name, state, runtime.context)
            return Command(update=update, goto=goto)
        return run

    def step(self, name: str, state: BaseModel, context: RunContext, work: Callable | None = None) -> tuple[dict, list[str]]:
        """Run one step: time it, check what it writes, add it to the trace, and say which steps follow."""
        started = perf_counter()
        try:
            update, goto, *more = (work or getattr(self, f"_{name}"))(state, context)
        except GraphInterrupt:
            self._record(name, "WAITING", started, context)
            raise
        except Exception as error:
            self._record(name, "TIMED_OUT" if isinstance(error, StepTimeout) else "FAILED", started, context, level="ERROR")
            raise
        failure = more[0].get("failure") if more else None
        outcome = more[0].get("outcome", "DONE") if more else "DONE"
        self._record(name, outcome, started, context, level="INFO" if outcome == "DONE" else "WARNING",
                     reason=failure and failure["category"], status=failure and failure["provider_status"])
        if not update.keys() <= WRITES[name]:
            raise PermissionError(f"The {name} step may not write that field.")
        update = {field: _FIELDS[field].validate_python(value) for field, value in update.items()}
        extra = dict(more[0]) if more else {}
        shown = {"done": extra.pop("done", []), "found": extra.pop("found", None)}  # What the step did and read, for the conversation.
        self.store.append(context.scope, *team.after(name, state.model_dump(), update, goto, {**extra, **shown}, context.scope,
                                                     get_config()["configurable"]["trace_id"]))
        if name in ("review", "person"):  # The trace is written by the review step, so it lists the steps before it.
            return update, goto
        step = {"block": name, "outcome": "DONE", "latency_ms": round((perf_counter() - started) * 1000),
                "received": list(type(state).model_fields), "hands_to": goto, "hold": update.get("held"),
                "payload_sha256": _digest(update), **extra}
        return {**update, "steps": [checked(RunStep, step)]}, goto

    def _record(self, name: str, outcome: str, started: float, context: RunContext, **fields: Any) -> None:
        self.log.add(name, outcome, latency_ms=round((perf_counter() - started) * 1000), role=context.role, scope=context.scope,
                     trace_id=get_config()["configurable"]["trace_id"], **fields)

    # ---- steps ------------------------------------------------------------------------------------------------

    def _plan(self, state: PlanInput, context: RunContext) -> tuple:
        """The coordinator decides which blocks run, and how much AI the case needs."""
        effort, reason = self._effort(state.case_id, bool(context.key))
        satellite = state.case_id.startswith("SAT-")
        why = {"satellite": "Compares the trained model with a water index on this scene.",
               "evidence": "Applies the fixed rule to the readings.",
               "vision": "Checks whether the camera model may be used."}
        blocks = [*(["satellite"] if satellite else ["evidence", "vision"])]
        lines = [(name, why[name]) for name in blocks]
        reads = [name for name, _ in lines]
        lines.append(("brief", "Joins the results into one set of checked facts."))
        if effort != "RULES":
            if not satellite:
                lines.append(("research", "Sends specialists to search the rules, the cases and the background."))
            lines.append(("triage", "Weighs the facts and the sections found, then proposes one of the permitted steps."))
        if effort == "FULL":
            lines.append(("challenger", "Calls its read tools, then looks for a reason to hold the proposed step."))
        if effort != "RULES":
            lines.append(("citations", "Drops any claim its sources do not support."))
        lines.append(("guardrail", "Repeats the limits before a person sees the case."))
        lines += [("review", "Assembles the result and saves the trace."), ("person", "Acknowledges, forwards or flags a gap. No agent can.")]
        plan = checked(CasePlan, {
            "trace_id": state.trace_id, "case_id": state.case_id, "effort": effort, "effort_reason": reason,
            "token_cap": get_config()["configurable"]["token_cap"], "blocks": [{"block": name, "why": text} for name, text in lines]})
        self.store.append(context.scope, Item("plan", state.trace_id, plan))
        return {"case_plan": plan, "effort": effort}, reads

    def _effort(self, case_id: str, has_key: bool) -> tuple[str, str]:
        if not has_key:
            return "RULES", "There is no AI key, so the fixed rules choose."
        if case_id.startswith("SAT-"):
            return "FULL", "A satellite scene is always on hold, so a second check runs."
        packet, disagree = self.crew.preview(case_id)
        if len(packet["allowed_actions"]) == 1:
            return "RULES", "The rules permit only one step, so an AI has nothing to choose."
        if packet["state"] == "HELD":
            return "FULL", "The case is on hold, so a second check runs."
        if disagree:
            return "FULL", "The sensor and the laboratory disagree, so a second check runs."
        return "TRIAGE", "The rule is met and the sources agree, so one AI agent is enough."

    @staticmethod
    def _timed(name: str, work: Callable, *values: Any) -> Any:
        return _READERS.submit(work, *values).result(timeout=TIMEOUTS[name])

    def _evidence(self, state: ReadInput, context: RunContext) -> tuple:
        packet = self._timed("evidence", self.crew.evidence_agent, state.case_id)
        return {"packet": packet, "held": packet["state"] == "HELD"}, ["brief"], self._checked(state.case_id, packet)

    def _checked(self, case_id: str, packet: dict) -> dict:
        return {"done": self.crew.rule_checks(case_id, packet), "found": self.crew.findings(case_id, packet)}

    def _satellite(self, state: ReadInput, context: RunContext) -> tuple:
        packet = self._timed("satellite", self.crew.satellite_agent, state.case_id)
        camera = {"status": "RESEARCH_ONLY", "blockers": ["MODEL_FAILED_PROMOTION"], "evidence_basis": "none",
                  "fact": "The satellite flood model is RESEARCH_ONLY. It cannot release this hold."}
        return {"packet": packet, "camera": camera, "held": True}, ["brief"], self._checked(state.case_id, packet)

    def _vision(self, state: ReadInput, context: RunContext) -> tuple:
        try:
            return {"camera": self._timed("vision", self.crew.vision_agent)}, ["brief"]
        except StepTimeout:
            return {"camera": self.crew.vision_unreachable()}, ["brief"], {"outcome": "TIMED_OUT"}

    def _brief(self, state: BriefInput, context: RunContext) -> tuple:
        packet = {**state.packet, "facts": {**state.packet["facts"], "V1": state.camera["fact"]}}
        update: dict = {"packet": checked(EvidenceHandoff, packet)}
        if state.case_plan["effort"] == "RULES":
            if context.key:
                update["notice"] = state.case_plan["effort_reason"]
            return update, ["guardrail"]
        core = self._memory(context).core(state.case_id, packet["facts"], state.case_plan, state.held)
        if core is None:
            return {**update, "mode": "RULES_FALLBACK", "notice": "The case is too large for the AI. The fixed rules chose this step."}, ["guardrail"]
        return {**update, "core": core[0], "memory_use": [core[1]]}, [
            # The scenarios say how the model scored on a scene, which is the answer. So a scene gets no research.
            "triage" if state.case_id.startswith("SAT-") else "research"]

    def _memory(self, context: RunContext) -> CaseMemory:
        return CaseMemory(self.store, self.knowledge, context.scope, self.cache)

    def _desk(self, packet: dict, context: RunContext, spent: int, effort: str) -> Desk:
        """What the tools may see: this case, and the tenant and role of the person who started the run."""
        settings = {name: value for name, value in get_config()["configurable"].items() if name in RunSettings.model_fields and name != "thread_id"}
        return Desk(packet=packet, tenant=settings["tenant"], role=RoleId(settings["role"]), memory=self._memory(context),
                    settings={**settings, "effort": effort}, budget=Budget(spent, settings["token_cap"], context.deadline))

    def _research(self, state: ResearchInput, context: RunContext) -> tuple:
        """Find the sections this case needs. Triage goes on without them when the search fails."""
        if context.key is None:
            return {}, ["triage"]
        try:
            found, ledger = self.crew.ai.research(
                context.key, self.knowledge, context.question or "Which rules and scenario sections decide the next step for this case?",
                {name: text for name, text in state.packet["facts"].items() if name != "V1"}, FILES, cap=RESEARCH_TOKENS,
                deadline=min(context.deadline, monotonic() + RESEARCH_SECONDS * self.crew.router.seconds(context.key) / AI_SECONDS), tasks=RESEARCH_TASKS)
        except KnowledgeUnavailable:
            return {}, ["triage"], {"done": ["The search is not available."]}
        passages, use = self._memory(context).keep(found.passages)
        spent = ledger.usage()
        done = [f"{SPECIALISTS[line['specialist']].title}: searches {line['searches']}, sections kept {line['kept']}" for line in found.lines]
        extra = {"done": done, "calls": ledger.calls, **{name: spent[name] for name in ("model", "provider", "tokens", "cached") if name in spent}}
        if found.failure:
            extra |= {"outcome": "FAILED", "failure": found.failure.failure()}
        return {"passages": passages, "background": found.background, "memory_use": [use],
                "usage": [{"agent": "research", **spent}] if spent else []}, ["triage"], extra

    def _triage(self, state: TriageInput, context: RunContext) -> tuple:
        """Propose a step, then hand over to the challenger or straight to the citation check."""
        if context.key is None:
            return {"mode": "RULES_FALLBACK", "notice": "The AI key is gone. The fixed rules chose this step."}, ["guardrail"]
        desk = self._desk(state.packet, context, sum(item["tokens"] or 0 for item in state.usage), state.core["effort"])
        desk.passages, desk.studied = dict(state.passages), state.background
        try:
            choice = self.crew.ai.triage(context.key, desk, context.question, state.core).model_dump(mode="json")
        except ProviderError as error:
            self.crew.router.forget(context.key)  # A refused answer must not be reused.
            return ({**self._used("triage", desk), "mode": "RULES_FALLBACK", "notice": f"{error} The fixed rules chose this step."},
                    ["guardrail"], {**self._call(desk), "outcome": "FAILED", "failure": error.failure()})
        agrees = choice["action"] == state.packet["default_action"] and choice["question_scope"] != "SAFETY_OR_CONTROL"
        # The agent can always ask for the second check. It cannot skip one that the rules require.
        simple = choice["next"] == "FINISH" and state.packet["state"] == "QUALIFIED" and agrees and not self.crew.sources_disagree(state.packet["case_id"])
        update = {**self._used("triage", desk), "choice": choice, "passages": desk.passages, "mode": "AI_ASSISTED",
                  "notice": "The AI chose from the steps the rules permit."}
        if not simple:
            update["effort"] = "FULL"  # Effort can rise during a run. It never drops.
        return update, ["citations" if simple else "challenger"], self._call(desk)

    def _challenger(self, state: ChallengerInput, context: RunContext) -> tuple:
        desk = self._desk(state.packet, context, sum(item["tokens"] or 0 for item in state.usage), "FULL")
        try:
            if context.key is None:
                raise ProviderError("The AI key is gone.", "KEY_GONE")
            answer = self.crew.ai.challenge(context.key, desk, state.choice["action"])
        except ProviderError as error:
            if context.key:
                self.crew.router.forget(context.key)
            note = {"code": "NOT_CHECKED", "text": f"Second check did not run. {error}", "cited": []}
            return ({**self._used("challenger", desk), "concern": note, "held": True}, ["citations"],
                    {**self._call(desk), "outcome": "FAILED", "failure": error.failure()})
        note = {"code": answer.concern.value, "text": CONCERNS[answer.concern], "cited": list(dict.fromkeys(answer.cited_fact_ids))}
        update = {**self._used("challenger", desk), "concern": note}
        if note["code"] != "NONE":  # The challenger can add a hold. It can never remove one.
            update["held"] = True
            self._memory(context).note({
                "agent": "challenger", "case_id": state.packet["case_id"], "trace_id": state.trace_id, "text": note["text"]})
        return update, ["citations"], self._call(desk)

    @staticmethod
    def _used(agent: str, desk: Desk) -> dict:
        """The AI calls and memory that an agent used, whether or not it finished."""
        return {"usage": [{"agent": agent, **desk.usage()}] if desk.replies else [], "memory_use": desk.memory_use, "background": desk.background}

    @staticmethod
    def _call(desk: Desk) -> dict:
        usage = desk.usage()
        return {"done": desk.results, "tools": desk.called, "calls": desk.calls, **{name: usage[name] for name in ("model", "provider", "tokens", "cached") if name in usage}}

    def _citations(self, state: CitationsInput, context: RunContext) -> tuple:
        kept, dropped = citations.check(state.choice["reasons"], state.packet["facts"], state.passages)
        return {"reasons": kept, "dropped": dropped}, ["guardrail"]

    def _guardrail(self, state: GuardInput, context: RunContext) -> tuple:
        """Repeat the limits in plain code. A blocked limit adds a hold. Nothing here can clear one."""
        found = guardrail.check(state.packet, state.choice, state.concern, state.held, state.reasons, state.passages,
                                sum(item["tokens"] or 0 for item in state.usage), self.token_cap)
        return {"guard": found, **({"held": True} if found["adds_hold"] else {})}, ["review"]

    def _review(self, state: ReviewInput, context: RunContext) -> tuple:
        """Assemble the typed result and write the trace. No AI runs here."""
        packet, choice = state.packet, state.choice
        action = choice["action"] if choice else packet["default_action"]
        result = {
            "review_id": state.trace_id, "case_id": state.case_id, "case_state": packet["state"],
            "evidence_sha256": packet["evidence_sha256"], "data_class": packet["data_class"],
            "mode": state.mode, "notice": state.notice, "action": action, "action_text": ACTIONS[action],
            "answer": SCOPES[choice["question_scope"]] if choice else (
                "Add an OpenRouter, Gemini or Groq key to have your question checked against the evidence."
                if state.asked and not context.key else ""),
            "cited": list(dict.fromkeys(choice["cited_fact_ids"])) if choice else ["C1"],
            "concern": state.concern, "hold": state.held, "effort": state.effort,
            "reasons": state.reasons, "claims_dropped": state.dropped,
            "vision": {"status": state.camera["status"], "blockers": state.camera["blockers"]},
            "usage": state.usage, "human_decision": "AWAITING", "facts": packet["facts"],
        }
        result["trace"] = chain(result)
        result = checked(ReviewResult, result)
        cited = dict.fromkeys([*result["cited"], *(name for reason in state.reasons for name in reason["cites"])])
        last = {"block": "review", "outcome": "DONE", "latency_ms": 0, "received": list(ReviewInput.model_fields), "hands_to": ["person"],
                "hold": state.held, "payload_sha256": _digest(result)}
        record = {
            "trace_id": state.trace_id, "case_id": state.case_id, "data_class": packet["data_class"],
            "started_at": state.started_at, "finished_at": _now(), "plan": state.case_plan,
            "steps": [*state.steps, last], "mode": state.mode, "effort": state.effort, "action": action,
            "concern": state.concern["code"] if state.concern else None, "hold": state.held,
            "question_asked": state.asked,
            "sources": [{"id": name, "kind": "scenario", "source": state.passages[name]["heading"]} if name in state.passages
                        else {"id": name, "kind": "fact", "source": packet["facts"][name]} for name in cited] + [
                        {"id": f"G{number}", "kind": "background", "source": heading} for number, heading in enumerate(
                            dict.fromkeys(item["heading"] for item in state.background), 1)],
            "claims_kept": len(state.reasons), "claims_dropped": state.dropped,
            "tokens": sum(item["tokens"] or 0 for item in state.usage), "token_cap": self.token_cap,
            "memory": state.memory_use, "evidence_sha256": packet["evidence_sha256"],
            "result_sha256": _digest(result), "tenant": tenant_of(context.scope), "role": context.role, "engine": context.engine,
        }
        self.store.append(context.scope, Item("run", state.trace_id, checked(RunRecord, record)))
        return {"result": result}, ["person"]

    def _person(self, state: PersonInput, context: RunContext) -> tuple:
        """Stop here until a person approves or rejects. The hold is copied into the receipt, never chosen."""
        return self.settle(state, context, interrupt({
            "review_id": state.trace_id, "action": state.result["action"], "hold": state.result["hold"]}))

    def settle(self, state: PersonInput, context: RunContext, choice: dict) -> tuple:
        """Record what the person chose."""
        choice = checked(HumanChoice, choice)
        need(choice["role"], Permission(choice["decision"].lower()))  # Checked here too, so no other caller can skip it.
        tenant = tenant_of(context.scope)
        record = receipt_for(state.result, choice["decision"], choice["reviewer"], choice["at"], choice["role"], tenant)
        items = [Item("receipt", state.trace_id, record, record["recorded_at_utc"])]
        if record["handoff_to"]:
            items.append(Item("handoff", state.trace_id, {
                **{name: record[name] for name in ("review_id", "case_id", "action", "handoff_to", "hold", "execution_mode")},
                "approved_by": record["reviewer"], "approver_role": choice["role"], "tenant": tenant,
                "receipt_sha256": record["record_sha256"]}, record["recorded_at_utc"]))
        if not self.store.append(context.scope, *items):
            raise AlreadyDecided
        return {"receipt": record}, []


def chain(result: dict) -> list[dict]:
    """List what each agent read, used and suggested, in order. The last step always waits for a person."""
    concern, facts = result["concern"], result["facts"]
    models = {item["agent"]: f"{item['model']} ({item['provider']})" for item in result["usage"]}
    ai = result["mode"] == "AI_ASSISTED"
    if result["case_id"].startswith("SAT-"):
        steps = [("satellite", "DONE", "SegFormer + LoRA and the MNDWI water index. Research only",
                  facts["S1"], facts["C1"])]
    else:
        steps = [("evidence", "DONE", "Fixed rule, no AI", "The readings and records of this case", facts["C1"]),
                 ("vision", "DONE", "Status of the camera model on the FastAPI service. No image is read",
                  "Camera model status", facts["V1"])]
    steps.append(("triage", "DONE" if ai else "RULES", models.get("triage", "Fixed rules, no AI"),
                  "The checked facts and the permitted steps", result["action_text"]))
    if not concern:
        why = ("Not needed. The rule is met and the AI agreed with it." if ai
               else "The second check needs an AI answer to check.")
        steps.append(("challenger", "SKIPPED", "Not used", "Nothing", why))
    else:
        steps.append(("challenger", "FAILED" if concern["code"] == "NOT_CHECKED" else "DONE",
                      models.get("challenger", "No answer"), "The checked facts and the suggested step", concern["text"]))
    steps.append(("review", "WAITING", "Fixed rules, no AI", "Every result above",
                  "On hold. Waiting for a person." if result["hold"] else "Waiting for a person."))
    return [{"agent": agent, "outcome": outcome, "engine": engine, "read": read, "detail": detail,
             "hands_to": steps[number + 1][0] if number + 1 < len(steps) else "person",
             # The evidence sets the first hold. From the second check on, the final hold applies.
             "hold": result["hold"] if agent in ("challenger", "review") else result["case_state"] == "HELD"}
            for number, (agent, outcome, engine, read, detail) in enumerate(steps)]
