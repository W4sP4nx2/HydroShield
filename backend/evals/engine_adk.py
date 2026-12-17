"""The same review steps as a Google ADK workflow. Needs the google-adk package, which the product itself does not use."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from google.adk import Workflow
from google.adk.events.request_input import RequestInput
from google.adk.runners import InMemoryRunner
from google.adk.workflow import START, JoinNode, node
from google.genai.types import FunctionResponse, Part, UserContent

from backend.agents.flow import Flow, RunContext

from .engines import SavedRuns, merge

ASK = "adk_request_input"
logging.getLogger("google_adk").setLevel(logging.CRITICAL)  # A stopped handoff is an expected result here, not an error to print.


class AdkEngine(SavedRuns):
    """Routes, a join for the parallel reads, and ADK's own request for a person's input."""

    label = "Google ADK"

    def __init__(self, flow: Flow) -> None:
        super().__init__(flow)
        self._runs: dict[str, tuple[dict, RunContext]] = {}  # The key and the question stay out of ADK's session.
        self._loop = asyncio.Runner()
        names = ("plan", "evidence", "vision", "satellite", "brief", "triage", "challenger", "citations", "review")
        at = {name: node(self._work(name), name=name) for name in names}
        both = JoinNode(name="both_reads")
        pause, record = node(self._pause, name="person"), node(self._record, name="receipt")
        self._runner = InMemoryRunner(agent=Workflow(name="hydroshield_review", edges=[
            (START, at["plan"], {"intake": (at["evidence"], at["vision"]), "satellite": at["satellite"]}),
            (at["evidence"], both), (at["vision"], both), (both, at["brief"]), (at["satellite"], at["brief"]),
            (at["brief"], {"triage": at["triage"], "review": at["review"]}),
            (at["triage"], {"challenger": at["challenger"], "citations": at["citations"], "review": at["review"]}),
            (at["challenger"], at["citations"]), (at["citations"], at["review"]), (at["review"], pause), (pause, record)]))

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
        return [event async for event in self._runner.run_async(user_id="comparison", session_id=session, new_message=UserContent(parts=[part]))]

    def start(self, case_id: str, context: RunContext) -> dict:
        state = self.opening(case_id, context)

        async def work() -> None:
            session = state["trace_id"]
            self._runs[session] = (state, context)
            await self._runner.session_service.create_session(app_name=self._runner.app_name, user_id="comparison", session_id=session)
            events = await self._send(session, Part(text="Review this case."))
            if not any(session in (event.long_running_tool_ids or ()) for event in events):
                raise RuntimeError("The ADK workflow did not stop for a person.")
        self._loop.run(work())
        self.waiting[state["trace_id"]] = (context.scope, state)
        return state["result"]

    def decide(self, trace_id: str, choice: dict, scope: str) -> dict:
        state = self.take(trace_id, scope)
        self._loop.run(self._send(trace_id, Part(function_response=FunctionResponse(id=trace_id, name=ASK, response=choice))))
        if not state["receipt"]:
            raise RuntimeError("The ADK workflow did not continue after the decision.")
        self.close(trace_id)
        return state["receipt"]
