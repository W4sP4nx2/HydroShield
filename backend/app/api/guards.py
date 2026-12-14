from __future__ import annotations

from dataclasses import dataclass

from fastapi import Header, HTTPException, status
from starlette.concurrency import run_in_threadpool

from hydroshield.vision_capture import VisionCaptureIndex

from ..audit import AuditLedger
from ..auth import AuthorizationError, Principal
from ..services import Services


@dataclass(frozen=True, slots=True)
class Guards:
    services: Services

    def require_token(self, authorization: str | None = Header(default=None)) -> None:
        try:
            self.services.authorizer.authorize(authorization, "system:read")
        except AuthorizationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    def require_write_token(self, authorization: str | None = Header(default=None)) -> None:
        try:
            self.services.authorizer.authorize(authorization, "evidence:ingest")
        except AuthorizationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    def require_permission(self, permission: str):
        def dependency(
            authorization: str | None = Header(default=None),
        ) -> Principal:
            try:
                return self.services.authorizer.authorize(authorization, permission)
            except AuthorizationError as exc:
                raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

        return dependency

    def require_audit(self) -> AuditLedger:
        if self.services.audit is None or not self.services.audit.enabled:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Governed writes require HYDROSHIELD_APPROVAL_HMAC_KEY",
            )
        return self.services.audit

    def require_service_ready(self) -> None:
        if not self.services.release.ready:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "code": "SERVICE_NOT_READY",
                    "blockers": list(self.services.release.blockers),
                },
            )

    def require_released_basin(self, basin_id: str, jurisdiction: str, detail: str) -> None:
        if not any(
            scope.get("jurisdiction") == jurisdiction and scope.get("basin_id") == basin_id
            for scope in self.services.release.approved_scopes
        ):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)

    def require_vision_capture_index(self) -> VisionCaptureIndex:
        index = self.services.release.vision_capture_index
        if index is None:
            raise HTTPException(503, detail={"code": "VISION_CAPTURE_INDEX_MISSING"})
        return index

    def require_vision_release_ready(self) -> None:
        if blockers := self.services.release.vision_blockers:
            raise HTTPException(503, detail={"code": blockers[0]})

    async def require_vision_runtime_ready(self) -> None:
        self.require_vision_release_ready()
        self.require_vision_capture_index()
        try:
            await run_in_threadpool(self.services.segmenter.ensure_ready)
        except (OSError, ValueError, ImportError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"code": "VISION_RUNTIME_NOT_READY"},
            ) from exc
