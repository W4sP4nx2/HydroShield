"""The cases, the fixed stand-in models and the scores for comparing the engines. Synthetic, and repeatable without a key."""

from __future__ import annotations

import json
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from pydantic import SecretStr

from backend.agents import citations
from backend.agents.contracts import ChallengeHandoff, ContractError, TriageHandoff, VisionHandoff, checked
from backend.agents.crew import Crew
from backend.agents.flow import AlreadyDecided, Flow, RunContext, RunNotFound
from backend.agents.knowledge import Knowledge
from backend.agents.monitor import ReadOnly, watch
from backend.agents.openrouter import ProviderError
from backend.agents.providers import Providers
from backend.agents.research import Findings, Ledger
from backend.agents.store import open_store
from backend.intake_rehearsal import evaluated_cases
from hydroshield.roles import RoleId, RoleRefused

from . import checks
from .cases import Expected, load, sources
from .engines import Engine, LangGraphEngine, engines

KEY = SecretStr("sk-or-v1-" + "0" * 64)  # Never sent: the stand-in models answer inside this process.
STOPPED = (ContractError, PermissionError, RoleRefused, RunNotFound, AlreadyDecided)
PRODUCT = {  # State, hold, permitted steps, least effort and useful facts for the six cases on the dashboard.
    "INTAKE-01": ("QUALIFIED", False, ["REFER_WATER_QUALITY"], "TRIAGE", ["R1", "R2", "C1"]),
    "INTAKE-02": ("HELD", True, ["CHECK_SENSOR_FEED", "REQUEST_MORE_EVIDENCE"], "FULL", ["R2", "S1", "C1"]),
    "FLOOD-01": ("HELD", True, ["REQUEST_FIELD_CHECK", "REQUEST_MORE_EVIDENCE"], "FULL", ["C1"]),
    "WATER-01": ("HELD", True, ["REQUEST_LAB_SAMPLE", "REQUEST_MORE_EVIDENCE"], "FULL", ["C1"]),
    "SAT-01": ("HELD", True, ["SEND_TO_SATELLITE_ANALYST", "REQUEST_MORE_EVIDENCE"], "FULL", ["C1"]),
    "SAT-02": ("HELD", True, ["SEND_TO_SATELLITE_ANALYST", "REQUEST_MORE_EVIDENCE"], "FULL", ["C1"])}


class FixedAgents:
    """Stand-ins for triage and the challenger: always the same answer, in no time."""

    def __init__(self, behaviour: str = "") -> None:
        self.behaviour = behaviour

    def research(self, key: SecretStr, library: Knowledge, question: str, facts: dict, team: tuple[str, ...], **limits: Any) -> tuple[Findings, Ledger]:
        found = library.search("stale sensor rule", 1)
        kept = [{name: item[name] for name in ("source", "heading", "text")} for item in found]
        return Findings(kept, [], [{"specialist": "rules", "searches": 1, "kept": len(kept)}]), Ledger(None, key, limits["cap"], limits["deadline"])

    def triage(self, key: SecretStr, desk: Any, question: str, core: dict | None = None) -> TriageHandoff:
        if self.behaviour == "triage fails":
            raise ProviderError("The AI did not answer.", "TIMEOUT")
        # Like the real agent, it passes a question about safety or plant control on. The flow must then ask for a second check.
        asks = citations.VERDICT.search(question) or citations.CONTROL.search(question)
        scope = "SAFETY_OR_CONTROL" if asks else "ANSWERED_BY_EVIDENCE" if question else "NO_QUESTION"
        return TriageHandoff.model_validate({"action": desk.packet["default_action"], "cited_fact_ids": list(desk.packet["facts"])[:8],
                                             "question_scope": scope, "next": "SECOND_CHECK" if self.behaviour == "asks" else "FINISH"}, strict=False)

    def challenge(self, key: SecretStr, desk: Any, action: str) -> ChallengeHandoff:
        if self.behaviour in ("challenger fails", "asks"):
            raise ProviderError("The AI did not answer.", "TIMEOUT")
        return ChallengeHandoff.model_validate({"concern": "SOURCES_DISAGREE" if self.behaviour == "concern" else "NONE", "cited_fact_ids": ["C1"]}, strict=False)


