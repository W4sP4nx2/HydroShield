"""Loopback A2A routing handoffs with a separate synthetic human approval gate."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
import os
import secrets

from hydroshield import cluster
from tempfile import NamedTemporaryFile
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.exceptions import RequestValidationError

from hydroshield.agent_card import checked_card
from hydroshield.roles import Permission

from .app.a2a import _problem as a2a_problem
from .app.audit import ApprovalInvalid, AuditConflict, AuditLedger
from .app.auth import Principal, Role
from .pilot_dashboard import pilot_scenarios
from .role_routes import require
from .routing_review import (
    ApproveRoutingAudit,
    RecordRoutingAudit,
    RoutingFinding,
    RoutingTask,
    SendRoutingMessage,
    SendRoutingResponse,
    routing_evidence,
    routing_finding,
    routing_proposal,
    routing_task,
)

ROUTING_ROOT = "/demo/routing-review"
A2A_ROOT = f"{ROUTING_ROOT}/a2a"
A2A_TYPE = "application/a2a+json"
A2A_VERSION = "1.0"
ROUTING_REVIEWER = Principal("demo-routing-reviewer", frozenset({Role.ANALYST}))
DUTY_SUPERVISOR = Principal("demo-duty-supervisor", frozenset({Role.APPROVER}))
AUDIT_RECORDER = Principal("demo-audit-recorder", frozenset({Role.RECORDER}))


class A2AResponse(JSONResponse):
    media_type = A2A_TYPE


def demo_signing_key(path: Path) -> bytes:
    if cluster.enabled():
        return os.environ["HYDROSHIELD_ROUTING_KEY"].encode()
    if not path.exists():
        with NamedTemporaryFile(dir=path.parent, delete=False) as saved:
            saved.write(secrets.token_bytes(32))
            staged = Path(saved.name)
        try:
            path.hardlink_to(staged)
        except FileExistsError:
            pass
        finally:
            staged.unlink()
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
        raise ValueError("routing demo signing key must be a private regular file")
    key = path.read_bytes()
    if len(key) != 32:
        raise ValueError("routing demo signing key must be 32 bytes")
    return key


class RoutingContractRoute(APIRoute):
    """Scope protocol handling to the routing task methods, leaving approval routes separate."""

    def get_route_handler(self):
        endpoint = super().get_route_handler()
        if self.response_class is not A2AResponse:
            return endpoint

        async def handle(request: Request):
            if request.headers.getlist("a2a-version") != [A2A_VERSION]:
                response = a2a_problem(
                    400, "FAILED_PRECONDITION", "Use A2A-Version: 1.0", reason="VERSION_NOT_SUPPORTED"
                )
            else:
                try:
                    response = await endpoint(request)
                except RequestValidationError:
                    response = a2a_problem(422, "INVALID_ARGUMENT", "Invalid routing request")
                except HTTPException as e:
                    code = {401: "UNAUTHENTICATED", 403: "PERMISSION_DENIED", 404: "NOT_FOUND", 409: "ABORTED"}.get(
                        e.status_code, "INVALID_ARGUMENT"
                    )
                    response = a2a_problem(e.status_code, code, "Routing request rejected")
            response.headers["Cache-Control"] = "no-store"
            response.headers["A2A-Version"] = A2A_VERSION
            return response

        return handle


def routing_router(
    state_path: Path,
    fixture_path: Path,
    session_cookie: str,
    browser_run: Callable[[Request], str],
    confirmed_run: Callable[[Request], str],
) -> APIRouter:
    router = APIRouter(prefix=ROUTING_ROOT, route_class=RoutingContractRoute)
    cohort = pilot_scenarios(fixture_path)["matched"]
    cases = routing_evidence(cohort["case_drilldown"]["cases"])
    ledger = AuditLedger(
        state_path.with_suffix(".routing.sqlite3"),
        demo_signing_key(state_path.with_suffix(".routing-key")),
    )

    def case_finding(case_id: str) -> RoutingFinding:
        reference = cases.get(case_id)
        if reference is None:
            raise HTTPException(404, "Case is outside the matched routing adjudication.")
        return routing_finding(*reference)

    def review_for(case_id: str, run_id: str) -> tuple[RoutingTask, dict | None]:
        task = routing_task(run_id, case_finding(case_id))
        return task, ledger.get_review(task.id)

    def current_proposal(case_id: str, run_id: str, digest: str) -> dict:
        _, review = review_for(case_id, run_id)
        if review is None:
            raise HTTPException(409, "Send the A2A handoff before reviewing an audit proposal.")
        if review["proposal_sha256"] != digest:
            raise HTTPException(409, "The proposal digest no longer matches this review.")
        return review

    @router.get("/a2a/.well-known/agent-card.json", include_in_schema=False)
    def agent_card(request: Request, response: Response) -> dict:
        response.headers["Cache-Control"] = "no-store"
        return checked_card({
            "name": "HydroShield synthetic routing reviewer",
            "description": "Reviews fixture routing misses and returns an evidence note proposal.",
            "supportedInterfaces": [
                {
                    "url": str(request.base_url).rstrip("/") + A2A_ROOT,
                    "protocolBinding": "HTTP+JSON",
                    "protocolVersion": A2A_VERSION,
                }
            ],
            "version": "1.0.0",
            "capabilities": {},
            "defaultInputModes": ["application/json"],
            "defaultOutputModes": ["application/json"],
            "skills": [
                {
                    "id": "reconcile-missed-route",
                    "name": "Reconcile a missed route",
                    "description": "Examine a revision-bound synthetic case and propose a review note.",
                    "tags": ["synthetic", "routing-review"],
                }
            ],
            "securitySchemes": {
                "demoSession": {
                    "apiKeySecurityScheme": {
                        "location": "cookie",
                        "name": session_cookie,
                    }
                }
            },
            "securityRequirements": [{"schemes": {"demoSession": {"list": []}}}],
        })

    @router.post(
        "/a2a/message:send",
        response_model=SendRoutingResponse,
        response_class=A2AResponse,
    )
    def send_message(payload: SendRoutingMessage, request: Request) -> SendRoutingResponse | JSONResponse:
        run = confirmed_run(request)
        config = payload.configuration
        if config.push_notification is not None:
            return a2a_problem(
                400,
                "FAILED_PRECONDITION",
                "Push notifications are unavailable",
                reason="PUSH_NOTIFICATION_NOT_SUPPORTED",
            )
        part = payload.message.parts[0]
        if part.media_type not in {None, "application/json"} or (
            config.accepted_output_modes and "application/json" not in config.accepted_output_modes
        ):
            return a2a_problem(
                400,
                "INVALID_ARGUMENT",
                "Send and accept application/json",
                reason="CONTENT_TYPE_NOT_SUPPORTED",
            )
        # The finding is complete when its task is created, with no message history.
        received = part.data
        finding = case_finding(received.case_id)
        if received != finding.ticket:
            raise HTTPException(409, "Case evidence or matched cohort digest has changed.")
        task = routing_task(run, finding)
        try:
            ledger.create_review(
                review_id=task.id,
                principal=ROUTING_REVIEWER,
                release_id=received.matched_cohort_sha256,
                jurisdiction="SYNTHETIC",
                basin_id="fixture-intake",
                summary=finding.summary,
                proposed_record=routing_proposal(finding).model_dump(mode="json"),
            )
        except AuditConflict as error:
            raise HTTPException(409, str(error)) from error
        return SendRoutingResponse(task=task)

    @router.get(
        "/a2a/tasks/{task_id}",
        response_model=RoutingTask,
        response_class=A2AResponse,
    )
    def get_task(task_id: UUID, request: Request) -> RoutingTask | JSONResponse:
        run = browser_run(request)
        for case_id in cases:
            task = routing_task(run, case_finding(case_id))
            if task.id == str(task_id) and ledger.get_review(task.id) is not None:
                return task
        return a2a_problem(
            404,
            "NOT_FOUND",
            "Routing task was not found for this browser session.",
            reason="TASK_NOT_FOUND",
        )

    @router.get("/cases/{case_id}")
    def case_status(case_id: str, request: Request, response: Response) -> dict:
        response.headers["Cache-Control"] = "no-store"
        task, review = review_for(case_id, browser_run(request))
        if review is None:
            return {"state": "NOT_SENT"}
        approval = review["approval"]
        record = review["record"]
        if record is not None:
            state = "AUDIT_RECORDED"
        elif approval and datetime.fromisoformat(approval["expires_at_utc"]) > datetime.now(UTC):
            state = "APPROVED"
        else:
            state = "AWAITING_HUMAN_APPROVAL"
        return {
            "state": state,
            "task": task.model_dump(mode="json", by_alias=True),
            "proposal_sha256": review["proposal_sha256"],
            "proposed_record": review["proposed_record"],
            "approval": approval,
            "audit_record": record,
        }

    @router.post("/cases/{case_id}/approve")
    def approve(case_id: str, payload: ApproveRoutingAudit, request: Request) -> dict:
        review = current_proposal(case_id, confirmed_run(request), payload.proposal_sha256)
        require(request, Permission.APPROVE)
        try:
            result = ledger.approve(
                review["review_id"],
                DUTY_SUPERVISOR,
                expires_in_seconds=900,
            )
        except (AuditConflict, ApprovalInvalid) as error:
            raise HTTPException(409, str(error)) from error
        return {
            "receipt_id": result["receipt_id"],
            "approved_by": DUTY_SUPERVISOR.principal_id,
        }

    @router.post("/cases/{case_id}/commit")
    def commit(case_id: str, payload: RecordRoutingAudit, request: Request) -> dict:
        review = current_proposal(case_id, confirmed_run(request), payload.proposal_sha256)
        if review["record"] is not None:
            return review["record"]
        try:
            return ledger.commit_registered_approval(
                review_id=review["review_id"],
                principal=AUDIT_RECORDER,
            )
        except (AuditConflict, ApprovalInvalid) as error:
            raise HTTPException(409, str(error)) from error

    return router
