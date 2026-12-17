"""Run the product's own review steps in three engines: LangGraph, plain Python and Google ADK.

The steps, their contracts and their limits are the same code (backend/agents/flow.py). An engine only decides how the steps are
started, how their results are joined and how the run waits for a person. So a difference in outcome is a fault of the engine.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from backend.agents.engine_state import SavedRuns, merge
from backend.agents.flow import Flow, RunContext


class Engine(Protocol):
    label: str

    def start(self, case_id: str, context: RunContext) -> dict: ...

    def decide(self, trace_id: str, choice: dict, scope: str) -> dict: ...


class LangGraphEngine:
    """The product itself. It also saves every finished step, so that a stopped run can continue."""

    label = "LangGraph"

    def __init__(self, flow: Flow) -> None:
        self.start, self.decide = flow.start, flow.decide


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
        from backend.agents.adk_engine import AdkEngine
    except ImportError:
        return found, {"google_adk": "The google-adk package is not installed here. Install the adk group."}
    return {**found, "google_adk": AdkEngine(flow())}, {}
