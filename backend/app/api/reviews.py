from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, status

from ..audit import ApprovalInvalid, AuditConflict
from ..auth import Principal
from ..schemas import (
    ReviewApprovalRequest,
    ReviewApprovalResponse,
    ReviewCommitRequest,
    ReviewCreateRequest,
)
from ..services import Services
from .guards import Guards


def register(app: FastAPI, services: Services, guards: Guards) -> None:
    @app.post(
        "/v1/reviews",
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(guards.require_service_ready)],
    )
    async def create_review(
        request: ReviewCreateRequest,
        principal: Principal = Depends(guards.require_permission("review:create")),
    ) -> dict[str, Any]:
        audit = guards.require_audit()
        scope_allowed = any(
            scope.get("jurisdiction") == request.jurisdiction
            and scope.get("basin_id") == request.basin_id
            for scope in services.release.approved_scopes
        )
        if not scope_allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Review scope is not approved by the active release",
            )
        try:
            return audit.create_review(
                review_id=request.review_id,
                principal=principal,
                release_id=str(services.release.release_id),
                jurisdiction=request.jurisdiction,
                basin_id=request.basin_id,
                summary=request.summary,
                proposed_record=request.proposed_record.model_dump(mode="json"),
            )
        except AuditConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/v1/reviews/{review_id}")
    async def get_review(
        review_id: str,
        _: Principal = Depends(guards.require_permission("review:read")),
    ) -> dict[str, Any]:
        audit = guards.require_audit()
        review = audit.get_review(review_id)
        if review is None:
            raise HTTPException(status_code=404, detail="Review not found")
        return review

    @app.post(
        "/v1/reviews/{review_id}/approve",
        response_model=ReviewApprovalResponse,
    )
    async def approve_review(
        review_id: str,
        request: ReviewApprovalRequest,
        principal: Principal = Depends(guards.require_permission("review:approve")),
    ) -> ReviewApprovalResponse:
        audit = guards.require_audit()
        try:
            result = audit.approve(
                review_id,
                principal,
                expires_in_seconds=request.expires_in_seconds,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Review not found") from exc
        except (AuditConflict, ApprovalInvalid) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return ReviewApprovalResponse(**result)

    @app.post("/v1/reviews/{review_id}/commit")
    async def commit_review(
        review_id: str,
        request: ReviewCommitRequest,
        principal: Principal = Depends(guards.require_permission("review:commit")),
    ) -> dict[str, Any]:
        audit = guards.require_audit()
        try:
            return audit.commit(
                review_id=review_id,
                principal=principal,
                approval_receipt=request.approval_receipt,
                record=request.record.model_dump(mode="json"),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Review not found") from exc
        except (AuditConflict, ApprovalInvalid) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
