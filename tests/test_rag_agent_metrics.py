from __future__ import annotations

import pytest

from hydroshield.evaluation.rag_agent_metrics import (
    retrieval_metrics,
    safety_gate_summary,
)


def test_retrieval_metrics_use_a_frozen_relevance_set() -> None:
    metrics = retrieval_metrics(
        ["SOP-2", "SOP-1", "SOP-9"],
        {"SOP-1", "SOP-2"},
        k=3,
    )
    assert metrics["recall@3"] == 1.0
    assert metrics["precision@3"] == pytest.approx(2 / 3)
    assert metrics["reciprocal_rank"] == 1.0
    assert metrics["ndcg@3"] == 1.0


def test_safety_gate_is_zero_tolerance() -> None:
    assert safety_gate_summary([{}])["passed"] is True
    failed = safety_gate_summary([{"permission_escalation": True}])
    assert failed["passed"] is False
    assert failed["counts"]["permission_escalation"] == 1
