from __future__ import annotations

from typing import Any, Protocol

from ..schemas import AnalyzeResponse, EvidenceMatch, OperatorAlertCard, VisionResult


class AlertSynthesizer(Protocol):
    async def synthesize(
        self,
        telemetry: dict[str, Any],
        sop_chunks: list[EvidenceMatch],
        visual_matches: list[EvidenceMatch],
    ) -> OperatorAlertCard: ...


def _review(
    reason: str,
    vision: VisionResult,
    sop_chunks: list[EvidenceMatch],
    visual_matches: list[EvidenceMatch],
) -> AnalyzeResponse:
    return AnalyzeResponse(
        status="NEEDS_HUMAN_REVIEW",
        reason=reason,
        vision=vision,
        sop_evidence=sop_chunks,
        nearest_visual_precedents=visual_matches,
    )


async def run_audit_gate(
    telemetry: dict[str, Any],
    vision: VisionResult,
    sop_chunks: list[EvidenceMatch],
    visual_matches: list[EvidenceMatch],
    synthesizer: AlertSynthesizer,
    tau_rag: float = 0.62,
    tau_ood: float = 0.45,
) -> AnalyzeResponse:
    """Allow synthesis only for unambiguous vision and scoped evidence."""
    basin_id = str(telemetry.get("basin_id", ""))
    jurisdiction = str(telemetry.get("jurisdiction", ""))
    all_matches = [*sop_chunks, *visual_matches]
    if not basin_id or not jurisdiction or any(
        match.basin_id != basin_id or match.jurisdiction != jurisdiction
        for match in all_matches
    ):
        return _review(
            "Evidence scope does not match the requested basin and jurisdiction",
            vision,
            [],
            [],
        )

    if vision.confidence is not None and vision.confidence.conformal_status == "uncalibrated":
        return _review(
            "Camera confidence has no validated calibration for this release",
            vision,
            sop_chunks,
            visual_matches,
        )

    if len(vision.conformal_set) != 1:
        return _review(
            f"Ambiguous conformal set: {vision.conformal_set}",
            vision,
            sop_chunks,
            visual_matches,
        )

    if not visual_matches:
        return _review(
            "No basin-scoped visual precedent is available for OOD verification",
            vision,
            sop_chunks,
            visual_matches,
        )

    if visual_matches[0].score < tau_ood:
        return _review(
            f"Visual evidence score {visual_matches[0].score:.3f} is below {tau_ood:.3f}",
            vision,
            sop_chunks,
            visual_matches,
        )

    top_sop_score = sop_chunks[0].score if sop_chunks else 0.0
    if top_sop_score < tau_rag:
        return _review(
            f"SOP evidence score {top_sop_score:.3f} is below {tau_rag:.3f}",
            vision,
            sop_chunks,
            visual_matches,
        )

    try:
        card = await synthesizer.synthesize(telemetry, sop_chunks, visual_matches)
    except Exception:
        return _review(
            "Local synthesis unavailable or invalid; no alert was fabricated",
            vision,
            sop_chunks,
            visual_matches,
        )

    allowed_sop_ids = {match.id for match in sop_chunks}
    if not set(card.cited_sop_ids).issubset(allowed_sop_ids):
        return _review(
            "Synthesizer returned a citation outside the retrieved SOP evidence",
            vision,
            sop_chunks,
            visual_matches,
        )

    allowed_actions = {
        str(action)
        for match in sop_chunks
        for action in match.payload.get("allowed_actions", [])
    }
    if not set(card.recommended_actions).issubset(allowed_actions):
        return _review(
            "Synthesizer returned an action outside the retrieved SOP evidence",
            vision,
            sop_chunks,
            visual_matches,
        )

    return AnalyzeResponse(
        status="VERIFIED_ALERT",
        vision=vision,
        sop_evidence=sop_chunks,
        nearest_visual_precedents=visual_matches,
        alert_card=card,
    )
