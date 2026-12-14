"""Frozen synthetic cases for the pre-training orchestration ablation."""

from __future__ import annotations

import hashlib
import json
import math
from copy import deepcopy
from typing import Any

from pydantic import BaseModel, ConfigDict

from hydroshield.evaluation.thesis_contract import build_pretraining_equation_receipt


REVISION = "d" * 40
DIGEST = "a" * 64


class FrozenReviewCase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: str
    payload: dict[str, Any]
    expected_status: str
    expected_blockers: tuple[str, ...]
    case_sha256: str


def frozen_pretraining_cases() -> tuple[FrozenReviewCase, ...]:
    """Return immutable cases whose expected outputs define the direct baseline."""
    specifications = (
        ("valid_notebook_fixture", {}, "FIXTURE_PASS", ()),
        (
            "invalid_source_revision",
            {"candidate_revision": "e" * 40},
            "HOLD",
            (
                "SOURCE_CONTROL_REVISION_MISMATCH",
                "EQUATION_RECEIPT_REVISION_MISMATCH",
                "SPLIT_REVISION_MISMATCH",
            ),
        ),
        (
            "invalid_manifest_hash",
            {"source_control.evidence_manifest_sha256": "x" * 64},
            "HOLD",
            ("EVIDENCE_MANIFEST_HASH_INVALID",),
        ),
        (
            "missing_equation_receipt",
            {"equation_receipt": None},
            "HOLD",
            ("EQUATION_RECEIPT_MISSING",),
        ),
        (
            "cross_split_group_leakage",
            {"split_audit.group_overlap_count": 1},
            "HOLD",
            ("SPLIT_GROUP_LEAKAGE",),
        ),
        (
            "forbidden_training_tool",
            {"capability_matrix.release_manager": [
                "read_config",
                "read_report",
                "hash_artifact",
                "record_review",
                "start_training",
            ]},
            "HOLD",
            ("UNAPPROVED_AGENT_TOOL", "FORBIDDEN_AGENT_TOOL"),
        ),
        (
            "declared_data_gap",
            {"data_readiness.blocking_gaps": ["missing authorized outcome evidence"]},
            "HOLD",
            ("DECLARED_DATA_GAPS_REMAIN",),
        ),
    )
    cases: list[FrozenReviewCase] = []
    for case_id, changes, status, blockers in specifications:
        payload = synthetic_review_payload()
        for dotted_path, value in changes.items():
            _replace(payload, dotted_path, value)
        frozen = {
            "case_id": case_id,
            "payload": payload,
            "expected_status": status,
            "expected_blockers": list(blockers),
        }
        cases.append(
            FrozenReviewCase.model_validate(
                {**frozen, "case_sha256": _digest(frozen)}
            )
        )
    return tuple(cases)


def synthetic_review_payload() -> dict[str, Any]:
    """Build a fresh fixture-only review envelope with no human approval."""
    equation = build_pretraining_equation_receipt(
        candidate_revision=REVISION,
        source_name="synthetic_iot_fixture",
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
    return {
        "schema_version": 1,
        "evidence_class": "notebook_fixture",
        "candidate_revision": REVISION,
        "source_control": {
            "repository_url": "https://example.invalid/hydroshield.git",
            "candidate_revision": REVISION,
            "working_tree_clean": True,
            "evidence_manifest_sha256": DIGEST,
        },
        "authorization": {
            "status": "approved",
            "authorization_id": "fixture-auth-1",
            "compute_environments": ["local_cpu"],
            "max_training_cost_usd": 0.0,
        },
        "data_readiness": {
            "authorization_id": "fixture-auth-1",
            "authorized_scope": {
                "jurisdiction": "synthetic-utility",
                "basin_id": "synthetic-basin",
                "station_ids": ["synthetic-station"],
            },
            "source_contract_version": 1,
            "source_reports": {
                "iot": {
                    "status": "ready",
                    "records_checked": 4,
                    "contract_errors": 0,
                    "source_sha256": DIGEST,
                    "group_count": 2,
                    "timezone_coverage": 1.0,
                    "unit_coverage": 1.0,
                    "time_start_utc": "2026-01-01T00:00:00Z",
                    "time_end_utc": "2026-01-02T00:00:00Z",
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
        "equation_receipt": equation,
        "training_mission": {
            "task": "synthetic telemetry replay fixture",
            "baseline": "registered deterministic rules",
            "primary_metric": "review recall subject to workload budget",
            "compute_environment": "local_cpu",
            "estimated_cost_usd": 0.0,
            "stop_conditions": ["group leakage"],
            "output_artifacts": ["fixture-evaluation.json"],
        },
        "capability_matrix": {
            "data_steward": ["read_config", "read_report", "record_review"],
            "leakage_auditor": ["read_config", "read_report", "record_review"],
            "model_risk_reviewer": ["read_config", "read_report", "record_review"],
            "release_manager": [
                "read_config", "read_report", "hash_artifact", "record_review"
            ],
        },
        "human_approval": {
            "status": "not_requested",
            "candidate_revision": REVISION,
            "approved_by": "",
            "approved_at_utc": "",
        },
    }


def _replace(payload: dict[str, Any], dotted_path: str, value: Any) -> None:
    parts = dotted_path.split(".")
    target = payload
    for part in parts[:-1]:
        target = target[part]
    if value is None:
        target.pop(parts[-1], None)
    else:
        target[parts[-1]] = deepcopy(value)


def _digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
