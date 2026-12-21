"""What an engine other than LangGraph needs: the run's state, joined and read by the same rules, and one decision for each run."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from typing import Any
from uuid import uuid4

from langchain_core.runnables.config import set_config_context

from hydroshield.roles import RoleId

from .flow import READS, AlreadyDecided, Flow, RunContext, RunNotFound, RunState, _now


def merge(state: dict, update: dict) -> None:
    """Join one step's result with the state, by the same rules that LangGraph applies. A hold is kept once it is set."""
    for name, value in update.items():
        rule = next((item for item in RunState.model_fields[name].metadata if callable(item)), None)
        state[name] = rule(state[name], value) if rule else value


def part(name: str, state: dict) -> Any:
    """What one step may read."""
    return READS[name].model_validate(deepcopy({field: state[field] for field in READS[name].model_fields}))


class SavedRuns:
    """The checks around a run that LangGraph's checkpoints give the product: whose run it is, and that it takes one decision."""

    def __init__(self, flow: Flow) -> None:
        self.flow = flow
        self.waiting: dict[str, tuple[str, Any]] = {}
        self.done: dict[str, str] = {}

    def opening(self, case_id: str, context: RunContext) -> dict:
        self.flow.crew.check_case(case_id)
        return RunState(trace_id=context.request_id or uuid4().hex, scope=context.scope, case_id=case_id, asked=bool(context.question), started_at=_now()).model_dump()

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