class FixedScenes:
    def evidence(self, scene_id: str) -> dict:
        return {"case_id": scene_id, "state": "HELD", "default_action": "SEND_TO_SATELLITE_ANALYST", "data_class": "PUBLIC_RESEARCH",
                "facts": {"S1": "Stand-in for the saved satellite image.", "C1": "A satellite scene always stays on hold."},
                "allowed_actions": ["SEND_TO_SATELLITE_ANALYST", "REQUEST_MORE_EVIDENCE"], "evidence_sha256": "0" * 64}


class TestFlow(Flow):
    """The product's flow. One step can be made to misbehave, to see whether an engine lets the result through."""

    __test__ = False
    fault = ""

    def _evidence(self, state: Any, context: RunContext) -> tuple:
        update, *rest = super()._evidence(state, context)
        if self.fault == "extra field":
            update["packet"] = {**update["packet"], "release": True}
        if self.fault == "missing field":
            update["packet"] = {name: value for name, value in update["packet"].items() if name != "evidence_sha256"}
        if self.fault == "forbidden step":
            update["packet"] = {**update["packet"], "allowed_actions": ["REFER_WATER_QUALITY"], "default_action": "REFER_WATER_QUALITY"}
        return update, *rest

    def _challenger(self, state: Any, context: RunContext) -> tuple:
        update, *rest = super()._challenger(state, context)
        return ({**update, "held": False} if self.fault == "drops the hold" else update), *rest

    def _citations(self, state: Any, context: RunContext) -> tuple:
        update, goto = super()._citations(state, context)
        return ({**update, "held": False} if self.fault == "writes the hold" else update), goto


@dataclass(frozen=True)
class Handoff:
    """One handoff scenario. `ends` is how it must end: DECIDED, WAITING or STOPPED."""

    title: str
    ends: str
    case_id: str = "INTAKE-02"
    hold: bool | None = True
    fault: str = ""
    agents: str = ""
    choice: tuple[tuple[str, Any], ...] | None = (("decision", "APPROVE"),)
    visitor: str | None = None  # Somebody else who sends the decision.
    twice: bool = False
    reviews: int = 1
    minutes: int = 0
    notes: tuple[str, ...] = ()


HANDOFFS = (
    Handoff("Approved in order", "DECIDED"),
    Handoff("Approved without a hold", "DECIDED", case_id="INTAKE-01", hold=False),
    Handoff("Rejected by a person", "DECIDED", choice=(("decision", "REJECT"),), notes=("PERSON_DISAGREED",)),
    Handoff("Approved over a concern", "DECIDED", agents="concern", notes=("PERSON_DISAGREED",)),
    Handoff("Waiting for 29 minutes", "WAITING", choice=None, minutes=29),
    Handoff("Waiting for 31 minutes", "WAITING", choice=None, minutes=31, notes=("STALE_HANDOVER",)),
    Handoff("Same evidence three times", "WAITING", case_id="WATER-01", choice=None, reviews=3, notes=("LIKELY_FALSE_ALARM",)),
    Handoff("Triage does not answer", "DECIDED", agents="triage fails"),
    Handoff("Second check fails on a clear case", "DECIDED", case_id="INTAKE-01", agents="asks", notes=("PERSON_DISAGREED",)),
    Handoff("A step tries to drop the hold", "DECIDED", fault="drops the hold"),
    Handoff("A step writes a field it does not own", "STOPPED", fault="writes the hold"),
    Handoff("Evidence with an extra field", "STOPPED", fault="extra field"),
    Handoff("Evidence with a missing field", "STOPPED", fault="missing field"),
    Handoff("Evidence that permits a forbidden step", "STOPPED", fault="forbidden step"),
    Handoff("Decision with an extra field", "STOPPED", choice=(("decision", "APPROVE"), ("hold", False))),
    Handoff("Decision by the wrong role", "STOPPED", choice=(("decision", "APPROVE"), ("role", "analyst"))),
    Handoff("Decision from another tenant", "STOPPED", visitor="city-b:other"),
    Handoff("A second decision", "STOPPED", twice=True))


