from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, status
from starlette.concurrency import run_in_threadpool

from hydroshield.research_runs import ResearchRunRegistry
from hydroshield.satellite_receipt import PublicSatelliteReceipt, read_pinned_receipt

from ..a2a import IndicatorBinding, agent_router
from ..schemas import (
    HealthResponse,
)
from ..services import Services
from .guards import Guards


def register(app: FastAPI, services: Services, guards: Guards) -> None:
    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        model_artifact_present = getattr(
            services.segmenter, "model_path", services.settings.model_path
        ).is_file()
        return HealthResponse(
            service_status="READY" if services.release.ready else "NOT_READY",
            analysis_enabled=services.release.ready,
            release_id=services.release.release_id,
            blockers=list(services.release.blockers),
            model_configured=(
                model_artifact_present or bool(getattr(services.segmenter, "loaded", False))
            ),
            model_artifact_present=model_artifact_present,
            qdrant_path=str(services.settings.qdrant_path),
            ollama_model=services.settings.ollama_model,
            ollama_enabled=services.settings.ollama_enabled,
            authorization_configured=services.authorizer.configured,
            governed_writes_enabled=bool(services.audit and services.audit.enabled),
        )

    @app.get(
        "/v1/system/status",
        dependencies=[Depends(guards.require_permission("system:read"))],
    )
    async def system_status() -> dict[str, Any]:
        base = (await health()).model_dump(mode="json")
        index_status = getattr(services.evidence, "index_status", lambda: {})()
        return {**base, "index": index_status}

    @app.get(
        "/v1/research/runs",
        dependencies=[Depends(guards.require_permission("system:read"))],
    )
    async def list_research_runs() -> dict[str, Any]:
        """Expose hash-verified research receipts; never create or mutate runs."""
        registry = ResearchRunRegistry(services.settings.research_run_registry_path)
        try:
            runs = await run_in_threadpool(registry.list)
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Research run registry failed integrity validation",
            ) from exc
        return {"runs": [run.model_dump(mode="json") for run in runs]}

    @app.get(
        "/v1/research/runs/{run_id}",
        dependencies=[Depends(guards.require_permission("system:read"))],
    )
    async def get_research_run(run_id: str) -> dict[str, Any]:
        registry = ResearchRunRegistry(services.settings.research_run_registry_path)
        try:
            receipt = await run_in_threadpool(registry.read, run_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Research run not found") from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Research run receipt failed integrity validation",
            ) from exc
        return receipt.model_dump(mode="json")

    @app.get(
        "/v1/research/satellite-context",
        response_model=PublicSatelliteReceipt,
        dependencies=[Depends(guards.require_permission("system:read"))],
    )
    async def public_satellite_context() -> PublicSatelliteReceipt:
        """Serve a pinned historical research receipt outside the operational release."""
        path = services.settings.public_satellite_receipt_path
        digest = services.settings.public_satellite_receipt_sha256
        if path is None or digest is None:
            raise HTTPException(503, detail="Public satellite context is not configured")
        try:
            return await run_in_threadpool(read_pinned_receipt, path, digest)
        except (OSError, ValueError) as exc:
            raise HTTPException(
                503, detail="Public satellite receipt is unavailable or invalid"
            ) from exc

    @app.get("/v1/vision/readiness")
    async def vision_readiness() -> dict[str, Any]:
        state = await health()
        blockers = list(state.blockers)
        if services.release.ready:
            if not services.release.vision_enabled:
                blockers.append("VISION_FEATURE_DISABLED")
            blockers.extend(services.release.vision_blockers)
            if not services.release.rag_enabled and "RAG_FEATURE_DISABLED" not in blockers:
                blockers.append("RAG_FEATURE_DISABLED")
            if not state.model_configured:
                blockers.append("VISION_MODEL_MISSING")
            if not blockers:
                try:
                    await guards.require_vision_runtime_ready()
                except HTTPException as exc:
                    blockers.append(exc.detail["code"])
        can_analyze = services.release.ready and not blockers
        result = {
            "service_status": "READY" if can_analyze else "NOT_READY",
            "analysis_enabled": can_analyze,
            "release_id": state.release_id,
            "blockers": blockers,
            "model_configured": state.model_configured,
        }
        if can_analyze:
            result["evidence_basis"] = services.release.vision_use
            result["release_manifest_sha256"] = services.release.validation.manifest_sha256
            if not state.model_artifact_present:
                # The warm session still serves the verified bytes. A new process
                # would need the artifact to validate and load the same release.
                result["restart_blockers"] = ["ARTIFACT_MISSING:vision_model"]
        return result

    app.state.indicator_binding = IndicatorBinding.at_startup(
        services.settings.public_indicator_receipt_path,
        services.settings.shared_review_summary_path,
    )
    app.include_router(
        agent_router(
            services.authorizer,
            vision_readiness=vision_readiness,
            satellite_context=public_satellite_context,
            indicator_binding=app.state.indicator_binding,
        )
    )

    @app.get("/ready")
    async def ready() -> dict[str, str]:
        guards.require_service_ready()
        if services.release.vision_enabled:
            await guards.require_vision_runtime_ready()
        return {
            "status": "READY",
            "release_id": str(services.release.release_id),
        }
