"""Read-only exercise workflow for the local Rust worker. No provider adapters or remote tools."""
import asyncio
import json
import logging
import os
import time
from uuid import uuid4

from hydroshield import cluster
from . import city
from .river_engine import Engine, Energy, Snapshot

LOG = logging.getLogger(__name__)

# Hour index, interval kWh, delivered m³, pumping head (m). Synthetic meter pairs only.
SHIFTS = {
    "peak": [(0, 40, 100, 40), (1, 70, 100, 40), (2, 40, 100, 40)],
    "reference": [(0, 35, 100, 40), (1, 45, 100, 40), (2, 40, 100, 40)],
    "load": [(0, 40, 130, 40), (1, 70, 150, 40), (2, 40, 130, 40)],
    "gap": [(0, 40, 100, 40), (2, 40, 100, 40)],
    "idle": [(0, 5, 0, 40), (1, 5, 0, 40), (2, 0, 0, 40)],
}


def river_step(s: Snapshot):
    if s.status != "ready" or s.method != "demo" or s.forecast is None or s.age:
        return {"action": "withhold"}
    level = s.history[-1][1]
    return {"action": "review" if s.crossing is not None else "observe", "mm": level,
            "lead": s.crossing * 5 if s.crossing is not None else None}


def pump_step(e: Energy):
    if e.status == "matched":
        action = "review_peak" if e.change_pct > 0 else "observe"
    else:
        action = {"gap": "check_meter", "no_delivery": "check_flow", "unmatched": "match_load"}[e.status]
    return {**e.model_dump(), "action": action}


async def handoff(evidence):
    """Require an ADK human-input event before recording the local assignment.

    The SQL receipt owns the human response across restarts. No model resumes or takes action.
    """
    from google.adk import Workflow
    from google.adk.events.request_input import RequestInput
    from google.adk.runners import InMemoryRunner
    from google.adk.workflow import START, node
    from google.genai.types import Part, UserContent

    key = uuid4().hex
    assignments = {}

    async def triage(ctx) -> dict:
        if evidence["river"]["action"] == "review":
            assignments["operator"] = evidence["river"]
        assignments["energy"] = {name: pump["action"] for name, pump in evidence["shifts"].items()
                                 if pump["action"] != "observe"}
        return assignments

    async def wait_for_review(ctx) -> RequestInput:
        return RequestInput(interrupt_id=key, message="Review exercise evidence.", payload=assignments)

    assign = node(triage, name="assign_reviewers")
    wait = node(wait_for_review, name="human_review")
    runner = InMemoryRunner(agent=Workflow(name="municipal_review", edges=[(START, assign), (assign, wait)]))
    session = dict(app_name=runner.app_name, user_id="local", session_id=key)
    try:
        await runner.session_service.create_session(**session)
        try:
            paused = False
            async for event in runner.run_async(user_id="local", session_id=key,
                                                new_message=UserContent(parts=[Part(text="Route exercise.")])):
                paused |= key in (event.long_running_tool_ids or ())
            if not paused or "energy" not in assignments:
                raise RuntimeError("Human review gate unavailable")
            return assignments
        finally:
            await runner.session_service.delete_session(**session)
    finally:
        await runner.close()


class Monitor:
    def __init__(self, engine, cache):
        from langchain_core.runnables import RunnableLambda

        self.cache = cache
        self.shifts = {}
        self.assignments = None
        self.wave = -1
        self.pumps = RunnableLambda(engine.energy) | RunnableLambda(pump_step)
        self.river = RunnableLambda(engine.read) | RunnableLambda(river_step)

    async def update(self, now):
        tick = now // 3
        wave = tick // 48
        if not self.shifts:
            self.shifts = {name: await self.pumps.ainvoke(rows) for name, rows in SHIFTS.items()}
        reading = await self.river.ainvoke(f"DEMO {tick % 48}")
        evidence = {"at": now, "river": reading, "shifts": self.shifts}
        opening = reading["action"] == "review" and self.wave != wave
        if opening or self.assignments is None:
            self.assignments = await handoff(evidence)
        if opening:
            notice = self.assignments["operator"]
            city.enqueue(wave, now, notice["mm"], notice["lead"])
            self.wave = wave
        self.cache.set(city.cache_key(), json.dumps(evidence, allow_nan=False), ex=15)


async def run():
    async with Engine() as engine:
        service = Monitor(engine, cluster.cache())
        while True:
            now = int(time.time())
            await service.update(now)
            await asyncio.sleep(max(0.1, (now // 3 + 1) * 3 - time.time()))


def supervise():
    os.environ.update(OTEL_SDK_DISABLED="true", LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false")
    while True:
        try:
            asyncio.run(run())
        except Exception as exc:
            LOG.warning("City exercise unavailable (%s), retrying", type(exc).__name__)
            time.sleep(10)
