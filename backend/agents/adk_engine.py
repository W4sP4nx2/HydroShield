"""The same review steps, run by Google ADK instead of LangGraph. Loaded only when somebody picks it.

ADK starts the steps, joins the two parallel reads, follows the routes and stops for a person. The steps, their contracts, the AI
agents, the citation check and the role rules are the product's own code in flow.py. A product run then waits in the same saved place
as any other, so any copy of the service can take the decision.
"""

from __future__ import annotations

import asyncio
import logging
from contextvars import copy_context
from dataclasses import replace
from typing import Any

from google.adk import Workflow
from google.adk.events.request_input import RequestInput
from google.adk.runners import InMemoryRunner
from google.adk.workflow import START, JoinNode, node
from google.genai.types import FunctionResponse, Part, UserContent

from .crew import AgentInputError
from .engine_state import SavedRuns, merge
from .flow import Flow, RunContext

ASK = "adk_request_input"
logging.getLogger("google_adk").setLevel(logging.CRITICAL)  # A stopped handoff is an expected result here, not an error to print.


class AdkEngine(SavedRuns):
    """Routes, a join for the parallel reads, and ADK's own request for a person's input."""

    label = "Google ADK"

    def __init__(self, flow: Flow) -> None:
        super().__init__(flow)
        self._runs: dict[str, tuple[dict, RunContext]] = {}  # The key and the question stay out of ADK's session.
        names = ("plan", "evidence", "vision", "satellite", "brief", "research", "triage", "challenger", "citations", "guardrail", "review")
        at = {name: node(self._work(name), name=name) for name in names}
        both = JoinNode(name="both_reads")
        pause, record = node(self._pause, name="person"), node(self._record, name="receipt")
        self._runner = InMemoryRunner(agent=Workflow(name="hydroshield_review", edges=[
            (START, at["plan"], {"intake": (at["evidence"], at["vision"]), "satellite": at["satellite"]}),
            (at["evidence"], both), (at["vision"], both), (both, at["brief"]), (at["satellite"], at["brief"]),
            (at["brief"], {"research": at["research"], "triage": at["triage"], "guardrail": at["guardrail"]}),
            (at["research"], at["triage"]),
            (at["triage"], {"challenger": at["challenger"], "citations": at["citations"], "guardrail": at["guardrail"]}),
            (at["challenger"], at["citations"]), (at["citations"], at["guardrail"]), (at["guardrail"], at["review"]),
            (at["review"], pause), (pause, record)]))

    def _work(self, name: str) -> Any:
        async def run(ctx: Any) -> dict:
            state, context = self._runs[ctx.session.id]
            # In a thread, so that the two reads really run side by side.
            update, goto = await asyncio.to_thread(self.step, name, state, context) if name in ("evidence", "vision") else self.step(name, state, context)
            merge(state, update)
            if name in ("plan", "brief", "triage"):
                ctx.route = "intake" if len(goto) > 1 else goto[0]
            return {"done": name}
        return run

    async def _pause(self, ctx: Any) -> RequestInput:
        state, _ = self._runs[ctx.session.id]
        return RequestInput(interrupt_id=state["trace_id"], message="A person approves or rejects.",
                            payload={"action": state["result"]["action"], "hold": state["result"]["hold"]})

    async def _record(self, ctx: Any, node_input: dict) -> dict:
        state, context = self._runs[ctx.session.id]
        self.settle(state, dict(node_input), context.scope)
        return {"done": "receipt"}

    async def _send(self, session: str, part: Part) -> list:
        return [event async for event in self._runner.run_async(user_id="person", session_id=session, new_message=UserContent(parts=[part]))]

    @staticmethod
    def _go(work: Any) -> Any:
        with asyncio.Runner() as loop:  # One loop for each call: the service answers on several threads.
            return loop.run(work, context=copy_context())  # The steps still see whose records are open.

    def start(self, case_id: str, context: RunContext) -> dict:
        state, context = self.opening(case_id, context), replace(context, engine="adk")

        async def work() -> None:
            session = state["trace_id"]
            self._runs[session] = (state, context)
            await self._runner.session_service.create_session(app_name=self._runner.app_name, user_id="person", session_id=session)
            events = await self._send(session, Part(text="Review this case."))
            if not any(session in (event.long_running_tool_ids or ()) for event in events):
                raise RuntimeError("The ADK workflow did not stop for a person.")
        self._go(work())
        self.waiting[state["trace_id"]] = (context.scope, state)
        return state["result"]

    def decide(self, trace_id: str, choice: dict, scope: str) -> dict:
        state = self.take(trace_id, scope)
        self._go(self._send(trace_id, Part(function_response=FunctionResponse(id=trace_id, name=ASK, response=choice))))
        if not state["receipt"]:
            raise RuntimeError("The ADK workflow did not continue after the decision.")
        self.close(trace_id)
        return state["receipt"]


def review(flow: Flow, case_id: str, context: RunContext) -> dict:
    """One product run with ADK, up to the person. A new engine each time, so nothing of a run stays in memory."""
    engine = AdkEngine(flow)
    try:
        result = engine.start(case_id, context)
    except TimeoutError:
        raise AgentInputError("A step did not finish. A run with Google ADK can't be continued, so run the case again.") from None
    _, state = engine.waiting[result["review_id"]]
    flow.park(state, context)
    return result
