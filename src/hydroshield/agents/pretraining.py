from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Mapping, Sequence

from hydroshield.evaluation.thesis_contract import (
    validate_pretraining_equation_receipt,
)
from hydroshield.readiness import assess_data_readiness


class ReviewDecision(StrEnum):
    PASS = "PASS"
    HOLD = "HOLD"


class PretrainingStatus(StrEnum):
    HOLD = "HOLD"
    FIXTURE_PASS = "FIXTURE_PASS"
    READY_FOR_HUMAN_APPROVAL = "READY_FOR_HUMAN_APPROVAL"
    APPROVED_TO_TRAIN = "APPROVED_TO_TRAIN"


@dataclass(frozen=True)
class ReviewFinding:
    reviewer: str
    decision: ReviewDecision
    codes: tuple[str, ...] = ()
    evidence: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["decision"] = self.decision.value
        return payload


@dataclass(frozen=True)
class PretrainingDecision:
    status: PretrainingStatus
    candidate_revision: str
    evidence_class: str
    training_permitted: bool
    permitted_next_action: str
    blockers: tuple[str, ...]
    findings: tuple[ReviewFinding, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["status"] = self.status.value
        payload["findings"] = [finding.to_dict() for finding in self.findings]
        return payload


REQUIRED_REVIEW_ROLES = frozenset(
    {
        "data_steward",
        "leakage_auditor",
        "model_risk_reviewer",
        "release_manager",
    }
)
READ_ONLY_TOOLS = frozenset({"read_config", "read_report", "hash_artifact", "record_review"})
FORBIDDEN_AGENT_TOOLS = frozenset(
    {
        "network_fetch",
        "plant_control",
        "publish_artifact",
        "shell",
        "start_training",
        "write_data",
    }
)

MANAGING_TEAMS_SOURCE = {
    "repository": "https://github.com/W4sP4nx2/Managing-Multi-Agent-Teams",
    "revision": "04dac95f9b0d914e8a26b551b61c49de3309dea1",
    "use": "design patterns only; no vendored code or runtime dependency",
}
GOOGLE_ADK_REVIEW_SPEC = {
    "package": "google-adk==2.15.1",
    "deployment": "optional isolated review worker",
    "workflow": "graph-based deterministic routing",
    "nodes": [
        "data_steward",
        "leakage_auditor",
        "model_risk_reviewer",
        "human_approval",
    ],
    "tool_policy": "read-only evidence tools; no training, publication, or plant control",
    "output_contract": "PretrainingDecision",
}
GEMINI_ADVISORY_SPEC = {
    "package": "google-genai==3.6.1",
    "deployment": "optional isolated review worker",
    "input_contract": "aggregate revision-bound evidence only",
    "tool_policy": "no function tools",
    "allowed_decisions": ["HOLD", "ESCALATE", "NO_NEW_BLOCKER"],
    "authority": "advisory only; cannot authorize training",
}

REVIEWER_ORDER = (
    "source_control_reviewer",
    "data_steward",
    "equation_contract_reviewer",
    "leakage_auditor",
    "model_risk_reviewer",
    "capability_auditor",
)


def integration_manifest() -> dict[str, Any]:
    """Describe the external source and optional provider boundaries."""
    return {
        "design_source": dict(MANAGING_TEAMS_SOURCE),
        "google_adk": {
            key: list(value) if isinstance(value, list) else value
            for key, value in GOOGLE_ADK_REVIEW_SPEC.items()
        },
        "gemini_advisory": {
            key: list(value) if isinstance(value, list) else value
            for key, value in GEMINI_ADVISORY_SPEC.items()
        },
    }


def run_pretraining_review(payload: Mapping[str, Any]) -> PretrainingDecision:
    """Run deterministic, revision-bound checks before any training job.

    Named reviewers are separation-of-duty labels, not autonomous authorities.
    The function calls no model, network, shell, trainer, or publication path.
    Only a matching production-evidence approval can permit training.
    """
    revision = str(payload.get("candidate_revision", "")).strip()
    evidence_class = str(payload.get("evidence_class", "")).strip()
    findings = tuple(run_pretraining_finding(payload, name) for name in REVIEWER_ORDER)
    blockers = tuple(dict.fromkeys(code for finding in findings for code in finding.codes))

    if blockers:
        return PretrainingDecision(
            status=PretrainingStatus.HOLD,
            candidate_revision=revision,
            evidence_class=evidence_class,
            training_permitted=False,
            permitted_next_action="REPAIR_EVIDENCE",
            blockers=blockers,
            findings=findings,
        )

    if evidence_class == "notebook_fixture":
        return PretrainingDecision(
            status=PretrainingStatus.FIXTURE_PASS,
            candidate_revision=revision,
            evidence_class=evidence_class,
            training_permitted=False,
            permitted_next_action="REPLACE_FIXTURE_WITH_PRODUCTION_EVIDENCE",
            blockers=(),
            findings=findings,
        )

    if evidence_class != "production_evidence":
        return PretrainingDecision(
            status=PretrainingStatus.HOLD,
            candidate_revision=revision,
            evidence_class=evidence_class,
            training_permitted=False,
            permitted_next_action="REPAIR_EVIDENCE",
            blockers=("EVIDENCE_CLASS_INVALID",),
            findings=findings,
        )

    approval_blockers = _approval_blockers(payload.get("human_approval"), revision)
    if approval_blockers:
        return PretrainingDecision(
            status=PretrainingStatus.READY_FOR_HUMAN_APPROVAL,
            candidate_revision=revision,
            evidence_class=evidence_class,
            training_permitted=False,
            permitted_next_action="REQUEST_HUMAN_APPROVAL",
            blockers=approval_blockers,
            findings=findings,
        )

    return PretrainingDecision(
        status=PretrainingStatus.APPROVED_TO_TRAIN,
        candidate_revision=revision,
        evidence_class=evidence_class,
        training_permitted=True,
        permitted_next_action="RUN_BOUND_TRAINING_JOB",
        blockers=(),
        findings=findings,
    )


def run_pretraining_finding(payload: Mapping[str, Any], reviewer: str) -> ReviewFinding:
    """Run one named read-only reviewer for the fixed LangGraph ablation.

    This public dispatcher prevents the graph from gaining a broader tool
    surface than the canonical direct-Python workflow.
    """
    revision = str(payload.get("candidate_revision", "")).strip()
    reviewers = {
        "source_control_reviewer": lambda: _review_source_control(payload, revision),
        "data_steward": lambda: _review_data(payload),
        "equation_contract_reviewer": lambda: _review_equations(payload, revision),
        "leakage_auditor": lambda: _review_split(payload, revision),
        "model_risk_reviewer": lambda: _review_mission(payload),
        "capability_auditor": lambda: _review_capabilities(payload),
    }
    try:
        return reviewers[reviewer]()
    except KeyError as exc:
        raise ValueError(f"unknown pre-training reviewer: {reviewer}") from exc


def _finding(reviewer: str, codes: Sequence[str], evidence: Mapping[str, Any]) -> ReviewFinding:
    unique = tuple(dict.fromkeys(codes))
    return ReviewFinding(
        reviewer=reviewer,
        decision=ReviewDecision.HOLD if unique else ReviewDecision.PASS,
        codes=unique,
        evidence=evidence,
    )


def _review_source_control(payload: Mapping[str, Any], revision: str) -> ReviewFinding:
    source = payload.get("source_control")
    codes: list[str] = []
    if not revision:
        codes.append("CANDIDATE_REVISION_MISSING")
    elif not _git_revision(revision):
        codes.append("SOURCE_CONTROL_REVISION_INVALID")
    if not isinstance(source, Mapping):
        codes.append("SOURCE_CONTROL_RECEIPT_MISSING")
        source = {}
    if source.get("candidate_revision") != revision:
        codes.append("SOURCE_CONTROL_REVISION_MISMATCH")
    if source.get("working_tree_clean") is not True:
        codes.append("SOURCE_CONTROL_DIRTY")
    if not _sha256_text(source.get("evidence_manifest_sha256")):
        codes.append("EVIDENCE_MANIFEST_HASH_INVALID")
    if not str(source.get("repository_url", "")).strip():
        codes.append("SOURCE_REPOSITORY_MISSING")
    return _finding(
        "source_control_reviewer",
        codes,
        {
            "candidate_revision": revision,
            "repository_url": source.get("repository_url"),
            "working_tree_clean": source.get("working_tree_clean"),
        },
    )


def _review_data(payload: Mapping[str, Any]) -> ReviewFinding:
    receipt = payload.get("data_readiness")
    if not isinstance(receipt, Mapping):
        return _finding("data_steward", ("DATA_RECEIPT_MISSING",), {})
    report = assess_data_readiness(receipt)
    return _finding(
        "data_steward",
        report.blockers,
        {"data_ready": report.ready, **report.evidence},
    )


def _review_equations(payload: Mapping[str, Any], revision: str) -> ReviewFinding:
    codes, evidence = validate_pretraining_equation_receipt(
        payload.get("equation_receipt"),
        candidate_revision=revision,
    )
    return _finding("equation_contract_reviewer", codes, evidence)


def _review_split(payload: Mapping[str, Any], revision: str) -> ReviewFinding:
    audit = payload.get("split_audit")
    codes: list[str] = []
    if not isinstance(audit, Mapping):
        codes.append("SPLIT_AUDIT_MISSING")
        audit = {}
    if audit.get("candidate_revision") != revision:
        codes.append("SPLIT_REVISION_MISMATCH")
    if audit.get("strategy") != "facility_then_time_block":
        codes.append("SPLIT_STRATEGY_INVALID")
    for key, code in (
        ("group_overlap_count", "SPLIT_GROUP_LEAKAGE"),
        ("duplicate_overlap_count", "SPLIT_DUPLICATE_LEAKAGE"),
        ("pre_split_transform_count", "PRE_SPLIT_TRANSFORM_LEAKAGE"),
    ):
        if audit.get(key) != 0:
            codes.append(code)
    if not _sha256_text(audit.get("report_sha256")):
        codes.append("SPLIT_REPORT_HASH_INVALID")
    return _finding(
        "leakage_auditor",
        codes,
        {
            "strategy": audit.get("strategy"),
            "group_overlap_count": audit.get("group_overlap_count"),
            "duplicate_overlap_count": audit.get("duplicate_overlap_count"),
        },
    )


def _review_mission(payload: Mapping[str, Any]) -> ReviewFinding:
    mission = payload.get("training_mission")
    authorization = payload.get("authorization")
    codes: list[str] = []
    if not isinstance(mission, Mapping):
        codes.append("TRAINING_MISSION_MISSING")
        mission = {}
    if not isinstance(authorization, Mapping):
        codes.append("COMPUTE_AUTHORIZATION_MISSING")
        authorization = {}
    required = ("task", "baseline", "primary_metric", "compute_environment")
    if any(not str(mission.get(key, "")).strip() for key in required):
        codes.append("TRAINING_MISSION_INCOMPLETE")
    if not _nonempty_strings(mission.get("stop_conditions")):
        codes.append("TRAINING_STOP_CONDITIONS_MISSING")
    if not _nonempty_strings(mission.get("output_artifacts")):
        codes.append("TRAINING_OUTPUT_CONTRACT_MISSING")
    allowed_compute = authorization.get("compute_environments")
    if (
        authorization.get("status") != "approved"
        or not isinstance(allowed_compute, list)
        or mission.get("compute_environment") not in allowed_compute
    ):
        codes.append("COMPUTE_ENVIRONMENT_NOT_AUTHORIZED")
    estimated_cost = mission.get("estimated_cost_usd")
    maximum_cost = authorization.get("max_training_cost_usd")
    if not _finite_nonnegative(estimated_cost) or not _finite_nonnegative(maximum_cost):
        codes.append("TRAINING_COST_INVALID")
    elif float(estimated_cost) > float(maximum_cost):
        codes.append("TRAINING_COST_EXCEEDS_AUTHORIZATION")
    return _finding(
        "model_risk_reviewer",
        codes,
        {
            "task": mission.get("task"),
            "compute_environment": mission.get("compute_environment"),
            "estimated_cost_usd": estimated_cost,
        },
    )


def _review_capabilities(payload: Mapping[str, Any]) -> ReviewFinding:
    matrix = payload.get("capability_matrix")
    codes: list[str] = []
    if not isinstance(matrix, Mapping):
        codes.append("CAPABILITY_MATRIX_MISSING")
        matrix = {}
    missing_roles = REQUIRED_REVIEW_ROLES - set(matrix)
    if missing_roles:
        codes.append("REVIEW_ROLES_MISSING")
    actual_tools: set[str] = set()
    for tools in matrix.values():
        if not isinstance(tools, list) or not all(isinstance(tool, str) and tool for tool in tools):
            codes.append("CAPABILITY_LIST_INVALID")
            continue
        actual_tools.update(tools)
    if actual_tools - READ_ONLY_TOOLS:
        codes.append("UNAPPROVED_AGENT_TOOL")
    if actual_tools.intersection(FORBIDDEN_AGENT_TOOLS):
        codes.append("FORBIDDEN_AGENT_TOOL")
    return _finding(
        "capability_auditor",
        codes,
        {
            "roles": sorted(matrix),
            "actual_tools": sorted(actual_tools),
            "forbidden_tools_present": sorted(actual_tools.intersection(FORBIDDEN_AGENT_TOOLS)),
        },
    )


def _approval_blockers(approval: Any, revision: str) -> tuple[str, ...]:
    if not isinstance(approval, Mapping):
        return ("HUMAN_APPROVAL_REQUIRED",)
    blockers: list[str] = []
    if approval.get("status") != "approved":
        blockers.append("HUMAN_APPROVAL_REQUIRED")
    if approval.get("candidate_revision") != revision:
        blockers.append("HUMAN_APPROVAL_REVISION_MISMATCH")
    if not str(approval.get("approved_by", "")).strip():
        blockers.append("HUMAN_APPROVER_MISSING")
    if not _valid_utc(approval.get("approved_at_utc")):
        blockers.append("HUMAN_APPROVAL_TIME_INVALID")
    return tuple(dict.fromkeys(blockers))


def _sha256_text(value: Any) -> bool:
    text = str(value or "")
    return len(text) == 64 and all(character in "0123456789abcdef" for character in text)


def _git_revision(value: Any) -> bool:
    text = str(value or "")
    return len(text) in {40, 64} and all(character in "0123456789abcdef" for character in text)


def _nonempty_strings(value: Any) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(item, str) and item.strip() for item in value)
    )


def _finite_nonnegative(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return float(value) >= 0.0 and float(value) < float("inf")


def _valid_utc(value: Any) -> bool:
    text = str(value or "")
    if not text.endswith(("Z", "+00:00")):
        return False
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).tzinfo is not None
    except ValueError:
        return False
