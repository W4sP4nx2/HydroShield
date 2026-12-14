"""Read released policy evidence for search, optional vision and review.

The API checks roles, readiness and released basin before using these functions.
The client may narrow the allowed IDs but can never expand the active set.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.concurrency import run_in_threadpool

from hydroshield.case_engine import active_policy_ids
from hydroshield.vision_capture import VisionCapture

from ..schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    EvidenceMatch,
    EvidenceSearchRequest,
    VisionResult,
)
from .grounding_gate import run_audit_gate

if TYPE_CHECKING:
    from ..services import Services


class RetrievalScopeError(ValueError):
    """The store returned evidence outside the requested, released scope."""


async def scoped_sops(services: Services, request: EvidenceSearchRequest) -> list[EvidenceMatch]:
    allowed = active_policy_ids(
        services.release.policies,
        case_time=request.case_time_utc,
        basin_id=request.basin_id,
        jurisdiction=request.jurisdiction,
    )
    if request.applicable_policy_ids is not None:
        requested = set(request.applicable_policy_ids)
        allowed = [item for item in allowed if item in requested]
    if not allowed:
        return []
    matches = await run_in_threadpool(
        services.evidence.query_sops,
        request.query_text,
        request.basin_id,
        request.jurisdiction,
        request.case_time_utc,
        allowed,
        request.limit,
    )
    if len(matches) > request.limit or any(
        item.id not in allowed
        or item.basin_id != request.basin_id
        or item.jurisdiction != request.jurisdiction
        for item in matches
    ):
        raise RetrievalScopeError("Policy matches failed the released scope check")
    return matches


async def review_capture(
    services: Services, request: AnalyzeRequest, capture: VisionCapture, vision: VisionResult
) -> AnalyzeResponse:
    """Retrieve policy and visual context only after capture integrity and inference pass."""
    telemetry = {
        "station_id": capture.station_id,
        "camera_id": capture.camera_id,
        "basin_id": request.basin_id,
        "jurisdiction": request.jurisdiction,
        "water_fraction": vision.water_fraction,
        "water_probability": vision.water_probability,
        "waterline_y_px": vision.waterline_y_px,
        "conformal_set": vision.conformal_set,
    }
    query_text = f"waterline observation; water fraction {vision.water_fraction:.3f}"
    if vision.waterline_y_px is not None:
        query_text += f"; shoreline row {vision.waterline_y_px:g} px"
    try:
        search = EvidenceSearchRequest(
            query_text=query_text,
            basin_id=request.basin_id,
            jurisdiction=request.jurisdiction,
            case_time_utc=request.case_time_utc,
        )
        sop_chunks = await scoped_sops(services, search)
        visual_matches = await run_in_threadpool(
            services.evidence.query_visual_incidents,
            vision.embedding,
            request.basin_id,
            request.jurisdiction,
        )
    except Exception:
        # Retrieval is an audit boundary. Any store/embedder/model-version
        # failure removes evidence and makes the gate reject synthesis.
        sop_chunks, visual_matches = [], []

    result = await run_audit_gate(
        telemetry=telemetry,
        vision=vision,
        sop_chunks=sop_chunks,
        visual_matches=visual_matches,
        synthesizer=services.synthesizer,
        tau_rag=services.settings.tau_rag,
        tau_ood=services.settings.tau_ood,
    )
    return result.model_copy(update={"capture": capture})
