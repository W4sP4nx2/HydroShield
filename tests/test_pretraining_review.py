from __future__ import annotations

from copy import deepcopy
import json
import math
from pathlib import Path

from hydroshield.evaluation.thesis_contract import build_pretraining_equation_receipt
from hydroshield.pretraining_review import integration_manifest, run_pretraining_review


REVISION = "d" * 40
DIGEST = "a" * 64


def _equation_receipt() -> dict:
    return build_pretraining_equation_receipt(
        candidate_revision=REVISION,
        source_name="iot",
        present=[True, True, True, True],
        contract_valid=[True, True, True, True],
        group_ids=["station-a", "station-a", "station-b", "station-b"],
        splits=["train", "train", "test", "test"],
        shift_reference=[0.0, 1.0, 2.0, 3.0],
        shift_comparison=[0.0, 1.0, 2.0, 3.0],
        shift_bin_edges=[-math.inf, 1.5, math.inf],
        minimum_completeness=1.0,
        minimum_contract_validity=1.0,
    )


def _ready_payload(*, evidence_class: str = "notebook_fixture") -> dict:
    return {
        "schema_version": 1,
        "evidence_class": evidence_class,
        "candidate_revision": REVISION,
        "source_control": {
            "repository_url": "https://example.invalid/hydroshield.git",
            "candidate_revision": REVISION,
            "working_tree_clean": True,
            "evidence_manifest_sha256": DIGEST,
        },
        "authorization": {
            "status": "approved",
            "authorization_id": "auth-1",
            "compute_environments": ["local_cpu"],
            "max_training_cost_usd": 0.0,
        },
        "data_readiness": {
            "authorization_id": "auth-1",
            "authorized_scope": {
                "jurisdiction": "utility-1",
                "basin_id": "basin-1",
                "station_ids": ["station-1"],
            },
            "source_contract_version": 1,
            "source_reports": {
                "iot": {
                    "status": "ready",
                    "records_checked": 100,
                    "contract_errors": 0,
                    "source_sha256": DIGEST,
                    "group_count": 4,
                    "timezone_coverage": 1.0,
                    "unit_coverage": 1.0,
                    "time_start_utc": "2026-01-01T00:00:00Z",
                    "time_end_utc": "2026-01-31T00:00:00Z",
                }
            },
            "split_strategy": "facility_then_time_block",
            "outcome_definitions": {
                "anomaly_onset": "protocol-v1",
                "operator_acknowledgement": "protocol-v1",
                "review_episode": "protocol-v1",
                "station_day": "protocol-v1",
            },
            "blocking_gaps": [],
        },
        "split_audit": {
            "candidate_revision": REVISION,
            "strategy": "facility_then_time_block",
            "group_overlap_count": 0,
            "duplicate_overlap_count": 0,
            "pre_split_transform_count": 0,
            "report_sha256": DIGEST,
        },
        "equation_receipt": _equation_receipt(),
        "training_mission": {
            "task": "telemetry anomaly replay baseline",
            "baseline": "operator limits plus station median/MAD",
            "primary_metric": "event recall subject to review budget",
            "compute_environment": "local_cpu",
            "estimated_cost_usd": 0.0,
            "stop_conditions": ["group leakage"],
            "output_artifacts": ["calibration.json", "evaluation.json"],
        },
        "capability_matrix": {
            "data_steward": ["read_config", "read_report", "record_review"],
            "leakage_auditor": ["read_config", "read_report", "record_review"],
            "model_risk_reviewer": [
                "read_config",
                "read_report",
                "record_review",
            ],
            "release_manager": [
                "read_config",
                "read_report",
                "hash_artifact",
                "record_review",
            ],
        },
        "human_approval": {
            "status": "not_requested",
            "candidate_revision": REVISION,
            "approved_by": "",
            "approved_at_utc": "",
        },
    }


def test_notebook_fixture_can_pass_but_never_permits_training() -> None:
    decision = run_pretraining_review(_ready_payload())
    assert decision.status == "FIXTURE_PASS"
    assert not decision.training_permitted
    assert decision.permitted_next_action == "REPLACE_FIXTURE_WITH_PRODUCTION_EVIDENCE"


def test_revision_change_invalidates_source_and_split_evidence() -> None:
    payload = _ready_payload()
    payload["candidate_revision"] = "e" * 40
    decision = run_pretraining_review(payload)
    assert decision.status == "HOLD"
    assert "SOURCE_CONTROL_REVISION_MISMATCH" in decision.blockers
    assert "SPLIT_REVISION_MISMATCH" in decision.blockers
    assert "EQUATION_RECEIPT_REVISION_MISMATCH" in decision.blockers


def test_missing_or_failed_equation_receipt_holds_training() -> None:
    missing = _ready_payload()
    missing.pop("equation_receipt")
    assert "EQUATION_RECEIPT_MISSING" in run_pretraining_review(missing).blockers

    failed = _ready_payload()
    failed["equation_receipt"]["data_quality"]["contract_validity_rate"] = 0.0
    decision = run_pretraining_review(failed)
    assert "EQUATION_RECEIPT_HASH_INVALID" in decision.blockers
    assert "EQUATION_QUALITY_RATES_INCONSISTENT" in decision.blockers


def test_forbidden_agent_capability_holds_training() -> None:
    payload = _ready_payload()
    payload["capability_matrix"]["release_manager"].append("start_training")
    decision = run_pretraining_review(payload)
    assert decision.status == "HOLD"
    assert "UNAPPROVED_AGENT_TOOL" in decision.blockers
    assert "FORBIDDEN_AGENT_TOOL" in decision.blockers


def test_production_evidence_requires_revision_bound_human_approval() -> None:
    payload = _ready_payload(evidence_class="production_evidence")
    awaiting = run_pretraining_review(payload)
    assert awaiting.status == "READY_FOR_HUMAN_APPROVAL"
    assert not awaiting.training_permitted

    approved = deepcopy(payload)
    approved["human_approval"] = {
        "status": "approved",
        "candidate_revision": REVISION,
        "approved_by": "release-owner",
        "approved_at_utc": "2026-11-27T00:00:00Z",
    }
    decision = run_pretraining_review(approved)
    assert decision.status == "APPROVED_TO_TRAIN"
    assert decision.training_permitted


def test_dirty_source_control_or_data_gap_holds_candidate() -> None:
    payload = _ready_payload()
    payload["source_control"]["working_tree_clean"] = False
    payload["data_readiness"]["blocking_gaps"] = ["missing outcome evidence"]
    decision = run_pretraining_review(payload)
    assert "SOURCE_CONTROL_DIRTY" in decision.blockers
    assert "DECLARED_DATA_GAPS_REMAIN" in decision.blockers


def test_integration_manifest_is_revision_and_version_pinned() -> None:
    manifest = integration_manifest()
    assert len(manifest["design_source"]["revision"]) == 40
    assert manifest["google_adk"]["package"] == "google-adk==2.15.1"
    assert manifest["gemini_advisory"]["package"] == "google-genai==3.6.1"
    assert manifest["gemini_advisory"]["tool_policy"] == "no function tools"
    assert "start_training" not in manifest["google_adk"]["tool_policy"]


def test_checked_in_example_is_deliberately_blocked() -> None:
    payload = json.loads(
        Path("configs/pretraining_review.example.json").read_text(encoding="utf-8")
    )
    decision = run_pretraining_review(payload)
    assert decision.status == "HOLD"
    assert "SOURCE_CONTROL_REVISION_INVALID" in decision.blockers
    assert not decision.training_permitted