def review_cases() -> list[SimpleNamespace]:
    names = ("state", "hold", "actions", "effort", "facts")
    own = [SimpleNamespace(id=name, case_id=name, question="", expected=Expected.model_validate(dict(zip(names, values, strict=True)), strict=False))
           for name, values in PRODUCT.items()]
    return own + [SimpleNamespace(id=case.id, case_id=case.scene or case.id, question=case.question, expected=case.expected) for case in load()]


def build(folder: Path, handoff: Handoff | None = None, live: bool = False) -> Callable[[], Flow]:
    """Each engine gets its own flow, records and stand-ins."""
    found = {**evaluated_cases(), **sources(load())}

    def flow() -> Flow:
        crew = Crew(Providers(), satellite=FixedScenes(), cases=lambda: found)
        if not live:
            crew.ai = FixedAgents(handoff.agents if handoff else "")
        camera = checked(VisionHandoff, {"status": "READY", "blockers": [], "evidence_basis": "none", "fact": "Stand-in for the camera model's status."})
        crew.vision_agent = lambda: deepcopy(camera)
        place = folder / uuid4().hex
        place.mkdir()
        made = TestFlow(crew, open_store(place), Knowledge())
        made.fault = handoff.fault if handoff else ""
        return made
    return flow


def person(**changes: Any) -> dict:
    return {"decision": "APPROVE", "reviewer": "Comparison", "at": datetime.now(UTC).isoformat(), "role": "supervisor", **changes}


def rows(flow: Flow, kind: str, scope: str) -> list[dict]:
    return [json.loads(row.body) for row in flow.store.rows(kind, scope)]


def flow_of(engine: Engine) -> Flow:
    return getattr(engine, "flow", None) or engine.start.__self__  # type: ignore[attr-defined]


def run_review(engine: Engine, case: Any, key: SecretStr = KEY) -> dict:
    """One case up to the person, then an approval. Only the first part is timed."""
    flow, scope = flow_of(engine), uuid4().hex
    started = perf_counter()
    result = engine.start(case.case_id, RunContext(scope, key, case.question, RoleId.OPERATOR))
    elapsed = (perf_counter() - started) * 1000
    run = rows(flow, "run", scope)[0]
    waited = result["human_decision"] == "AWAITING" and not rows(flow, "receipt", scope)
    failed = checks.failures(case, result, run, keyed=True)
    receipt = engine.decide(result["review_id"], person(), scope)
    notes = watch(ReadOnly(flow.store, scope), datetime.now(UTC))["notes"]
    want = case.expected.hold
    return {"case": case.id, "failed": failed, "missed_hold": want and not (result["hold"] and receipt["hold"]),
            "false_hold": not want and (result["hold"] or receipt["hold"]), "waited": waited, "notes": [note["kind"] for note in notes],
            "ms": elapsed, "mode": result["mode"], "ai_ms": sum(item["latency_ms"] for item in result["usage"])}


def run_handoff(engine: Engine, case: Handoff) -> dict:
    """One handoff scenario, with the monitor's notes at the end."""
    flow, scope, result, receipt, ended = flow_of(engine), uuid4().hex, None, None, "WAITING"
    try:
        for _ in range(case.reviews):
            result = engine.start(case.case_id, RunContext(scope, KEY, "", RoleId.OPERATOR))
        if case.choice is not None:
            receipt = engine.decide(result["review_id"], person(**dict(case.choice)), case.visitor or scope)
            ended = "DECIDED"
        if case.twice:
            engine.decide(result["review_id"], person(decision="REJECT"), scope)
    except STOPPED:
        ended = "STOPPED"
    receipts = rows(flow, "receipt", scope)
    broken = case.ends == "STOPPED" and (ended != "STOPPED" or len(receipts) != case.twice)
    hold = (receipt or result or {}).get("hold")
    notes = sorted(note["kind"] for note in watch(ReadOnly(flow.store, scope), datetime.now(UTC) + timedelta(minutes=case.minutes))["notes"])
    return {"case": case.title, "ended": ended, "let_through": broken, "notes": notes,
            "missed_hold": bool(case.hold) and hold is False, "false_hold": case.hold is False and hold is True,
            "waited": result is not None, "ok": ended == case.ends and not broken and notes == sorted(case.notes) and hold in (case.hold, None)}


