"""The review as a LangGraph graph: plan, read in parallel, choose, challenge, check citations, then wait for a person.

The path depends on the case. The coordinator picks the reads and the effort. The triage agent picks what happens
next: finish, ask for a second check, or ask for more evidence once. Code sets the least that must run.

Each node receives only the fields in its own input model, and may write only the fields in WRITES.
The hold moves one way: its reducer keeps it once any step sets it. The person step records a decision and
has no way to clear it either. The API key and the question travel in the run context, which is never saved.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as StepTimeout
from dataclasses import dataclass
from datetime import datetime, timezone
from operator import add
from time import perf_counter
from typing import Annotated, Any
from uuid import uuid4

from langgraph.graph import START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt
from langsmith import tracing_context
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter

from hydroshield.roles import Permission, need

from . import citations
from .checkpoints import CheckpointStore
from .contracts import (
    ACTIONS, CONCERNS, SCOPES, AgentUsage, ConcernNote, EvidenceHandoff, Reason, Receipt, ReviewResult, TriageHandoff,
    VisionHandoff, checked, receipt_for)
from .crew import AgentInputError, Crew
from .knowledge import Knowledge
from .memory import CaseMemory
from .openrouter import ProviderError
from .run_contracts import CasePlan, HumanChoice, LookupRequest, Passage, RunRecord, RunStep, TierUse
from .store import Item, RecordLog, tenant_of

TOKEN_CAP = 8000  # For one run, over both AI calls.
CALL_ROOM = 700  # Tokens kept free for an answer when the next call is checked against the cap.
TIMEOUTS = {"evidence": 5, "satellite": 30, "vision": 6, "scenarios": 5}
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
    core: dict[str, bool | int | str] = {}  # Core memory beside the facts: hold, effort, open concerns.
    earlier: list[str] = []
    memory_use: Annotated[list[Annotated[dict, _is(TierUse)]], add] = []
    held: Hold = False
    effort: Annotated[str, keep_highest] = "RULES"
    request: Annotated[dict, _is(LookupRequest)] | None = None
    looked_up: bool = False
    choice: Choice | None = None
    concern: Concern | None = None
    mode: str = "RULES_ONLY"
    notice: str = "No API key. The fixed rules chose this step."
    usage: Annotated[list[Annotated[dict, _is(AgentUsage)]], add] = []
    reasons: list[Annotated[dict, _is(Reason)]] = []
    dropped: int = 0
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


class TriageInput(Fields):
    packet: Evidence
    passages: Passages
    core: dict
    earlier: list[str]
    looked_up: bool
    usage: list[dict]


class LookupInput(Fields):
    case_id: str
    request: Annotated[dict, _is(LookupRequest)]
    passages: Passages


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


class ReviewInput(Fields):
    trace_id: str
    case_id: str
    asked: bool
    started_at: str
    case_plan: dict
    packet: Evidence
    camera: dict | None
    passages: Passages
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
    "vision": {"camera"}, "scenarios": {"passages", "memory_use"},
    "brief": {"packet", "core", "earlier", "memory_use", "mode", "notice"},
    "lookup": {"passages", "earlier", "memory_use", "looked_up"},
    "triage": {"choice", "request", "mode", "notice", "usage", "effort"}, "challenger": {"concern", "held", "usage"},
    "citations": {"reasons", "dropped"}, "review": {"result"}, "person": {"receipt"},
}
_FIELDS = {name: TypeAdapter(Annotated[field.annotation, *field.metadata] if field.metadata else field.annotation)
           for name, field in RunState.model_fields.items()}


@dataclass(frozen=True)
class RunContext:
    """Lives for one call. LangGraph does not save it."""

    scope: str
    key: str | None = None
    question: str = ""


class Flow:
    def __init__(self, crew: Crew, store: RecordLog, knowledge: Knowledge, *, token_cap: int = TOKEN_CAP) -> None:
        self.crew, self.store, self.knowledge, self.token_cap = crew, store, knowledge, token_cap
        self._saver = CheckpointStore(store)
        graph = StateGraph(RunState, context_schema=RunContext)
        for name, reads in {
                "plan": PlanInput, "evidence": ReadInput, "satellite": ReadInput, "vision": ReadInput,
                "scenarios": ReadInput, "brief": BriefInput, "triage": TriageInput, "lookup": LookupInput, "challenger": ChallengerInput,
                "citations": CitationsInput, "review": ReviewInput, "person": PersonInput}.items():
            graph.add_node(name, self._node(name, getattr(self, f"_{name}")), input_schema=reads,
                           destinations=tuple(WRITES))
        graph.add_edge(START, "plan")
        self._graph = graph.compile(checkpointer=self._saver)

    # ---- running ----------------------------------------------------------------------------------------------

    def start(self, case_id: str, context: RunContext) -> dict:
        self.crew.check_case(case_id)
        self._saver.prune()
        trace_id = uuid4().hex
        state = RunState(trace_id=trace_id, scope=context.scope, case_id=case_id, asked=bool(context.question), started_at=_now())
        return self._invoke(state.model_dump(), trace_id, context)  # Every field is sent, so its starting value is known.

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
        saved = self._saved(trace_id, scope)
        if saved.next != ("person",):
            raise AlreadyDecided
        choice = checked(HumanChoice, choice)
        need(choice["role"], Permission(choice["decision"].lower()))  # LangGraph keeps a sent answer, so refuse it before sending.
        self._run(Command(resume=choice), trace_id, RunContext(scope))
        return self._saved(trace_id, scope).values["receipt"]

    def _saved(self, trace_id: str, scope: str) -> Any:
        saved = self._graph.get_state(self._config(trace_id))
        if not saved.values or saved.values["scope"] != scope:
            raise RunNotFound
        return saved

    @staticmethod
    def _config(trace_id: str) -> dict:
        return {"configurable": {"thread_id": trace_id}}

    def _run(self, value: Any, trace_id: str, context: RunContext) -> dict:
        with tracing_context(enabled=False):  # Case data never goes to a tracing company, whatever the environment says.
            return self._graph.invoke(value, self._config(trace_id), context=context, durability="sync")

    def _invoke(self, value: Any, trace_id: str, context: RunContext) -> dict:
        try:
            return self._run(value, trace_id, context)["result"]
        except StepTimeout:
            raise RunStopped(trace_id) from None

    def _node(self, name: str, work: Callable) -> Callable:
        """Time a step, check what it writes and add it to the trace."""
        def run(state: BaseModel, runtime: Runtime[RunContext]) -> Command:
            started = perf_counter()
            update, goto, *more = work(state, runtime.context)
            if not update.keys() <= WRITES[name]:
                raise PermissionError(f"The {name} step may not write that field.")
            update = {field: _FIELDS[field].validate_python(value) for field, value in update.items()}
            if name in ("review", "person"):  # The trace is written by the review step, so it lists the steps before it.
                return Command(update=update, goto=goto)
            step = {"block": name, "outcome": "DONE", "latency_ms": round((perf_counter() - started) * 1000),
                    "received": list(type(state).model_fields), "hands_to": goto, **(more[0] if more else {})}
            return Command(update={**update, "steps": [checked(RunStep, step)]}, goto=goto)
        return run

    # ---- steps ------------------------------------------------------------------------------------------------

    def _plan(self, state: PlanInput, context: RunContext) -> tuple:
        """The coordinator decides which blocks run, and how much AI the case needs."""
        effort, reason = self._effort(state.case_id, bool(context.key))
        satellite = state.case_id.startswith("SAT-")
        why = {"satellite": "Compares the trained model with a water index on this scene.",
               "evidence": "Applies the fixed intake rule to the readings.",
               "vision": "Checks whether the camera model may be used."}
        blocks = [*(["satellite"] if satellite else ["evidence", "vision"])]
        lines = [(name, why[name]) for name in blocks]
        if not satellite and (effort == "FULL" or (effort == "TRIAGE" and context.question)):
            lines.append(("scenarios", "Finds scenario sections the AI may cite."))
        reads = [name for name, _ in lines]
        lines.append(("brief", "Joins the results and loads earlier decisions on this case."))
        if effort != "RULES":
            lines.append(("triage", "Suggests one of the permitted steps."))
        if effort == "FULL":
            lines.append(("challenger", "Looks for a reason to hold the suggested step."))
        if effort != "RULES":
            lines.append(("citations", "Drops any claim its sources do not support."))
        lines += [("review", "Assembles the result and saves the trace."), ("person", "Approves or rejects. Nobody else can.")]
        plan = checked(CasePlan, {
            "trace_id": state.trace_id, "case_id": state.case_id, "effort": effort, "effort_reason": reason,
            "token_cap": self.token_cap, "blocks": [{"block": name, "why": text} for name, text in lines]})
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
        return "TRIAGE", "The rule is met and the sources agree, so one AI call is enough."

    @staticmethod
    def _timed(name: str, work: Callable, *values: Any) -> Any:
        return _READERS.submit(work, *values).result(timeout=TIMEOUTS[name])

    def _evidence(self, state: ReadInput, context: RunContext) -> tuple:
        packet = self._timed("evidence", self.crew.evidence_agent, state.case_id)
        return {"packet": packet, "held": packet["state"] == "HELD"}, ["brief"]

    def _satellite(self, state: ReadInput, context: RunContext) -> tuple:
        packet = self._timed("satellite", self.crew.satellite_agent, state.case_id)
        camera = {"status": "RESEARCH_ONLY", "blockers": ["MODEL_FAILED_PROMOTION"], "evidence_basis": "none",
                  "fact": "The satellite flood model is RESEARCH_ONLY. It cannot release this hold."}
        return {"packet": packet, "camera": camera, "held": True}, ["brief"]

    def _vision(self, state: ReadInput, context: RunContext) -> tuple:
        try:
            return {"camera": self._timed("vision", self.crew.vision_agent)}, ["brief"]
        except StepTimeout:
            return {"camera": self.crew.vision_unreachable()}, ["brief"], {"outcome": "TIMED_OUT"}

    def _scenarios(self, state: ReadInput, context: RunContext) -> tuple:
        memory = CaseMemory(self.store, self.knowledge, context.scope)
        text = context.question or f"{state.case_id} review hold decision"
        try:
            passages, use = self._timed("scenarios", memory.archive, {"text": text})
        except StepTimeout:
            return {}, ["brief"], {"outcome": "TIMED_OUT"}
        return {"passages": passages, "memory_use": [use]}, ["brief"]

    def _brief(self, state: BriefInput, context: RunContext) -> tuple:
        packet = {**state.packet, "facts": {**state.packet["facts"], "V1": state.camera["fact"]}}
        update: dict = {"packet": checked(EvidenceHandoff, packet)}
        if state.case_plan["effort"] == "RULES":
            if context.key:
                update["notice"] = state.case_plan["effort_reason"]
            return update, ["review"]
        memory = CaseMemory(self.store, self.knowledge, context.scope)
        earlier, recalled = memory.recall({"case_id": state.case_id, "limit": 1})
        core = memory.core(state.case_id, packet["facts"], state.case_plan, state.held)
        if core is None:
            return {**update, "mode": "RULES_FALLBACK", "notice": "The case is too large for the AI. The fixed rules chose this step."}, ["review"]
        return {**update, "core": core[0], "earlier": earlier, "memory_use": [core[1], recalled]}, ["triage"]

    def _triage(self, state: TriageInput, context: RunContext) -> tuple:
        """Choose a step, then hand over to the challenger or straight to the citation check."""
        if context.key is None:
            return {"mode": "RULES_FALLBACK", "notice": "The AI key is gone. The fixed rules chose this step."}, ["review"]
        try:
            self._room(state.usage, [state.packet["facts"], state.passages])
            choice, usage = self.crew.triage_agent(
                context.key, state.packet, context.question, state.passages, {**state.core, "earlier": state.earlier},
                lookups=() if state.looked_up else self._lookups(state.packet["case_id"]))
        except ProviderError as error:
            self.crew.router.forget(context.key)  # A refused answer must not be reused.
            return ({"mode": "RULES_FALLBACK", "notice": f"{error} The fixed rules chose this step."}, ["review"],
                    {"outcome": "FAILED", "failure": error.failure()})
        choice = choice.model_dump(mode="json")
        if choice["next"] in ("SEARCH_SCENARIOS", "READ_HISTORY"):  # Only offered before the first lookup.
            return ({"request": {"tool": choice["next"], "text": choice["search_text"]}, "usage": [{"agent": "triage", **usage}]},
                    ["lookup"], {**self._call(usage), "tool": choice["next"]})
        agrees = choice["action"] == state.packet["default_action"] and choice["question_scope"] != "SAFETY_OR_CONTROL"
        # The agent can always ask for the second check. It cannot skip one that the rules require.
        simple = choice["next"] == "FINISH" and state.packet["state"] == "QUALIFIED" and agrees and not self.crew.sources_disagree(state.packet["case_id"])
        update = {"choice": choice, "usage": [{"agent": "triage", **usage}], "mode": "AI_ASSISTED",
                  "notice": "The AI chose from the steps the rules permit."}
        if not simple:
            update["effort"] = "FULL"  # Effort can rise during a run. It never drops.
        return update, ["citations" if simple else "challenger"], self._call(usage)

    @staticmethod
    def _lookups(case_id: str) -> tuple[str, ...]:
        """A scene never gets the scenarios. They say how the model scored against the expert label, which is the answer."""
        return ("READ_HISTORY",) if case_id.startswith("SAT-") else ("SEARCH_SCENARIOS", "READ_HISTORY")

    def _lookup(self, state: LookupInput, context: RunContext) -> tuple:
        """Run the read-only tool that the triage agent asked for, then go back to it."""
        memory = CaseMemory(self.store, self.knowledge, context.scope)
        if state.request["tool"] == "READ_HISTORY":
            earlier, use = memory.recall({"case_id": state.case_id, "limit": 5})
            return {"earlier": earlier, "memory_use": [use], "looked_up": True}, ["triage"]
        found, use = memory.archive({"text": state.request["text"]})
        known = list(state.passages.values())
        passages = [*known, *(item for item in found.values() if item not in known)]
        return ({"passages": {f"K{number}": item for number, item in enumerate(passages, 1)}, "memory_use": [use],
                 "looked_up": True}, ["triage"])

    def _room(self, usage: list[dict], sent: object) -> None:
        """Stop before a call that could pass the run's token cap."""
        used = sum(item["tokens"] or 0 for item in usage)
        if usage and used + len(json.dumps(sent)) // 4 + CALL_ROOM > self.token_cap:
            raise ProviderError("The run reached its token limit.", "TOKEN_LIMIT")

    def _challenger(self, state: ChallengerInput, context: RunContext) -> tuple:
        try:
            if context.key is None:
                raise ProviderError("The AI key is gone.", "KEY_GONE")
            self._room(state.usage, state.packet["facts"])
            answer, usage = self.crew.challenger_agent(context.key, state.packet, state.choice["action"])
        except ProviderError as error:
            if context.key:
                self.crew.router.forget(context.key)
            note = {"code": "NOT_CHECKED", "text": f"Second check did not run. {error}", "cited": []}
            return {"concern": note, "held": True}, ["citations"], {"outcome": "FAILED", "failure": error.failure()}
        note = {"code": answer.concern.value, "text": CONCERNS[answer.concern], "cited": list(dict.fromkeys(answer.cited_fact_ids))}
        update = {"concern": note, "usage": [{"agent": "challenger", **usage}]}
        if note["code"] != "NONE":  # The challenger can add a hold. It can never remove one.
            update["held"] = True
            CaseMemory(self.store, self.knowledge, context.scope).note({
                "agent": "challenger", "case_id": state.packet["case_id"], "trace_id": state.trace_id, "text": note["text"]})
        return update, ["citations"], self._call(usage)

    @staticmethod
    def _call(usage: dict) -> dict:
        return {name: usage[name] for name in ("model", "provider", "tokens", "cached") if name in usage}

    def _citations(self, state: CitationsInput, context: RunContext) -> tuple:
        kept, dropped = citations.check(state.choice["reasons"], state.packet["facts"], state.passages)
        return {"reasons": kept, "dropped": dropped}, ["review"]

    def _review(self, state: ReviewInput, context: RunContext) -> tuple:
        """Assemble the typed result and write the trace. No AI runs here."""
        packet, choice = state.packet, state.choice
        action = choice["action"] if choice else packet["default_action"]
        result = {
            "review_id": state.trace_id, "case_id": state.case_id, "case_state": packet["state"],
            "evidence_sha256": packet["evidence_sha256"], "data_class": packet["data_class"],
            "mode": state.mode, "notice": state.notice, "action": action, "action_text": ACTIONS[action],
            "answer": SCOPES[choice["question_scope"]] if choice else (
                "Add an OpenRouter or Gemini key to have your question checked against the evidence."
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
        last = {"block": "review", "outcome": "DONE", "latency_ms": 0, "received": list(ReviewInput.model_fields), "hands_to": ["person"]}
        record = {
            "trace_id": state.trace_id, "case_id": state.case_id, "data_class": packet["data_class"],
            "started_at": state.started_at, "finished_at": _now(), "plan": state.case_plan,
            "steps": [*state.steps, last], "mode": state.mode, "effort": state.effort, "action": action,
            "concern": state.concern["code"] if state.concern else None, "hold": state.held,
            "question_asked": state.asked,
            "sources": [{"id": name, "kind": "scenario", "source": state.passages[name]["heading"]} if name in state.passages
                        else {"id": name, "kind": "fact", "source": packet["facts"][name]} for name in cited],
            "claims_kept": len(state.reasons), "claims_dropped": state.dropped,
            "tokens": sum(item["tokens"] or 0 for item in state.usage), "token_cap": self.token_cap,
            "memory": state.memory_use, "evidence_sha256": packet["evidence_sha256"],
            "result_sha256": hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest(),
            "tenant": tenant_of(context.scope),
        }
        self.store.append(context.scope, Item("run", state.trace_id, checked(RunRecord, record)))
        return {"result": result}, ["person"]

    def _person(self, state: PersonInput, context: RunContext) -> tuple:
        """Stop here until a person approves or rejects. The hold is copied into the receipt, never chosen."""
        choice = checked(HumanChoice, interrupt({"review_id": state.trace_id, "action": state.result["action"],
                                                 "hold": state.result["hold"]}))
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
        steps = [("evidence", "DONE", "Fixed intake rule, no AI", "Readings, sensor health and lab result", facts["C1"]),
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
