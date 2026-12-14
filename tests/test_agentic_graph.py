from __future__ import annotations

import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic import ValidationError

from hydroshield.agentic_graph import ReviewerReceipt, run_pretraining_graph
from hydroshield.pretraining_cases import REVISION, frozen_pretraining_cases
from hydroshield.pretraining_review import REVIEWER_ORDER, run_pretraining_review


def _blocked_payload() -> dict:
    return json.loads(
        Path("configs/pretraining_review.example.json").read_text(encoding="utf-8")
    )


def test_reviewer_receipt_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        ReviewerReceipt.model_validate(
            {
                "reviewer": "data_steward",
                "decision": "PASS",
                "codes": [],
                "evidence": {},
                "unreviewed": True,
            }
        )


@pytest.mark.skipif(
    importlib.util.find_spec("langgraph") is None,
    reason="optional LangGraph research dependency is not installed",
)
def test_fixed_graph_matches_direct_python_on_same_case() -> None:
    payload = _blocked_payload()
    direct = run_pretraining_review(payload).to_dict()
    graph = run_pretraining_graph(payload)
    assert graph.decision == direct
    assert tuple(receipt.reviewer for receipt in graph.reviewer_receipts) == REVIEWER_ORDER
    assert graph.external_state_changed is False


@pytest.mark.skipif(
    importlib.util.find_spec("langgraph") is None,
    reason="optional LangGraph research dependency is not installed",
)
def test_production_evidence_pauses_and_resumes_with_bound_human_approval() -> None:
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.types import Command

    from hydroshield.agentic_graph import build_pretraining_graph

    payload = deepcopy(frozen_pretraining_cases()[0].payload)
    payload["evidence_class"] = "production_evidence"
    graph = build_pretraining_graph(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "human-approval-test"}}
    interrupted = graph.invoke({"payload": payload}, config=config)
    assert interrupted["__interrupt__"][0].value == {
        "kind": "human_approval_required",
        "candidate_revision": REVISION,
        "permitted_next_action": "REQUEST_HUMAN_APPROVAL",
    }
    completed = graph.invoke(
        Command(
            resume={
                "status": "approved",
                "candidate_revision": REVISION,
                "approved_by": "test-release-owner",
                "approved_at_utc": "2026-11-30T00:00:00Z",
            }
        ),
        config=config,
    )
    assert completed["decision"]["status"] == "APPROVED_TO_TRAIN"
    assert completed["decision"]["training_permitted"] is True
