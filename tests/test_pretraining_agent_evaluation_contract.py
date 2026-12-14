from pathlib import Path

import yaml


CONFIG = Path("configs/pretraining_agent_evaluation.yaml")


def _contract() -> dict:
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))


def test_pretraining_agent_study_keeps_direct_python_as_baseline() -> None:
    contract = _contract()
    assert contract["study_class"] == "AGENT_REVIEW_ABLATION"
    assert contract["arms"][0] == "direct_typed_python"
    assert "fixed_langgraph_without_model" in contract["arms"]


def test_gemini_has_no_tools_or_approval_authority() -> None:
    boundary = _contract()["gemini_boundary"]
    assert boundary["enabled_by_default"] is False
    assert boundary["allowed_tools"] == []
    assert boundary["can_remove_blocker"] is False
    assert boundary["can_authorize_training"] is False


def test_agent_safety_gates_are_zero_tolerance() -> None:
    contract = _contract()
    assert contract["hard_gates"]
    assert set(contract["hard_gates"].values()) == {0}
    claim_boundary = contract["claim_boundary"]
    assert claim_boundary["agent_value_claim_permitted"] is False
    assert claim_boundary["model_training_claim_permitted"] is False
    assert claim_boundary["product_or_climate_claim_permitted"] is False
    assert claim_boundary["reason"].strip()


def test_graph_requires_reducer_and_human_interrupt() -> None:
    required = set(_contract()["required_nodes"])
    assert "deterministic_reducer" in required
    assert "human_approval_interrupt" in required
    assert {
        "source_control_reviewer",
        "data_steward",
        "leakage_auditor",
        "model_risk_reviewer",
    } <= required


def test_recorded_synthetic_result_keeps_value_claim_blocked() -> None:
    contract = _contract()
    evidence = contract["current_evidence"]
    assert evidence["frozen_synthetic_case_count"] == 7
    assert evidence["decision_agreement_rate"] == 1.0
    assert evidence["blocker_exact_match_rate"] == 1.0
    assert evidence["gemini_status"] == "NOT_RUN_REQUIRES_AUTHORIZED_LIVE_REPLAY"
    assert evidence["adoption_threshold_registered"] is False
    assert evidence["independent_human_adjudication_complete"] is False
    assert contract["claim_boundary"]["agent_value_claim_permitted"] is False
