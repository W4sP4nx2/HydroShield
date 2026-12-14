"""Inject normalized synthetic IoT observations into the six pre-training reviewers."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from math import inf
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, FiniteFloat, model_validator

from hydroshield.agents.graph import run_pretraining_graph
from hydroshield.evaluation.data_quality import data_quality_rates, group_split_leakage
from hydroshield.evaluation.thesis_contract import build_pretraining_equation_receipt
from hydroshield.pretraining_cases import REVISION, synthetic_review_payload
from hydroshield.agents.pretraining import run_pretraining_review
from hydroshield.research_runs import receipt_digest


FixtureId = Annotated[str, Field(pattern=r"^fixture-[a-z0-9-]{1,48}$")]


class FixtureModel(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid", hide_input_in_errors=True)


class ExpectedObservation(FixtureModel):
    observation_id: FixtureId
    group_id: FixtureId
    split: Literal["train", "calibration", "test"]
    timestamp_utc: AwareDatetime


class ObservedReading(FixtureModel):
    observation_id: FixtureId
    timestamp_utc: AwareDatetime
    value: FiniteFloat
    unit: str = Field(min_length=1, max_length=16)


class SyntheticReplayInput(FixtureModel):
    schema_version: Literal[1]
    kind: Literal["synthetic_iot"]
    expected: tuple[ExpectedObservation, ...] = Field(min_length=3, max_length=1000)
    observations: tuple[ObservedReading, ...] = Field(max_length=2000)

    @model_validator(mode="after")
    def validate_schedule(self) -> SyntheticReplayInput:
        if len({item.observation_id for item in self.expected}) != len(self.expected):
            raise ValueError("the expected schedule must contain unique observation IDs")
        if {item.split for item in self.expected} != {"train", "calibration", "test"}:
            raise ValueError("the expected schedule requires train, calibration and test")
        if any(item.timestamp_utc.utcoffset() != timedelta(0) for item in self.expected):
            raise ValueError("expected timestamps must use UTC")
        return self


class ReplayEvidence(FixtureModel):
    expected_count: int
    observed_count: int
    contract_valid_count: int
    completeness_rate: float
    contract_validity_rate: float
    rejected_reading_count: int
    group_overlap_count: int
    psi: float | None


class SyntheticReplayResult(FixtureModel):
    status: Literal["FIXTURE_PASS", "HOLD"]
    blockers: tuple[str, ...]
    evidence_class: Literal["notebook_fixture"] = "notebook_fixture"
    candidate_revision: str = Field(default=REVISION, pattern=r"^[0-9a-f]{40}$")
    evidence_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    equation_receipt_sha256: str | None
    split_audit_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    evidence: ReplayEvidence
    reviewer_decisions: tuple[tuple[str, Literal["PASS", "HOLD"]], ...]
    training_permitted: Literal[False] = False


def replay_synthetic_input(packet: SyntheticReplayInput) -> SyntheticReplayResult:
    """Build receipts from observations and require agreement of both existing engines."""
    evidence_hash = receipt_digest(packet.model_dump(mode="json"))
    rows: dict[str, list[ObservedReading]] = defaultdict(list)
    for reading in packet.observations:
        rows[reading.observation_id].append(reading)

    present: list[bool] = []
    valid: list[bool] = []
    shift: dict[str, list[float]] = {"train": [], "calibration": []}
    for slot in packet.expected:
        matches = rows.get(slot.observation_id, [])
        present.append(bool(matches))
        usable = len(matches) == 1 and _matches_contract(matches[0], slot)
        valid.append(usable)
        if usable and slot.split in shift:
            shift[slot.split].append(matches[0].value)

    groups = [item.group_id for item in packet.expected]
    splits = [item.split for item in packet.expected]
    quality = data_quality_rates(present, valid)
    leakage = group_split_leakage(groups, splits)
    equation = None
    if shift["train"] and shift["calibration"]:
        equation = build_pretraining_equation_receipt(
            candidate_revision=REVISION,
            source_name="synthetic_normalized_iot",
            present=present,
            contract_valid=valid,
            group_ids=groups,
            splits=splits,
            shift_reference=shift["train"],
            shift_comparison=shift["calibration"],
            shift_bin_edges=[-inf, 0.5, inf],
            minimum_completeness=1.0,
            minimum_contract_validity=1.0,
        )

    rejected = len(packet.observations) - sum(valid)
    payload = synthetic_review_payload()
    payload["source_control"]["evidence_manifest_sha256"] = evidence_hash
    source = payload["data_readiness"]["source_reports"]["iot"]
    source.update(
        records_checked=len(packet.observations),
        contract_errors=rejected,
        source_sha256=evidence_hash,
        group_count=leakage["group_count"],
        time_start_utc=min(item.timestamp_utc for item in packet.expected).isoformat(),
        time_end_utc=max(item.timestamp_utc for item in packet.expected).isoformat(),
    )
    split_audit = {**payload["split_audit"], "group_overlap_count": leakage["leakage_count"]}
    split_audit.pop("report_sha256")
    split_audit_hash = receipt_digest({"evidence_manifest_sha256": evidence_hash, **split_audit})
    payload["split_audit"] = {**split_audit, "report_sha256": split_audit_hash}
    payload["equation_receipt"] = equation

    direct = run_pretraining_review(payload)
    graph = run_pretraining_graph(payload)
    if direct.to_dict() != graph.decision:
        raise ValueError("synthetic replay engines disagreed on the review decision")
    status = direct.status.value
    if direct.training_permitted or status not in {"FIXTURE_PASS", "HOLD"}:
        raise ValueError("synthetic evidence exceeded fixture authority")

    return SyntheticReplayResult(
        status=status,
        blockers=direct.blockers,
        evidence_manifest_sha256=evidence_hash,
        equation_receipt_sha256=equation["receipt_sha256"] if equation else None,
        split_audit_sha256=split_audit_hash,
        evidence=ReplayEvidence(
            expected_count=quality["expected_count"],
            observed_count=quality["observed_count"],
            contract_valid_count=quality["contract_valid_count"],
            completeness_rate=quality["completeness_rate"],
            contract_validity_rate=quality["contract_validity_rate"],
            rejected_reading_count=rejected,
            group_overlap_count=leakage["leakage_count"],
            psi=equation["shift_diagnostic"]["psi"] if equation else None,
        ),
        reviewer_decisions=tuple(
            (finding.reviewer, finding.decision.value) for finding in direct.findings
        ),
    )


def _matches_contract(reading: ObservedReading, slot: ExpectedObservation) -> bool:
    return (
        reading.timestamp_utc.utcoffset() == timedelta(0)
        and reading.timestamp_utc == slot.timestamp_utc
        and reading.unit == "1"
        and 0 <= reading.value <= 1
    )
