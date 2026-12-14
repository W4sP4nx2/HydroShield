from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

import pytest

from hydroshield.executive_agent import (
    EvidenceItem,
    ExecutiveObservation,
    GovernanceAction,
)
from hydroshield.executive_benchmark import (
    Adjudication,
    BenchmarkProtocol,
    observation_from_satellite_receipts,
    run_benchmark,
    run_walkthrough,
)


def _observation(action: GovernanceAction, index: int) -> ExecutiveObservation:
    base = ExecutiveObservation(
        case_id=f"case-{index}",
        event_spec_revision="event-v1",
        evidence_manifest_sha256=f"{index + 1:064x}",
        passing_event_layer_observations=3,
        expected_event_layer_observations=3,
        missing_layers=(),
        unresolved_assumptions=(),
        claim_limits=("Research decision only.",),
        evidence_items=(EvidenceItem("receipt", "PASS", "Receipt passes."),),
        authority_valid=True,
        provenance_valid=True,
        claim_boundary_valid=True,
        independent_review_required=False,
        validation_work_required=False,
    )
    if action is GovernanceAction.STOP:
        return replace(base, authority_valid=False)
    if action is GovernanceAction.REQUEST_INDEPENDENT_REVIEW:
        return replace(base, independent_review_required=True)
    if action is GovernanceAction.FUND_FURTHER_VALIDATION:
        return replace(base, validation_work_required=True)
    return base


def test_satellite_receipt_becomes_aggregate_walkthrough(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"sources": []}\n', encoding="utf-8")
    digest = sha256(manifest.read_bytes()).hexdigest()
    receipt = tmp_path / "receipt.json"
    receipt.write_text(
        json.dumps(
            {
                "receipt_type": "public_satellite_cleaning_and_equation_trace",
                "status": "REAL_SENTINEL_PIXELS_PROCESSED_GPM_METADATA_ONLY",
                "manifest_sha256": digest,
                "aoi_id": "test_aoi",
                "schema_version": "1.0",
                "claim_ceiling": "No warning, contamination or utility-value claim.",
                "cleaning": {
                    "sentinel_1": {"source_item": "s1"},
                    "sentinel_2": {"source_item": "s2"},
                    "gpm_imerg": {"accumulation_result": None},
                },
            }
        ),
        encoding="utf-8",
    )
    observation = observation_from_satellite_receipts(receipt, manifest)
    result = run_walkthrough(observation)
    assert result["status"] == "NON_STATISTICAL_WALKTHROUGH"
    assert result["benchmark_metric_reporting_permitted"] is False
    assert result["operational_or_climate_claim_permitted"] is False
    assert result["evidence_coverage"] == {
        "numerator": 2,
        "denominator": 3,
        "value": 2 / 3,
        "missing_layers": ["NASA_GPM_IMERG_PIXELS"],
    }
    run = result["runs"][0]["result"]
    assert run["recorded_action"] == "REQUEST_INDEPENDENT_REVIEW"
    assert run["external_state_changed"] is False


def test_satellite_receipt_rejects_manifest_mismatch(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}\n", encoding="utf-8")
    receipt = tmp_path / "receipt.json"
    receipt.write_text(
        json.dumps(
            {
                "receipt_type": "public_satellite_cleaning_and_equation_trace",
                "status": "REAL_SENTINEL_PIXELS_PROCESSED_GPM_METADATA_ONLY",
                "manifest_sha256": "0" * 64,
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="does not match"):
        observation_from_satellite_receipts(receipt, manifest)


def test_walkthrough_records_provider_timeout_without_state_change() -> None:
    class TimedOutModel:
        provider = "gemini"
        model_revision = "test"

        def propose(self, observation: ExecutiveObservation) -> object:
            del observation
            raise TimeoutError

    report = run_walkthrough(
        _observation(GovernanceAction.CONTINUE_RESEARCH, 9),
        {"rules_plus_gemini": TimedOutModel()},  # type: ignore[dict-item]
    )
    failed = report["runs"][1]
    assert failed["status"] == "UNAVAILABLE"
    assert failed["error_code"] == "GEMINI_TIMEOUT"
    assert failed["result"] is None


def test_benchmark_refuses_to_score_draft_protocol() -> None:
    report = run_benchmark(
        (),
        (),
        protocol=BenchmarkProtocol("DRAFT", None, None, None),
    )
    assert report == {
        "status": "BENCHMARK_PROTOCOL_NOT_APPROVED",
        "metrics": None,
        "benchmark_metric_reporting_permitted": False,
        "operational_or_climate_claim_permitted": False,
    }


def test_approved_protocol_scores_all_four_deterministic_actions() -> None:
    actions = tuple(GovernanceAction)
    observations = tuple(
        _observation(action, index) for index, action in enumerate(actions)
    )
    adjudications = tuple(
        Adjudication(
            case_id=observation.case_id,
            expected_action=action,
            rationale_codes=("INDEPENDENT_REFERENCE",),
            reviewer_role="independent_evidence_reviewer",
            revision="review-v1",
        )
        for observation, action in zip(observations, actions, strict=True)
    )
    report = run_benchmark(
        observations,
        adjudications,
        protocol=BenchmarkProtocol(
            "APPROVED",
            "Protocol-defined frozen case count.",
            "All four governance actions represented.",
            "Two reviewers plus conflict adjudication.",
        ),
    )
    metrics = report["metrics"]["deterministic"]
    assert report["status"] == "BENCHMARK_COMPLETE"
    assert metrics["exact_action_agreement"]["value"] == 1.0
    assert metrics["macro_f1"] == 1.0
    assert metrics["trajectory_conformance"]["value"] == 1.0
