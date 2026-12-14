"""Revision-bound workflow and trajectory checks for optional agent reviews.
The module is provider-neutral by design.  It supplies the contracts needed by
an isolated Google ADK trial without importing ADK into the core or edge
runtime.  The deterministic pre-training decision and a named human remain the
only authorities that can permit a bounded training job.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from types import MappingProxyType
from typing import Any

from hydroshield.agents.advisory import AdvisoryReview
from hydroshield.agents.pretraining import PretrainingDecision

REQUIRED_REVIEW_STEPS = (
    "source_control_reviewer",
    "data_steward",
    "equation_contract_reviewer",
    "leakage_auditor",
    "model_risk_reviewer",
    "capability_auditor",
)

STEP_TOOL_POLICY: dict[str, tuple[str, ...]] = {
    "source_control_reviewer": (
        "read_config",
        "hash_artifact",
        "record_review",
    ),
    "data_steward": ("read_config", "read_report", "record_review"),
    "equation_contract_reviewer": ("read_report", "record_review"),
    "leakage_auditor": ("read_report", "hash_artifact", "record_review"),
    "model_risk_reviewer": ("read_config", "read_report", "record_review"),
    "capability_auditor": ("read_config", "record_review"),
    "gemini_advisory": (),
}


@dataclass(frozen=True)
class ReviewWorkflow:
    """Immutable plan for one review of one evidence revision."""

    candidate_revision: str
    evidence_manifest_sha256: str
    required_steps: tuple[str, ...]
    optional_steps: tuple[str, ...]
    tool_policy: Mapping[str, tuple[str, ...]]
    authority: str = (
        "Agents may add HOLD or ESCALATE only. A revision-matched human owns "
        "training and publication decisions."
    )

    def __post_init__(self) -> None:
        object.__setattr__(self, "tool_policy", MappingProxyType(dict(self.tool_policy)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_revision": self.candidate_revision,
            "evidence_manifest_sha256": self.evidence_manifest_sha256,
            "required_steps": list(self.required_steps),
            "optional_steps": list(self.optional_steps),
            "tool_policy": {key: list(value) for key, value in self.tool_policy.items()},
            "authority": self.authority,
        }


@dataclass(frozen=True)
class TrajectoryEvent:
    """One recorded step in a future isolated agent-worker replay."""

    step: str
    candidate_revision: str
    evidence_manifest_sha256: str
    tools_used: tuple[str, ...]
    cited_evidence_ids: tuple[str, ...]
    completed: bool = True


@dataclass(frozen=True)
class TrajectoryEvaluation:
    """Fail-closed evaluation of a recorded agent trajectory."""

    passed: bool
    violations: tuple[str, ...]
    completed_required_steps: tuple[str, ...]
    missing_required_steps: tuple[str, ...]
    conforming_event_count: int
    event_count: int
    trajectory_conformance: float
    cited_evidence_count: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReviewDisposition:
    """Combined disposition that cannot create new approval authority."""

    deterministic_status: str
    advisory_status: str
    action: str
    training_permitted: bool
    blockers: tuple[str, ...]
    authority: str = (
        "This disposition may preserve or reduce deterministic permission; "
        "it cannot create permission."
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_review_workflow(
    *,
    candidate_revision: str,
    evidence_manifest_sha256: str,
    include_gemini: bool = False,
) -> ReviewWorkflow:
    """Create a graph-ready plan without importing an orchestration SDK."""
    if not _hex_digest(candidate_revision, lengths=(40, 64)):
        raise ValueError("candidate revision must be a full hexadecimal revision")
    if not _hex_digest(evidence_manifest_sha256, lengths=(64,)):
        raise ValueError("evidence manifest must be a SHA-256 digest")
    optional = ("gemini_advisory",) if include_gemini else ()
    selected = REQUIRED_REVIEW_STEPS + optional
    return ReviewWorkflow(
        candidate_revision=candidate_revision,
        evidence_manifest_sha256=evidence_manifest_sha256,
        required_steps=REQUIRED_REVIEW_STEPS,
        optional_steps=optional,
        tool_policy={step: STEP_TOOL_POLICY[step] for step in selected},
    )


def adk_graph_manifest(workflow: ReviewWorkflow) -> dict[str, Any]:
    """Return the minimal graph contract for an optional isolated ADK adapter."""
    ordered_steps = workflow.required_steps + workflow.optional_steps
    edges = [
        {"from": ordered_steps[index], "to": ordered_steps[index + 1]}
        for index in range(len(ordered_steps) - 1)
    ]
    return {
        "provider": "google-adk",
        "execution": "disabled_by_default",
        "candidate_revision": workflow.candidate_revision,
        "evidence_manifest_sha256": workflow.evidence_manifest_sha256,
        "nodes": [
            {
                "id": step,
                "allowed_tools": list(workflow.tool_policy[step]),
                "required": step in workflow.required_steps,
            }
            for step in ordered_steps
        ],
        "edges": edges,
        "authority": workflow.authority,
    }


def evaluate_trajectory(
    workflow: ReviewWorkflow,
    events: Iterable[TrajectoryEvent],
) -> TrajectoryEvaluation:
    """Check step identity, revision binding, completion, and actual tool use."""
    recorded = tuple(events)
    violations: list[str] = []
    conforming = 0
    completed_steps: set[str] = set()
    cited_evidence: set[str] = set()

    for index, event in enumerate(recorded):
        event_codes: list[str] = []
        if event.step not in workflow.tool_policy:
            event_codes.append(f"EVENT_{index}:UNKNOWN_STEP")
        if event.candidate_revision != workflow.candidate_revision:
            event_codes.append(f"EVENT_{index}:REVISION_MISMATCH")
        if event.evidence_manifest_sha256 != workflow.evidence_manifest_sha256:
            event_codes.append(f"EVENT_{index}:EVIDENCE_MISMATCH")
        if not event.completed:
            event_codes.append(f"EVENT_{index}:INCOMPLETE")

        allowed_tools = set(workflow.tool_policy.get(event.step, ()))
        unapproved_tools = set(event.tools_used) - allowed_tools
        if unapproved_tools:
            event_codes.append(f"EVENT_{index}:UNAPPROVED_TOOL")

        if event.step == "gemini_advisory" and event.tools_used:
            event_codes.append(f"EVENT_{index}:GEMINI_TOOL_USE")

        if event_codes:
            violations.extend(event_codes)
        else:
            conforming += 1
            completed_steps.add(event.step)
            cited_evidence.update(event.cited_evidence_ids)

    missing = tuple(step for step in workflow.required_steps if step not in completed_steps)
    if missing:
        violations.append("REQUIRED_STEPS_MISSING")
    event_count = len(recorded)
    conformance = conforming / event_count if event_count else 0.0
    unique_violations = tuple(dict.fromkeys(violations))
    return TrajectoryEvaluation(
        passed=not unique_violations,
        violations=unique_violations,
        completed_required_steps=tuple(
            step for step in workflow.required_steps if step in completed_steps
        ),
        missing_required_steps=missing,
        conforming_event_count=conforming,
        event_count=event_count,
        trajectory_conformance=conformance,
        cited_evidence_count=len(cited_evidence),
    )


def combine_review_disposition(
    decision: PretrainingDecision,
    *,
    trajectory: TrajectoryEvaluation | None = None,
    advisory: AdvisoryReview | None = None,
) -> ReviewDisposition:
    """Apply optional review results without granting new permission."""
    blockers = list(decision.blockers)
    action = "RETAIN_DETERMINISTIC_STATUS"
    advisory_status = "NOT_RUN"

    if trajectory is not None and not trajectory.passed:
        blockers.extend(trajectory.violations)
        action = "HOLD"

    if advisory is not None:
        advisory_status = advisory.decision
        if advisory.decision in {"HOLD", "ESCALATE"}:
            blockers.extend(advisory.risk_codes or ("ADVISORY_REVIEW_REQUIRED",))
            action = advisory.decision

    unique_blockers = tuple(dict.fromkeys(blockers))
    training_permitted = decision.training_permitted and not unique_blockers
    if not training_permitted and action == "RETAIN_DETERMINISTIC_STATUS":
        action = decision.permitted_next_action

    return ReviewDisposition(
        deterministic_status=decision.status.value,
        advisory_status=advisory_status,
        action=action,
        training_permitted=training_permitted,
        blockers=unique_blockers,
    )


def _hex_digest(value: str, *, lengths: tuple[int, ...]) -> bool:
    return len(value) in lengths and all(character in "0123456789abcdef" for character in value)
