from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, status

from hydroshield.case_engine import evaluate_case, scope_is_approved

from ..pilot_metrics import build_pilot_metrics
from ..schemas import (
    BoundPilotMetricsResponse,
    CaseEvaluateRequest,
    CaseEvaluateResponse,
    PilotMetricsRequest,
    PilotMetricsResponse,
)
from ..services import Services
from .guards import Guards


def register(app: FastAPI, services: Services, guards: Guards) -> None:
    @app.post(
        "/v1/cases/evaluate",
        response_model=CaseEvaluateResponse,
        dependencies=[
            Depends(guards.require_permission("case:evaluate")),
            Depends(guards.require_service_ready),
        ],
    )
    @app.post(
        "/cases/evaluate",
        response_model=CaseEvaluateResponse,
        dependencies=[Depends(guards.require_token), Depends(guards.require_service_ready)],
    )
    async def evaluate_case_request(
        request: CaseEvaluateRequest,
    ) -> CaseEvaluateResponse:
        if not scope_is_approved(
            services.release.approved_scopes,
            jurisdiction=request.jurisdiction,
            basin_id=request.basin_id,
            station_id=request.station_id,
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Case scope is not approved by the active release",
            )
        records = [record.model_dump(mode="json") for record in request.records]
        case = evaluate_case(
            case_id=request.case_id,
            case_kind=request.case_kind,
            basin_id=request.basin_id,
            jurisdiction=request.jurisdiction,
            station_id=request.station_id,
            case_time_utc=request.case_time_utc.isoformat(),
            records=records,
            rules=services.release.rules,
            policies=services.release.policies,
            window_minutes=request.window_minutes,
        )
        return CaseEvaluateResponse(
            status=case["status"],
            release_id=str(services.release.release_id),
            case=case,
        )

    @app.post(
        "/v1/metrics/pilot/evaluate",
        response_model=PilotMetricsResponse | BoundPilotMetricsResponse,
        dependencies=[Depends(guards.require_permission("metrics:evaluate"))],
    )
    @app.post(
        "/metrics/pilot/evaluate",
        response_model=PilotMetricsResponse | BoundPilotMetricsResponse,
        dependencies=[Depends(guards.require_token)],
    )
    async def evaluate_pilot_metrics(
        request: PilotMetricsRequest,
    ) -> PilotMetricsResponse | BoundPilotMetricsResponse:
        """Evaluate frozen pilot outcomes without persisting operational data."""
        try:
            return build_pilot_metrics(request)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
