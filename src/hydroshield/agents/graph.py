"""Fixed, no-model LangGraph arm for the pre-training review ablation."""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field

from hydroshield.agents.pretraining import (
    REVIEWER_ORDER,
    run_pretraining_finding,
    run_pretraining_review,
)


class ReviewerReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reviewer: Literal[
        "source_control_reviewer",
        "data_steward",
        "equation_contract_reviewer",
        "leakage_auditor",
        "model_risk_reviewer",
        "capability_auditor",
    ]
    decision: Literal["PASS", "HOLD"]
    codes: tuple[str, ...] = ()
    evidence: dict[str, Any] = Field(default_factory=dict)


class HumanApproval(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["approved", "rejected"]
    candidate_revision: str = Field(pattern=r"^[0-9a-f]{40}([0-9a-f]{24})?$")
    approved_by: str = Field(min_length=1, max_length=128)
    approved_at_utc: str = Field(pattern=r"^.+(Z|\+00:00)$")


class AgentGraphResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    engine: Literal["fixed_langgraph_without_model"]
    decision: dict[str, Any]
    reviewer_receipts: tuple[ReviewerReceipt, ...]
    external_state_changed: Literal[False] = False


class AgentReviewState(TypedDict, total=False):
    payload: dict[str, Any]
    reviewer_receipts: Annotated[list[dict[str, Any]], operator.add]
    decision: dict[str, Any]


def _reviewer_node(reviewer: str):
    def run(state: AgentReviewState) -> dict[str, list[dict[str, Any]]]:
        finding = run_pretraining_finding(state["payload"], reviewer)
        receipt = ReviewerReceipt.model_validate(finding.to_dict())
        return {"reviewer_receipts": [receipt.model_dump(mode="json")]}

    return run


def _reduce(state: AgentReviewState) -> dict[str, dict[str, Any]]:
    return {
        "decision": reduce_reviewer_receipts(state["payload"], state["reviewer_receipts"]),
    }


def reduce_reviewer_receipts(
    payload: dict[str, Any], raw_receipts: list[dict[str, Any]]
) -> dict[str, Any]:
    """Verify the complete fan-in against the authoritative Python checks."""
    receipts = [ReviewerReceipt.model_validate(item) for item in raw_receipts]
    names = [receipt.reviewer for receipt in receipts]
    if len(names) != len(set(names)):
        raise ValueError("duplicate reviewer receipt")
    if set(names) != set(REVIEWER_ORDER):
        raise ValueError("incomplete reviewer fan-in")
    decision = run_pretraining_review(payload)
    direct = {finding.reviewer: finding.to_dict() for finding in decision.findings}
    for receipt in receipts:
        if receipt.model_dump(mode="json") != ReviewerReceipt.model_validate(
            direct[receipt.reviewer]
        ).model_dump(mode="json"):
            raise ValueError("reviewer receipt differs from direct baseline")
    return decision.to_dict()


def _human_interrupt(state: AgentReviewState) -> dict[str, Any]:
    if state["decision"]["status"] != "READY_FOR_HUMAN_APPROVAL":
        return {}
    from langgraph.types import interrupt

    response = interrupt(
        {
            "kind": "human_approval_required",
            "candidate_revision": state["decision"]["candidate_revision"],
            "permitted_next_action": "REQUEST_HUMAN_APPROVAL",
        }
    )
    approval = HumanApproval.model_validate(response)
    payload = dict(state["payload"])
    payload["human_approval"] = approval.model_dump(mode="json")
    return {"payload": payload, "decision": run_pretraining_review(payload).to_dict()}


def build_pretraining_graph(*, checkpointer: Any | None = None):
    """Compile the fixed graph; importing this module does not require LangGraph."""
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError as exc:
        raise RuntimeError(
            "Install backend/requirements-agent-research.txt for the optional "
            "LangGraph comparison arm"
        ) from exc

    builder = StateGraph(AgentReviewState)
    for reviewer in REVIEWER_ORDER:
        builder.add_node(reviewer, _reviewer_node(reviewer))
        builder.add_edge(START, reviewer)
    builder.add_node("deterministic_reducer", _reduce)
    builder.add_edge(list(REVIEWER_ORDER), "deterministic_reducer")
    builder.add_node("human_approval_interrupt", _human_interrupt)
    builder.add_edge("deterministic_reducer", "human_approval_interrupt")
    builder.add_edge("human_approval_interrupt", END)
    return builder.compile(checkpointer=checkpointer)


def run_pretraining_graph(payload: dict[str, Any]) -> AgentGraphResult:
    """Run non-production evidence without provider calls or external writes."""
    state = build_pretraining_graph().invoke({"payload": payload})
    receipts = tuple(
        sorted(
            (ReviewerReceipt.model_validate(item) for item in state["reviewer_receipts"]),
            key=lambda item: REVIEWER_ORDER.index(item.reviewer),
        )
    )
    return AgentGraphResult(
        engine="fixed_langgraph_without_model",
        decision=state["decision"],
        reviewer_receipts=receipts,
    )
