"""Run the product's own review steps in three engines: LangGraph, plain Python and Google ADK.

The steps, their contracts and their limits are the same code (backend/agents/flow.py). An engine only decides how the steps are
started, how their results are joined and how the run waits for a person. So a difference in outcome is a fault of the engine.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from typing import Any, Protocol
from uuid import uuid4

from langchain_core.runnables.config import set_config_context

from backend.agents.flow import READS, AlreadyDecided, Flow, RunContext, RunNotFound, RunState, _now
from hydroshield.roles import RoleId


class Engine(Protocol):
    label: str

    def start(self, case_id: str, context: RunContext) -> dict: ...

    def decide(self, trace_id: str, choice: dict, scope: str) -> dict: ...


def merge(state: dict, update: dict) -> None:
    """Join one step's result with the state, by the same rules that LangGraph applies. A hold is kept once it is set."""
    for name, value in update.items():
        rule = next((item for item in RunState.model_fields[name].metadata if callable(item)), None)
        state[name] = rule(state[name], value) if rule else value


def part(name: str, state: dict) -> Any:
    """What one step may read."""
    return READS[name].model_validate(deepcopy({field: state[field] for field in READS[name].model_fields}))


class LangGraphEngine:
    """The product itself. It also saves every finished step, so that a stopped run can continue."""

    label = "LangGraph"

    def __init__(self, flow: Flow) -> None:
        self.start, self.decide = flow.start, flow.decide


class SavedRuns:
    """The checks around a run that LangGraph's checkpoints give the product: whose run it is, and that it takes one decision."""

    def __init__(self, flow: Flow) -> None:
        self.flow = flow
        self.waiting: dict[str, tuple[str, Any]] = {}
        self.done: dict[str, str] = {}

    def opening(self, case_id: str, context: RunContext) -> dict:
        self.flow.crew.check_case(case_id)
        return RunState(trace_id=uuid4().hex, scope=context.scope, case_id=case_id, asked=bool(context.question), started_at=_now()).model_dump()

    def take(self, trace_id: str, scope: str) -> Any:
        if self.done.get(trace_id) == scope:
            raise AlreadyDecided
        owner, saved = self.waiting.get(trace_id, (None, None))
        if owner != scope:
            raise RunNotFound
        return saved

    def close(self, trace_id: str) -> None:
        self.done[trace_id] = self.waiting.pop(trace_id)[0]

    def step(self, name: str, state: dict, context: RunContext, work: Callable | None = None) -> tuple[dict, list[str]]:
        """The steps read their settings from this context, whichever engine calls them."""
        with set_config_context(self.flow.settings(state["trace_id"], context)) as inside:
            return inside.run(self.flow.step, name, part(name, state), context, work)

    def settle(self, state: dict, choice: dict, scope: str) -> dict:
        context = RunContext(scope, role=RoleId(choice["role"]))
        update, _ = self.step("person", state, context, lambda read, inside: self.flow.settle(read, inside, choice))
        merge(state, update)
        return state["receipt"]


class PythonEngine(SavedRuns):
    """A loop, and two threads for the parallel reads."""

    label = "Direct Python"

    def __init__(self, flow: Flow) -> None:
        super().__init__(flow)
        self.pool = ThreadPoolExecutor(max_workers=2)

    def start(self, case_id: str, context: RunContext) -> dict:
        state, following = self.opening(case_id, context), ["plan"]
        while following != ["person"]:
            calls = [self.pool.submit(self.step, name, state, context) for name in following] if len(following) > 1 else None
            results = [call.result() for call in calls] if calls else [self.step(following[0], state, context)]
            for update, _ in results:
                merge(state, update)
            following = list(dict.fromkeys(name for _, goto in results for name in goto))
        self.waiting[state["trace_id"]] = (context.scope, state)
        return state["result"]

    def decide(self, trace_id: str, choice: dict, scope: str) -> dict:
        receipt = self.settle(self.take(trace_id, scope), choice, scope)
        self.close(trace_id)
        return receipt


def engines(flow: Callable[[], Flow]) -> tuple[dict[str, Engine], dict[str, str]]:
    """Every engine that this environment can run, each with its own flow and records, and why another one cannot run."""
    found: dict[str, Engine] = {"direct_python": PythonEngine(flow()), "langgraph": LangGraphEngine(flow())}
    try:
        from .engine_adk import AdkEngine
    except ImportError:
        return found, {"google_adk": "The google-adk package is not installed here. It stays out of the product's own environment."}
    return {**found, "google_adk": AdkEngine(flow())}, {}
