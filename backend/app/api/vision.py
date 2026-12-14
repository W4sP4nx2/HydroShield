from __future__ import annotations

import hashlib
from math import isfinite
from os.path import abspath
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..rag.retrieval import review_capture
from ..schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    VisionMetricsResponse,
    VisionResult,
    VisionTargetMetricsResponse,
    resolve_frame_path,
)
from ..services import Services
from ..vision.onnx_segmenter import VisionBusyError
from ..vision.preprocess import SensorDegradedError
from .guards import Guards


def register(app: FastAPI, services: Services, guards: Guards) -> None:
    @app.get(
        "/v1/vision/metrics",
        response_model=VisionMetricsResponse,
        dependencies=[
            Depends(guards.require_permission("case:evaluate")),
            Depends(guards.require_service_ready),
        ],
    )
    async def vision_metrics() -> VisionMetricsResponse:
        validation = services.release.validation
        if (
            not services.release.vision_enabled
            or validation.vision_metrics is None
            or validation.manifest_sha256 is None
        ):
            raise HTTPException(
                status_code=404, detail="Vision metrics are unavailable for this release"
            )
        return VisionMetricsResponse(
            release_id=str(services.release.release_id),
            release_manifest_sha256=validation.manifest_sha256,
            metrics=validation.vision_metrics,
        )

    @app.get(
        "/v1/vision/target-metrics",
        response_model=VisionTargetMetricsResponse,
        dependencies=[
            Depends(guards.require_permission("case:evaluate")),
            Depends(guards.require_service_ready),
        ],
    )
    async def vision_target_metrics() -> VisionTargetMetricsResponse:
        unavailable = "Target vision metrics are unavailable for this release"
        if not services.release.vision_enabled or services.release.vision_use != "target_site":
            raise HTTPException(status_code=404, detail=unavailable)
        await guards.require_vision_runtime_ready()

        validation = services.release.validation
        target = validation.vision_target_validation
        if target is None or validation.manifest_sha256 is None:
            raise HTTPException(status_code=404, detail=unavailable)
        return VisionTargetMetricsResponse(
            release_id=target.release_id,
            release_manifest_sha256=validation.manifest_sha256,
            measurements=target.measurements,
            limits=target.limits,
        )

    @app.post(
        "/v1/vision/analyze",
        response_model=AnalyzeResponse,
        dependencies=[
            Depends(guards.require_permission("case:evaluate")),
            Depends(guards.require_service_ready),
        ],
    )
    @app.post(
        "/analyze",
        response_model=AnalyzeResponse,
        dependencies=[Depends(guards.require_token), Depends(guards.require_service_ready)],
    )
    async def analyze(request: AnalyzeRequest, response: Response) -> AnalyzeResponse:
        response.headers["Deprecation"] = "true"
        if not services.release.vision_enabled:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The active release does not approve optional vision analysis",
            )
        if not services.release.rag_enabled:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The active release does not approve RAG synthesis",
            )
        guards.require_vision_release_ready()
        guards.require_released_basin(
            request.basin_id,
            request.jurisdiction,
            "Vision scope is not approved by the active release",
        )
        index = guards.require_vision_capture_index()
        root = services.settings.data_root.resolve()
        requested = Path(abspath(root / request.frame_path))
        if not requested.is_relative_to(root):
            raise HTTPException(422, detail="frame_path must stay inside HYDROSHIELD_DATA_ROOT")
        capture = index.get(requested.relative_to(root))
        if (
            capture is None
            or (capture.basin_id, capture.jurisdiction) != (request.basin_id, request.jurisdiction)
            or (request.station_id is not None and request.station_id != capture.station_id)
        ):
            raise HTTPException(
                403, detail="Vision capture is not approved for the requested scope"
            )
        if request.case_time_utc < capture.observed_at_utc:
            raise HTTPException(422, detail="Vision capture occurs after the case time")
        try:
            frame_path = resolve_frame_path(str(requested), root)
            if frame_path != requested:
                raise ValueError("frame_path redirects away from the signed capture path")
        except (OSError, RuntimeError, ValueError) as exc:
            raise HTTPException(
                422, detail="The signed vision capture path is unavailable"
            ) from exc

        synthetic = services.release.vision_use == "synthetic_fixture"
        fixture_geometry = (
            (request.reference_line_y_px, request.meters_per_pixel) if synthetic else (None, None)
        )

        def analyze_capture() -> VisionResult:
            try:
                with frame_path.open("rb") as stream:
                    data = stream.read(capture.frame_bytes + 1)
            except OSError as exc:
                raise HTTPException(
                    422, detail="The signed vision capture path is unavailable"
                ) from exc
            if (
                len(data) != capture.frame_bytes
                or hashlib.sha256(data).hexdigest() != capture.frame_sha256
            ):
                raise HTTPException(
                    409, detail="Vision frame differs from its signed capture record"
                )
            vision = services.segmenter.analyze_bytes(data, *fixture_geometry)
            delta = vision.water_level_delta_m
            show_fixture_delta = synthetic and delta is not None and isfinite(delta)
            return vision.model_copy(
                update={
                    "water_level_delta_m": delta if show_fixture_delta else None,
                    "water_level_delta_basis": "synthetic_fixture" if show_fixture_delta else None,
                }
            )

        try:
            vision = await run_in_threadpool(analyze_capture)
        except VisionBusyError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "code": "VISION_INFERENCE_BUSY",
                    "message": "Vision inference is at capacity",
                },
                headers={"Retry-After": "1"},
            ) from exc
        except SensorDegradedError as exc:
            return AnalyzeResponse(
                status="SENSOR_DEGRADED",
                reason=str(exc),
                vision=None,
                capture=capture,
            )
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Vision model is unavailable or incompatible",
            ) from exc

        return await review_capture(services, request, capture, vision)

    @app.exception_handler(RequestValidationError)
    async def vision_request_error(request: Request, error: RequestValidationError) -> Response:
        if request.scope.get("endpoint") is not analyze:
            return await request_validation_exception_handler(request, error)
        # A JSON exponent can decode to infinity. Keep invalid inputs out of
        # the response so a validation failure can still be encoded as JSON.
        details = [
            {key: value for key, value in item.items() if key != "input"} for item in error.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": jsonable_encoder(details)})
