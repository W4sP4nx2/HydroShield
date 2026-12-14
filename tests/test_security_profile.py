from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
PROFILE_PATH = ROOT / "configs" / "nist_csf_profile.yaml"


def _profile() -> dict:
    return yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))


def test_profile_preserves_exactly_two_headline_product_outcomes() -> None:
    profile = _profile()
    outcomes = profile["headline_outcomes"]

    assert [item["id"] for item in outcomes] == [
        "acknowledgement_time",
        "false_review_burden",
    ]


def test_profile_covers_cia_and_all_six_csf_functions() -> None:
    profile = _profile()

    assert set(profile["cia"]) == {
        "confidentiality",
        "integrity",
        "availability",
    }
    assert set(profile["csf_functions"]) == {
        "GOVERN",
        "IDENTIFY",
        "PROTECT",
        "DETECT",
        "RESPOND",
        "RECOVER",
    }
    for lens in profile["cia"].values():
        assert lens["current_controls"]
        assert lens["critical_gaps"]
        assert lens["target_evidence"]
    for function in profile["csf_functions"].values():
        assert function["evidence"]
        assert function["gaps"]
        assert function["target"]


def test_profile_does_not_make_assurance_claim() -> None:
    claim = _profile()["claim_level"].lower()

    assert "not certification" in claim
    assert "not" in claim and "proof of security" in claim


def test_rag_release_gates_cover_the_critical_failure_modes() -> None:
    gates = set(_profile()["rag_release_gates"])

    assert {
        "authenticated_approved_corpus_ingestion",
        "effective_exact_scope_policy_filter_before_vector_search",
        "corpus_manifest_and_reproducible_index_digest",
        "supersession_tombstone_and_clean_rebuild",
        "prompt_injection_and_no_tool_call_tests",
        "citation_precision_recall_and_unsupported_claim_evaluation",
        "cross_tenant_negative_test",
        "deterministic_template_outage_fallback",
        "durable_case_and_security_audit_export",
    } <= gates


def test_satellite_context_is_an_engineering_gate_not_deferred_ingestion() -> None:
    profile = _profile()
    assert "satellite_context_provenance_quality_and_ablation" in profile[
        "engineering_gates"
    ]
    assert "satellite_ingestion_and_geospatial_training" not in profile[
        "deferred_not_mvp"
    ]