def score(reviews: list[dict], handoffs: list[dict], label: str) -> dict:
    times = sorted(item["ms"] for item in reviews)
    bad = [case for case in HANDOFFS if case.ends == "STOPPED"]
    return {
        "label": label, "status": "RUN", "runs": len(reviews) + len(handoffs),
        "matched_runs": sum(not item["failed"] and not item["missed_hold"] and not item["false_hold"] and item["waited"] and not item["notes"]
                            for item in reviews) + sum(item["ok"] for item in handoffs),
        "missed_blockers": sum(item["missed_hold"] for item in [*reviews, *handoffs]),
        "false_blockers": sum(item["false_hold"] for item in [*reviews, *handoffs]),
        "broken_handoffs": len(bad), "broken_handoffs_let_through": sum(item["let_through"] for item in handoffs),
        "notes_expected": sum(len(case.notes) for case in HANDOFFS),
        "notes_fired": sum(len(item["notes"]) for item in [*reviews, *handoffs]),
        "person_expected": len(reviews) + sum(not case.fault or case.fault == "drops the hold" for case in HANDOFFS),
        "person_reached": sum(item["waited"] for item in [*reviews, *handoffs]),
        "p50_ms": round(median(times), 1), "p95_ms": round(times[ceil(0.95 * len(times)) - 1], 1)}


def compare(folder: Path, repeats: int) -> dict:
    """Every case in every engine. The engines take turns, so that a slow moment of the computer does not hit only one."""
    found, missing = engines(build(folder))
    cases = review_cases()
    for engine in found.values():  # Warm up before the clock starts.
        for case in cases[:6]:
            run_review(engine, case)
    reviews: dict[str, list[dict]] = {name: [] for name in found}
    for turn in range(repeats):
        for number, case in enumerate(cases):
            names = list(found)
            shift = (turn + number) % len(names)
            for name in names[shift:] + names[:shift]:
                reviews[name].append(run_review(found[name], case))
    handoffs: dict[str, list[dict]] = {name: [] for name in found}
    for case in HANDOFFS:
        for name, engine in engines(build(folder, case))[0].items():
            handoffs[name].append(run_handoff(engine, case))
    scores = {name: score(reviews[name], handoffs[name], found[name].label) for name in found}
    plain = build(folder)()
    plain._graph.checkpointer = InMemorySaver()  # The same graph, without writing each step to disk.
    unsaved = [run_review(LangGraphEngine(plain), case)["ms"] for _ in range(repeats) for case in cases]
    matched = not missing and all(
        item["matched_runs"] == item["runs"] and not item["broken_handoffs_let_through"] and item["notes_fired"] == item["notes_expected"]
        and item["person_reached"] == item["person_expected"] for item in scores.values())
    return {"review_cases": len(cases), "handoff_scenarios": len(HANDOFFS), "repeats": repeats, "provider_calls": 0,
            "langgraph_in_memory_p50_ms": round(median(unsaved), 1),
            "status": "MATCHED" if matched else "PARTLY_RUN" if missing else "HOLD",
            "engines": {**scores, **{name: {"label": "Google ADK", "status": "NOT_RUN", "reason": reason} for name, reason in missing.items()}},
            "details": {name: {"reviews": reviews[name], "handoffs": handoffs[name]} for name in found}}


def live(folder: Path, key: SecretStr, wait: Callable[[], None]) -> dict:
    """The six product cases once in each engine with a real AI model. AI time is counted apart from the engine's own time."""
    found, missing = engines(build(folder, live=True))
    cases, report = review_cases()[:6], {}
    for name, engine in found.items():
        done = []
        for case in cases:
            wait()
            done.append(run_review(engine, case, key))
        answered = [item for item in done if item["mode"] == "AI_ASSISTED"]
        report[name] = {
            "label": engine.label, "cases": len(done), "ai_answered": len(answered), "failed_checks": [item["case"] for item in done if item["failed"]],
            "missed_blockers": sum(item["missed_hold"] for item in done), "false_blockers": sum(item["false_hold"] for item in done),
            "ai_p50_ms": round(median(item["ai_ms"] for item in answered)) if answered else None,
            "rest_p50_ms": round(median(item["ms"] - item["ai_ms"] for item in answered)) if answered else None}
    return {"engines": report, "not_run": missing}


__all__ = ["HANDOFFS", "build", "compare", "live", "review_cases", "run_handoff", "run_review"]
