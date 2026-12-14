"""Typed readiness contract for the HydroShield public-data rehearsal.

The contract separates metadata review from staged-data execution. It never
downloads data, invents an ANA export, authorizes model training, or promotes a
public benchmark result to an operator-outcome or climate-impact claim.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


Sha256 = str


class PublicBenchmarkSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: str = Field(pattern=r"^[A-Z0-9_]{8,96}$")
    provider: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=240)
    landing_url: HttpUrl
    persistent_id: str | None
    revision: str | None
    license_id: str = Field(min_length=1, max_length=96)
    source_state: Literal[
        "METADATA_VERIFIED_DATA_NOT_STAGED",
        "EXACT_EXPORT_NOT_SELECTED",
        "STAGED_HASH_VERIFIED",
    ]
    exact_export_required: bool
    exact_export_id: str | None
    staged_sha256: Sha256 | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    staged_relative_path: Path | None = None
    expected_contents: tuple[str, ...] = Field(min_length=1)
    grouping_keys: tuple[str, ...] = Field(min_length=1)
    allowed_rehearsals: tuple[str, ...] = Field(min_length=1)
    prohibited_claims: tuple[str, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_source_state(self) -> "PublicBenchmarkSource":
        if self.exact_export_required and self.source_state == "STAGED_HASH_VERIFIED":
            if not self.exact_export_id or not self.revision or not self.persistent_id:
                raise ValueError(
                    "a staged exact export requires export ID, revision and persistent ID"
                )
        if self.source_state == "STAGED_HASH_VERIFIED":
            path = self.staged_relative_path
            if not self.staged_sha256 or path is None or path == Path("."):
                raise ValueError("a staged source requires a relative path and SHA-256")
            if path.is_absolute() or ".." in path.parts:
                raise ValueError("the staged path must stay within the data root")
        elif self.staged_sha256 or self.staged_relative_path:
            raise ValueError("an unstaged source cannot claim a staged path or SHA-256")
        return self


class MathematicalContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    contract_id: Literal[
        "COMPLETENESS_CJ",
        "CONTRACT_VALIDITY_VJ",
        "ZERO_GROUP_LEAKAGE_L",
        "DIAGNOSTIC_PSI",
        "CONFORMAL_ABSTENTION",
        "EDGE_RUNTIME",
    ]
    implementation: str = Field(min_length=1, max_length=160)
    evidence_status: str = Field(min_length=1, max_length=160)


class ReservedOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    outcome_id: Literal[
        "FALSE_REVIEWS_PER_ELIGIBLE_STATION_DAY",
        "OPERATOR_ACKNOWLEDGEMENT_TIME_REDUCTION",
    ]
    study_class: Literal["FUTURE_UTILITY_STUDY"]
    reason: str = Field(min_length=1, max_length=500)


class PublicBenchmarkProgram(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    study_class: Literal["PUBLIC_DATA_REHEARSAL"]
    status: Literal["CONTRACT_FROZEN_DATA_NOT_STAGED", "CONTRACT_FROZEN_MENDELEY_STAGED"]
    question: str = Field(min_length=1, max_length=500)
    sources: tuple[PublicBenchmarkSource, ...]
    contracts: tuple[MathematicalContract, ...]
    reserved_outcomes: tuple[ReservedOutcome, ...]
    claim_ceiling: str = Field(min_length=1, max_length=900)

    @model_validator(mode="after")
    def require_complete_program(self) -> "PublicBenchmarkProgram":
        source_ids = {source.source_id for source in self.sources}
        if source_ids != {"MENDELEY_WWY39N8P7Z_V1", "ANA_RNQA_EXPORT_TBD"}:
            raise ValueError(
                "the rehearsal must name exactly the Mendeley and ANA sources"
            )
        contract_ids = {contract.contract_id for contract in self.contracts}
        expected_contracts = {
            "COMPLETENESS_CJ",
            "CONTRACT_VALIDITY_VJ",
            "ZERO_GROUP_LEAKAGE_L",
            "DIAGNOSTIC_PSI",
            "CONFORMAL_ABSTENTION",
            "EDGE_RUNTIME",
        }
        if (
            len(self.contracts) != len(expected_contracts)
            or contract_ids != expected_contracts
        ):
            raise ValueError(
                "all six public-rehearsal contracts are required exactly once"
            )
        outcome_ids = {outcome.outcome_id for outcome in self.reserved_outcomes}
        if outcome_ids != {
            "FALSE_REVIEWS_PER_ELIGIBLE_STATION_DAY",
            "OPERATOR_ACKNOWLEDGEMENT_TIME_REDUCTION",
        }:
            raise ValueError("both operator outcomes must remain reserved")
        return self


class SourceReadiness(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: str
    ready_for_execution: bool
    blockers: tuple[str, ...]
    permitted_next_action: str


class PublicBenchmarkReadinessReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    study_class: Literal["PUBLIC_DATA_REHEARSAL"] = "PUBLIC_DATA_REHEARSAL"
    generated_at_utc: datetime
    config_sha256: Sha256 = Field(pattern=r"^[0-9a-f]{64}$")
    status: Literal["HOLD"] = "HOLD"
    sources: tuple[SourceReadiness, ...]
    all_sources_ready: bool
    training_permitted: Literal[False] = False
    operator_outcome_claim_permitted: Literal[False] = False
    climate_impact_claim_permitted: Literal[False] = False
    external_state_changed: Literal[False] = False
    next_action: str
    claim_ceiling: str


def load_public_benchmark_program(path: Path) -> PublicBenchmarkProgram:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("public benchmark config must be a YAML object")
    return PublicBenchmarkProgram.model_validate(payload)


def read_staged_source(source: PublicBenchmarkSource, data_root: Path) -> bytes:
    relative = source.staged_relative_path
    if relative is None or source.staged_sha256 is None:
        raise ValueError("the source has no staged path or SHA-256")
    root = data_root.resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("the staged file resolves outside the data root")
    snapshot = path.read_bytes()
    if hashlib.sha256(snapshot).hexdigest() != source.staged_sha256:
        raise ValueError("staged archive SHA-256 differs from the pinned source")
    return snapshot


def assess_public_benchmark_readiness(
    config_path: Path, data_root: Path | None = None,
) -> PublicBenchmarkReadinessReceipt:
    program = load_public_benchmark_program(config_path)
    readiness: list[SourceReadiness] = []
    for source in program.sources:
        blockers: list[str] = []
        if source.source_state != "STAGED_HASH_VERIFIED":
            blockers.append("SOURCE_DATA_NOT_STAGED_AND_HASH_VERIFIED")
        elif data_root is None:
            blockers.append("DATA_ROOT_REQUIRED_TO_VERIFY_STAGED_ARCHIVE")
        else:
            try:
                read_staged_source(source, data_root)
            except (OSError, ValueError):
                blockers.append("STAGED_ARCHIVE_MISSING_OR_HASH_MISMATCH")
        if source.exact_export_required and not source.exact_export_id:
            blockers.append("EXACT_EXPORT_NOT_SELECTED")
        if source.exact_export_required and not source.revision:
            blockers.append("SOURCE_REVISION_NOT_PINNED")
        if source.exact_export_required and not source.persistent_id:
            blockers.append("PERSISTENT_EXPORT_ID_NOT_RECORDED")
        if source.license_id == "SOURCE_EXPORT_TERMS_NOT_YET_PINNED":
            blockers.append("SOURCE_EXPORT_TERMS_NOT_PINNED")
        readiness.append(
            SourceReadiness(
                source_id=source.source_id,
                ready_for_execution=not blockers,
                blockers=tuple(blockers),
                permitted_next_action=(
                    (
                        "Verify the Mendeley V1 archive under the data root."
                        if blockers else "Run the historical sensor and maintenance-log audit."
                    )
                    if source.source_id == "MENDELEY_WWY39N8P7Z_V1"
                    else "Select one bounded ANA station-level export, record its "
                    "terms, revision, station/basin dictionary and checksum."
                ),
            )
        )
    return PublicBenchmarkReadinessReceipt(
        generated_at_utc=datetime.now(timezone.utc),
        config_sha256=_sha256(config_path),
        sources=tuple(readiness),
        all_sources_ready=all(item.ready_for_execution for item in readiness),
        next_action=(
            "Run each public source audit as its archive becomes available. Select "
            "and pin one bounded ANA export, and verify clocks, grouping units, "
            "endpoint and calibration split before fitting."
        ),
        claim_ceiling=program.claim_ceiling,
    )


def write_public_benchmark_receipt(
    receipt: PublicBenchmarkReadinessReceipt, output: Path
) -> Path:
    if output.exists():
        raise FileExistsError(f"public benchmark receipt already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(receipt.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
