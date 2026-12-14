from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

NATIVE_REPOSITORY = "https://github.com/withnative/native"
NATIVE_PINNED_COMMIT = "94352f9d90e62720e23c66269e2fe663f205e1c7"
NATIVE_LICENSE = "AGPL-3.0-only"


def _canonical_json(payload: Mapping[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def build_native_case_operation(case: Mapping[str, Any]) -> dict[str, Any]:
    """Build an idempotent Native MCP operation containing references only."""
    required = {
        "case_id",
        "basin_id",
        "jurisdiction",
        "station_id",
        "case_time_utc",
        "case_kind",
        "vision_context_status",
        "incident_evidence_status",
        "trigger_source_kinds",
        "rag_eligible",
        "claim_ceiling",
        "evidence_record_ids",
        "applicable_policy_ids",
    }
    missing = sorted(required - set(case))
    if missing:
        raise ValueError(f"case is missing Native projection fields: {missing}")

    safe_payload = {
        key: case[key]
        for key in (
            "case_id",
            "basin_id",
            "jurisdiction",
            "station_id",
            "case_time_utc",
            "case_kind",
            "vision_context_status",
            "incident_evidence_status",
            "trigger_source_kinds",
            "rag_eligible",
            "claim_ceiling",
            "evidence_record_ids",
            "applicable_policy_ids",
        )
    }
    body = json.dumps(safe_payload, indent=2, sort_keys=True)
    digest = hashlib.sha256(_canonical_json(safe_payload).encode()).hexdigest()
    case_id = str(case["case_id"])
    return {
        "tool": "create_record",
        "arguments": {
            "type": "Document",
            "kind": "note",
            "name": f"HydroShield case {case_id}",
            "summary": (
                "Revision-linked HydroShield case gate receipt; external evidence "
                "remains in its source system."
            ),
            "body": body,
            "reason": "Record the HydroShield case-type and evidence-gate outcome for audit.",
            "idempotency_key": f"hydroshield-case-{digest[:40]}",
        },
        "native_contract": {
            "repository": NATIVE_REPOSITORY,
            "commit": NATIVE_PINNED_COMMIT,
            "license": NATIVE_LICENSE,
            "transport": "local MCP over stdio",
        },
    }
