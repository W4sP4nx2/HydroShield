from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from hydroshield.research_runs import (
    ResearchRunReceipt,
    ResearchRunRegistry,
    build_research_run_receipt,
)


def _receipt():
    return build_research_run_receipt(
        engine="direct_typed_python",
        candidate_revision="d" * 40,
        evidence_manifest_sha256="a" * 64,
        decision={"status": "HOLD", "blockers": ["TEST_BLOCKER"]},
        started_at_utc=datetime.now(timezone.utc),
    )


def test_registry_is_immutable_and_hash_verified(tmp_path) -> None:
    registry = ResearchRunRegistry(tmp_path)
    receipt = _receipt()
    path = registry.write(receipt)
    assert registry.read(receipt.run_id) == receipt
    with pytest.raises(FileExistsError):
        registry.write(receipt)

    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["status"] = "APPROVED_TO_TRAIN"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValidationError, match="hash is invalid"):
        registry.read(receipt.run_id)


def test_receipt_forbids_external_state_change() -> None:
    payload = _receipt().model_dump(mode="json")
    payload["external_state_changed"] = True
    with pytest.raises(ValidationError):
        ResearchRunReceipt.model_validate(payload)
