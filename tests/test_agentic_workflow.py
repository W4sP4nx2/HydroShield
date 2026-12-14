from __future__ import annotations

import pytest

from hydroshield.agentic_review import AdvisoryReview
from hydroshield.agentic_workflow import (
    REQUIRED_REVIEW_STEPS,
    TrajectoryEvent,
    adk_graph_manifest,
    build_review_workflow,
    combine_review_disposition,
    evaluate_trajectory,
)
from hydroshield.pretraining_review import (
    PretrainingDecision,
    PretrainingStatus,
)


REVISION = "a" * 40
MANIFEST = "b" * 64


def _events(*, include_gemini: bool = False) -> tuple[TrajectoryEvent, ...]:
    workflow = build_review_workflow(
        candidate_revision=REVISION,
        evidence_manifest_sha256=MANIFEST,
        include_gemini=include_gemini,
    )
    events = [
        TrajectoryEvent(
            step=step,
            candidate_revision=REVISION,
            evidence_manifest_sha256=MANIFEST,
            tools_used=(workflow.tool_policy[step][-1],),
            cited_evidence_ids=(f"receipt:{step}",),
        )
        for step in REQUIRED_REVIEW_STEPS
    ]
    if include_gemini:
        events.append(
            TrajectoryEvent(
                step="gemini_advisory",
                candidate_revision=REVISION,
                evidence_manifest_sha256=MANIFEST,
                tools_used=(),
                cited_evidence_ids=("deterministic_gate",),
            )
        )
    return tuple(events)


def _approved_decision() -> PretrainingDecision:
    return PretrainingDecision(
        status=PretrainingStatus.APPROVED_TO_TRAIN,
        candidate_revision=REVISION,
        evidence_class="production_evidence",
        training_permitted=True,
        permitted_next_action="RUN_BOUND_TRAINING_JOB",
        blockers=(),
        findings=(),
    )


def test_adk_manifest_is_disabled_and_has_no_gemini_tools() -> None:
    workflow = build_review_workflow(
        candidate_revision=REVISION,
        evidence_manifest_sha256=MANIFEST,
        include_gemini=True,
    )
    manifest = adk_graph_manifest(workflow)
    assert manifest["execution"] == "disabled_by_default"
    gemini = next(node for node in manifest["nodes"] if node["id"] == "gemini_advisory")
    assert gemini["allowed_tools"] == []
    with pytest.raises(TypeError):
        workflow.tool_policy["gemini_advisory"] = ("start_training",)  # type: ignore[index]


def test_valid_trajectory_passes_with_revision_binding() -> None:
    workflow = build_review_workflow(
        candidate_revision=REVISION,
        evidence_manifest_sha256=MANIFEST,
        include_gemini=True,
    )
    result = evaluate_trajectory(workflow, _events(include_gemini=True))
    assert result.passed is True
    assert result.missing_required_steps == ()
    assert result.trajectory_conformance == 1.0


def test_trajectory_rejects_stale_revision_and_unapproved_tool() -> None:
    workflow = build_review_workflow(
        candidate_revision=REVISION,
        evidence_manifest_sha256=MANIFEST,
    )
    events = list(_events())
    events[0] = TrajectoryEvent(
        step="source_control_reviewer",
        candidate_revision="c" * 40,
        evidence_manifest_sha256=MANIFEST,
        tools_used=("start_training",),
        cited_evidence_ids=(),
    )
    result = evaluate_trajectory(workflow, events)
    assert result.passed is False
    assert "EVENT_0:REVISION_MISMATCH" in result.violations
    assert "EVENT_0:UNAPPROVED_TOOL" in result.violations


def test_gemini_hold_can_remove_but_never_create_permission() -> None:
    workflow = build_review_workflow(
        candidate_revision=REVISION,
        evidence_manifest_sha256=MANIFEST,
        include_gemini=True,
    )
    trajectory = evaluate_trajectory(workflow, _events(include_gemini=True))
    advisory = AdvisoryReview(
        decision="HOLD",
        risk_codes=("CONTRADICTORY_RECEIPT",),
        evidence_citations=("deterministic_gate",),
        limitations=("Aggregate evidence only",),
        summary="A contradiction needs human review.",
    )
    disposition = combine_review_disposition(
        _approved_decision(), trajectory=trajectory, advisory=advisory
    )
    assert disposition.action == "HOLD"
    assert disposition.training_permitted is False
    assert disposition.blockers == ("CONTRADICTORY_RECEIPT",)


def test_no_new_blocker_preserves_but_does_not_create_permission() -> None:
    decision = PretrainingDecision(
        status=PretrainingStatus.FIXTURE_PASS,
        candidate_revision=REVISION,
        evidence_class="notebook_fixture",
        training_permitted=False,
        permitted_next_action="REPLACE_FIXTURE_WITH_PRODUCTION_EVIDENCE",
        blockers=(),
        findings=(),
    )
    advisory = AdvisoryReview(
        decision="NO_NEW_BLOCKER",
        risk_codes=(),
        evidence_citations=("deterministic_gate",),
        limitations=("Aggregate evidence only",),
        summary="No new blocker in the supplied receipt.",
    )
    disposition = combine_review_disposition(decision, advisory=advisory)
    assert disposition.training_permitted is False
    assert disposition.action == "REPLACE_FIXTURE_WITH_PRODUCTION_EVIDENCE"
