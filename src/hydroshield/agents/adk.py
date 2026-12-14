"""Model-free Google ADK graph for the isolated synthetic replay."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from hydroshield.agents.graph import ReviewerReceipt, reduce_reviewer_receipts
from hydroshield.agents.pretraining import REVIEWER_ORDER, run_pretraining_finding


class AdkReplayResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    decision: dict[str, Any]
    reviewer_receipts: tuple[ReviewerReceipt, ...]
    function_calls: int
    external_state_changed: Literal[False] = False


async def run_google_adk_replay(payload: dict[str, Any]) -> AdkReplayResult:
    """Run Python reviewer nodes and a real ADK join in one in-memory session."""
    if payload.get("evidence_class") != "notebook_fixture":
        raise ValueError("the Google ADK runner requires a synthetic notebook fixture")

    from google.adk import Workflow
    from google.adk.runners import InMemoryRunner
    from google.adk.workflow import START, JoinNode, node
    from google.genai.types import Part, UserContent

    def reviewer_node(reviewer: str):
        def review() -> dict[str, Any]:
            finding = run_pretraining_finding(payload, reviewer)
            return ReviewerReceipt.model_validate(finding.to_dict()).model_dump(mode="json")

        return node(review, name=reviewer)

    def reduce(node_input: dict[str, dict[str, Any]]) -> dict[str, Any]:
        receipts = list(node_input.values())
        decision = reduce_reviewer_receipts(payload, receipts)
        return {
            "decision": decision,
            "reviewer_receipts": sorted(
                receipts, key=lambda item: REVIEWER_ORDER.index(item["reviewer"])
            ),
        }

    reviewers = tuple(map(reviewer_node, REVIEWER_ORDER))
    workflow = Workflow(
        name="hydroshield_fixture_review",
        edges=[(START, reviewers, JoinNode(name="reviewer_join"), reduce)],
    )
    runner = InMemoryRunner(agent=workflow)
    try:
        session = await runner.session_service.create_session(
            app_name=runner.app_name, user_id="system_replay"
        )
        events = [
            event
            async for event in runner.run_async(
                user_id=session.user_id,
                session_id=session.id,
                new_message=UserContent(parts=[Part(text="Run the frozen synthetic case")]),
            )
        ]
    finally:
        await runner.close()
    result_events = [
        event
        for event in events
        if any(
            path.split("@", 1)[0] == workflow.name and "/" not in path
            for path in event.node_info.output_for or ()
        )
    ]
    if len(result_events) != 1:
        raise ValueError("Google ADK replay did not return exactly one workflow result")
    return AdkReplayResult.model_validate(
        {
            **result_events[0].output,
            "function_calls": sum(len(event.get_function_calls()) for event in events),
        }
    )
