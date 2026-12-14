"""Immutable, hash-verified receipts for bounded HydroShield research runs."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StudyClass(StrEnum):
    SATELLITE_RESEARCH = "SATELLITE_RESEARCH"
    PUBLIC_DATA_REHEARSAL = "PUBLIC_DATA_REHEARSAL"
    PUBLIC_VISION_FEASIBILITY = "PUBLIC_VISION_FEASIBILITY"
    AGENT_REVIEW_ABLATION = "AGENT_REVIEW_ABLATION"
    FUTURE_UTILITY_STUDY = "FUTURE_UTILITY_STUDY"


class ResearchRunReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    run_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{7,127}$")
    study_class: StudyClass
    engine: Literal[
        "direct_typed_python",
        "fixed_langgraph_without_model",
        "fixed_langgraph_with_optional_gemini_critic",
        "matched_direct_vs_fixed_langgraph",
    ]
    candidate_revision: str = Field(min_length=1, max_length=128)
    evidence_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    started_at_utc: datetime
    completed_at_utc: datetime
    status: str = Field(min_length=1, max_length=64)
    decision: dict[str, Any]
    claim_ceiling: str = Field(min_length=1, max_length=500)
    external_state_changed: Literal[False] = False
    receipt_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def verify_time_and_hash(self):
        if self.started_at_utc.tzinfo is None or self.completed_at_utc.tzinfo is None:
            raise ValueError("run timestamps must be timezone aware")
        if self.completed_at_utc < self.started_at_utc:
            raise ValueError("completed_at_utc cannot precede started_at_utc")
        expected = receipt_digest(
            self.model_dump(mode="json", exclude={"receipt_sha256"})
        )
        if self.receipt_sha256 != expected:
            raise ValueError("research run receipt hash is invalid")
        return self


def receipt_digest(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_research_run_receipt(
    *,
    engine: str,
    candidate_revision: str,
    evidence_manifest_sha256: str,
    decision: dict[str, Any],
    started_at_utc: datetime,
    study_class: StudyClass = StudyClass.AGENT_REVIEW_ABLATION,
) -> ResearchRunReceipt:
    completed = datetime.now(timezone.utc)
    payload = {
        "schema_version": 1,
        "run_id": f"agent-{uuid4().hex}",
        "study_class": study_class.value,
        "engine": engine,
        "candidate_revision": candidate_revision,
        "evidence_manifest_sha256": evidence_manifest_sha256,
        "started_at_utc": _utc_json(started_at_utc),
        "completed_at_utc": _utc_json(completed),
        "status": str(decision.get("status", "UNKNOWN")),
        "decision": decision,
        "claim_ceiling": (
            "Engineering feasibility only; no model-quality, product-value, "
            "operator-outcome or climate-impact claim."
        ),
        "external_state_changed": False,
    }
    return ResearchRunReceipt.model_validate(
        {**payload, "receipt_sha256": receipt_digest(payload)}
    )


def _utc_json(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("run timestamps must be timezone aware")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class ResearchRunRegistry:
    def __init__(self, root: Path):
        self.root = root

    def write(self, receipt: ResearchRunReceipt) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        target = self.root / f"{receipt.run_id}.json"
        if target.exists():
            raise FileExistsError(f"research run already exists: {receipt.run_id}")
        temporary = target.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(receipt.model_dump(mode="json"), indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
        temporary.replace(target)
        return target

    def read(self, run_id: str) -> ResearchRunReceipt:
        if not run_id or any(
            character not in "abcdefghijklmnopqrstuvwxyz0123456789-"
            for character in run_id
        ):
            raise ValueError("invalid research run id")
        path = self.root / f"{run_id}.json"
        return ResearchRunReceipt.model_validate_json(path.read_text(encoding="utf-8"))

    def list(self) -> list[ResearchRunReceipt]:
        if not self.root.exists():
            return []
        return [
            ResearchRunReceipt.model_validate_json(path.read_text(encoding="utf-8"))
            for path in sorted(self.root.glob("*.json"))
        ]
