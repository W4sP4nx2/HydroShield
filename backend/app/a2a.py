"""Bounded, read-only A2A discovery and direct messages for the local Edge API."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from hydroshield.agent_card import checked_card
from hydroshield.public_indicator_receipt import read_public_snapshot
from hydroshield.shared_receipt import SUMMARY_SHA256, shared_payload

from .auth import AuthorizationError, RoleAuthorizer

AGENT_CARD_PATH = "/.well-known/agent-card.json"
A2A_BASE_PATH = "/a2a/v1"
A2A_MEDIA_TYPE = "application/a2a+json"
PROTOCOL_VERSION = "1.0"
MAX_MESSAGE_BYTES = 8192
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
CARD_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}

SKILLS = (
    {
        "id": "vision-readiness",
        "name": "Vision release readiness",
        "description": "Report the current model release gate, feature status and blockers.",
        "tags": ["vision", "release", "read-only"],
        "examples": ["vision-readiness"],
    },
    {
        "id": "public-satellite-context",
        "name": "Historical satellite research context",
        "description": (
            "Read the configured hash-pinned public evidence receipt with its observation "
            "window, missing evidence, claim limits and next review decision."
        ),
        "tags": ["satellite", "research", "read-only"],
        "examples": ["public-satellite-context"],
    },
)
INDICATOR_SKILL = {
    "id": "public-indicators",
    "name": "Public research indicators",
    "description": (
        "Read the pinned historical rainfall, water quality and flood study results, "
        "including the research-only formatter audit and local review decision."
    ),
    "tags": ["indicators", "research", "read-only"],
    "examples": ["public-indicators"],
}


SHARED_SKILL = {
    "id": "shared-review",
    "name": "One daily review across two forecasts",
    "description": (
        "Compare historical turbidity signals with a shared review allowance, "
        "delivery delays and monthly workload matching. Research only."
    ),
    "examples": ["shared-review"],
}


def _revision_tags(packet: dict, digest: str) -> tuple[str, ...]:
    return (
        f"schema_version:{packet['schema_version']}",
        f"evidence_sha256:{packet['evidence_sha256']}",
        f"receipt_sha256:{digest}",
    )


@dataclass(frozen=True, slots=True)
class IndicatorBinding:
    """Bind discovery and all message reads to the same approved startup bytes."""

    path: Path
    revision: tuple[str, ...]
    summary_path: Path | None = None
    summary_revision: str | None = None

    @classmethod
    def at_startup(cls, path: Path | None, summary: Path | None = None) -> IndicatorBinding | None:
        if path is None:
            return None
        path = path.absolute()
        summary = summary.absolute() if summary is not None else None
        try:
            packet, digest = read_public_snapshot(path)
            revision = _revision_tags(packet, digest)
        except (OSError, ValueError):
            # No valid startup revision. A later file cannot choose one for this process.
            return cls(path, (), summary)
        summary_revision = None
        if summary is not None and packet["schema_version"] == 5:
            try:
                result = shared_payload(summary, packet)
                if result["summary_sha256"] == SUMMARY_SHA256:
                    summary_revision = SUMMARY_SHA256
            except (OSError, ValueError):
                # An invalid supplement must not disable an independently valid parent.
                pass
        return cls(path, revision, summary, summary_revision)

    def skill(self) -> dict:
        return {
            **INDICATOR_SKILL,
            "tags": [*INDICATOR_SKILL["tags"], *(self.revision or ("receipt_unavailable",))],
        }

    def shared_skill(self) -> dict:
        tag = f"summary_sha256:{self.summary_revision}" if self.summary_revision else "summary_unavailable"
        return {**SHARED_SKILL, "tags": ["research", "read-only", tag]}

    def read_shared(self) -> dict:
        if self.summary_path is None or not self.summary_revision:
            raise ValueError("Shared review unavailable at startup")
        result = shared_payload(self.summary_path, self.read())
        if result["summary_sha256"] != self.summary_revision:
            raise ValueError("Shared review changed since startup")
        return result

    def read(self) -> dict:
        if not self.revision:
            raise ValueError("No approved indicator snapshot at startup")
        packet, digest = read_public_snapshot(self.path)
        if _revision_tags(packet, digest) != self.revision:
            raise ValueError("Indicator snapshot changed since startup")
        return packet


# Every optional A2A 1.0 field is listed below, so a standard client passes and any other field is refused.
class MessagePart(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    text: str | None = Field(default=None, min_length=1, max_length=128)
    raw: str | None = None
    url: str | None = None
    data: Any = None
    mediaType: str | None = None
    filename: str | None = None
    metadata: dict[str, Any] | None = None


class UserMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    role: Literal["ROLE_USER"]
    messageId: str = Field(min_length=1, max_length=128, pattern=r"\S")
    parts: list[MessagePart] = Field(min_length=1, max_length=1)
    taskId: str | None = None
    contextId: str | None = None
    referenceTaskIds: list[str] = Field(default_factory=list)
    extensions: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] | None = None


class SendConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    acceptedOutputModes: list[str] = Field(default_factory=list)
    taskPushNotificationConfig: dict[str, Any] | None = None
    historyLength: int | None = Field(default=None, ge=0)
    returnImmediately: bool = False


class SendMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    message: UserMessage
    configuration: SendConfiguration = Field(default_factory=SendConfiguration)
    tenant: str | None = None
    metadata: dict[str, Any] | None = None


def _problem(
    status_code: int,
    status: str,
    message: str,
    *,
    reason: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    error: dict[str, Any] = {"code": status_code, "status": status, "message": message}
    if reason:
        error["details"] = [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": reason,
                "domain": "a2a-protocol.org",
            }
        ]
    return JSONResponse(
        {"error": error}, status_code, headers=headers, media_type=A2A_MEDIA_TYPE
    )


def _local_origin(request: Request) -> str | None:
    """Construct discovery links only from the supported local origin."""
    try:
        base = urlsplit(str(request.base_url))
        is_local = (
            base.scheme in {"http", "https"}
            and base.hostname in LOOPBACK_HOSTS
            and base.username is None
            and (request.client is not None and request.client.host in LOOPBACK_HOSTS)
        )
        if not is_local:
            return None
        # Accessing port also rejects malformed client-supplied host values.
        port = f":{base.port}" if base.port is not None else ""
    except ValueError:
        return None
    host = "[::1]" if base.hostname == "::1" else base.hostname
    return f"{base.scheme}://{host}{port}"


def agent_card_response(
    request: Request,
    authorizer: RoleAuthorizer,
    *,
    root_path: str,
    indicator_binding: IndicatorBinding | None = None,
) -> JSONResponse:
    origin = _local_origin(request)
    if origin is None:
        response = _problem(404, "NOT_FOUND", "Agent discovery is restricted to loopback")
        response.headers.update(CARD_HEADERS)
        return response
    card: dict[str, Any] = {
        "name": "HydroShield research evidence",
        "description": (
            "Read-only access to camera release status and pinned historical public "
            "evidence. The satellite skill requires a configured and valid receipt."
        ),
        "version": "1.1.0" if indicator_binding else "1.0.0",
        "supportedInterfaces": [{
            "url": f"{origin}{root_path.rstrip('/')}{A2A_BASE_PATH}",
            "protocolBinding": "HTTP+JSON",
            "protocolVersion": PROTOCOL_VERSION,
        }],
        "capabilities": {
            "streaming": False,
            "pushNotifications": False,
            "extendedAgentCard": False,
        },
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["application/json"],
        "skills": [*SKILLS, indicator_binding.skill()] if indicator_binding else list(SKILLS),
    }
    if indicator_binding and indicator_binding.summary_path is not None:
        card["version"] = "1.2.0"
        card["skills"].append(indicator_binding.shared_skill())
    if authorizer.configured:
        card["securitySchemes"] = {"bearer": {"httpAuthSecurityScheme": {"scheme": "Bearer"}}}
        card["securityRequirements"] = [{"schemes": {"bearer": {"list": []}}}]
    return JSONResponse(checked_card(card), headers=CARD_HEADERS)


def agent_router(
    authorizer: RoleAuthorizer,
    *,
    vision_readiness: Callable[[], Awaitable[dict[str, Any]]],
    satellite_context: Callable[[], Awaitable[BaseModel]],
    indicator_binding: IndicatorBinding | None = None,
) -> APIRouter:
    router = APIRouter(tags=["Agent contracts"])

    @router.get(AGENT_CARD_PATH)
    async def discover(request: Request) -> JSONResponse:
        return agent_card_response(
            request, authorizer, root_path=request.scope.get("root_path", ""),
            indicator_binding=indicator_binding,
        )

    def invocation_error(request: Request) -> JSONResponse | None:
        if _local_origin(request) is None:
            return _problem(404, "NOT_FOUND", "Agent invocation is restricted to loopback")
        try:
            authorizer.authorize(request.headers.get("Authorization"), "system:read")
        except AuthorizationError as exc:
            return _problem(
                exc.status_code,
                "UNAUTHENTICATED" if exc.status_code == 401 else "PERMISSION_DENIED",
                exc.detail,
                headers={"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None,
            )

        version = request.headers.get("A2A-Version", request.query_params.get("A2A-Version", ""))
        if version != PROTOCOL_VERSION:
            return _problem(
                400, "FAILED_PRECONDITION", "Use A2A-Version: 1.0",
                reason="VERSION_NOT_SUPPORTED",
            )
        return None

    @router.post(f"{A2A_BASE_PATH}/message:stream")
    @router.post(f"{A2A_BASE_PATH}/tasks/{{task_id}}:subscribe")
    @router.get(f"{A2A_BASE_PATH}/extendedAgentCard")
    async def unsupported_operation(request: Request) -> JSONResponse:
        if rejection := invocation_error(request):
            return rejection
        return _problem(
            400, "FAILED_PRECONDITION", "Streaming and extended cards are unavailable",
            reason="UNSUPPORTED_OPERATION",
        )

    @router.post(f"{A2A_BASE_PATH}/tasks/{{task_id}}/pushNotificationConfigs")
    @router.get(f"{A2A_BASE_PATH}/tasks/{{task_id}}/pushNotificationConfigs")
    @router.get(f"{A2A_BASE_PATH}/tasks/{{task_id}}/pushNotificationConfigs/{{config_id}}")
    @router.delete(f"{A2A_BASE_PATH}/tasks/{{task_id}}/pushNotificationConfigs/{{config_id}}")
    async def unsupported_push_notification(request: Request) -> JSONResponse:
        if rejection := invocation_error(request):
            return rejection
        return _problem(
            400, "FAILED_PRECONDITION", "Push notifications are unavailable",
            reason="PUSH_NOTIFICATION_NOT_SUPPORTED",
        )

    @router.post(f"{A2A_BASE_PATH}/message:send")
    async def send_message(request: Request) -> JSONResponse:
        if rejection := invocation_error(request):
            return rejection
        media_type = request.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if media_type not in {A2A_MEDIA_TYPE, "application/json"}:
            return _problem(415, "INVALID_ARGUMENT", f"Expected {A2A_MEDIA_TYPE}")

        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_MESSAGE_BYTES:
                return _problem(413, "RESOURCE_EXHAUSTED", "Message exceeds 8192 bytes")
            body.extend(chunk)
        try:
            envelope = SendMessageRequest.model_validate_json(body)
        except ValidationError:
            return _problem(
                400, "INVALID_ARGUMENT", "Expected one ROLE_USER message with a single part"
            )

        message = envelope.message
        if message.taskId or message.referenceTaskIds:
            return _problem(404, "NOT_FOUND", "No task exists", reason="TASK_NOT_FOUND")
        if message.contextId or envelope.tenant:
            return _problem(
                400, "FAILED_PRECONDITION", "Each message starts a new local request",
                reason="UNSUPPORTED_OPERATION",
            )
        config = envelope.configuration
        if config.taskPushNotificationConfig is not None:
            return _problem(
                400, "FAILED_PRECONDITION", "Push notifications are unavailable",
                reason="PUSH_NOTIFICATION_NOT_SUPPORTED",
            )
        part = message.parts[0]
        if (
            part.text is None
            or {"raw", "url", "data"}.intersection(part.model_fields_set)
            or part.mediaType not in {None, "text/plain"}
            or (config.acceptedOutputModes and "application/json" not in config.acceptedOutputModes)
        ):
            return _problem(
                400, "INVALID_ARGUMENT", "Send text/plain and accept application/json",
                reason="CONTENT_TYPE_NOT_SUPPORTED",
            )

        skill = part.text.strip()
        if skill == "vision-readiness":
            data = await vision_readiness()
        elif skill == "public-satellite-context":
            try:
                data = (await satellite_context()).model_dump(mode="json")
            except HTTPException as exc:
                return _problem(exc.status_code, "UNAVAILABLE", str(exc.detail))
        elif skill == SHARED_SKILL["id"]:
            if indicator_binding is None or indicator_binding.summary_path is None:
                return _problem(503, "UNAVAILABLE", "Shared review is not configured")
            try:
                data = await run_in_threadpool(indicator_binding.read_shared)
            except (OSError, ValueError):
                return _problem(503, "UNAVAILABLE", "Shared review or its parent study is unavailable or changed")
        elif skill == INDICATOR_SKILL["id"]:
            if indicator_binding is None:
                return _problem(503, "UNAVAILABLE", "Public indicators are not configured")
            try:
                data = await run_in_threadpool(indicator_binding.read)
            except (OSError, ValueError):
                return _problem(503, "UNAVAILABLE", "Public indicator receipt is unavailable, invalid or different from startup")
        else:
            return _problem(400, "INVALID_ARGUMENT", "Use a skill ID from the agent card")

        return JSONResponse(
            {"message": {
                "messageId": uuid4().hex,
                "contextId": uuid4().hex,
                "role": "ROLE_AGENT",
                "parts": [{"data": data, "mediaType": "application/json"}],
            }},
            media_type=A2A_MEDIA_TYPE,
            headers={"A2A-Version": PROTOCOL_VERSION},
        )

    return router
