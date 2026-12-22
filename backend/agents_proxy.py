"""Forward the dashboard's agent requests to the separate Flask service.

Provider calls stay in that service. A pasted key passes through here and is never kept.
"""

from __future__ import annotations

import os
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi import Path as PathParameter

from hydroshield.sessions import ACCESS

AGENT_COOKIE = "hydroshield_agents"
FORWARDED_COOKIES = (AGENT_COOKIE, ACCESS)  # The refresh cookie stays with the dashboard.
MAX_BODY = 8192
TraceId = Annotated[str, PathParameter(pattern=r"^[0-9a-f]{32}$")]
Agent = Literal["evidence", "vision", "satellite", "triage", "challenger", "review"]


def agents_url() -> str | None:
    """Return the configured service address. Only a loopback address is accepted."""
    url = os.getenv("HYDROSHIELD_AGENTS_URL", "").rstrip("/")
    if not url:
        return None
    parts = urlsplit(url)
    if parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "localhost"} or parts.path:
        raise ValueError("HYDROSHIELD_AGENTS_URL must be a loopback http address.")
    return url


def agents_router(base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> APIRouter:
    router = APIRouter(prefix="/agents", include_in_schema=False)

    async def forward(request: Request, path: str) -> Response:
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BODY:
                raise HTTPException(413, "The request is too large.")
        # The original Host lets the service repeat its own same-origin check.
        headers = {name: request.headers[name] for name in (
            "host", "origin", "content-type", "a2a-version", "x-ai-key", "x-openrouter-key")
                   if name in request.headers}
        if os.getenv("HYDROSHIELD_CLUSTER") == "1":
            headers["x-hs-proxy"] = os.environ["HYDROSHIELD_PROXY_KEY"]
            headers["x-request-id"] = request.state.trace
        if sent := [f"{name}={request.cookies[name]}" for name in FORWARDED_COOKIES if name in request.cookies]:
            headers["cookie"] = "; ".join(sent)
        try:
            async with httpx.AsyncClient(transport=transport, timeout=150, trust_env=False) as client:
                reply = await client.request(request.method, f"{base_url}{path}", params=request.query_params, content=bytes(body), headers=headers)
        except httpx.HTTPError:
            raise HTTPException(503, "The agent service is not running. Start the demo with scripts/run_demo.sh.") from None
        kept = {name: reply.headers[name] for name in ("content-type", "content-disposition", "set-cookie", "a2a-version", "retry-after")
                if name in reply.headers}
        return Response(reply.content, reply.status_code, headers={
            **kept, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @router.get("/api/{name}")
    async def read(name: Literal["state", "metrics", "alerts", "contracts", "cards", "runs", "roles", "overview", "events", "handovers", "case-events", "roster"], request: Request) -> Response:
        return await forward(request, f"/api/{name}")

    @router.get("/{name}")
    async def service(name: Literal["health", "ready"], request: Request) -> Response:
        return await forward(request, f"/{name}")

    @router.get("/api/contracts/{name}")
    async def contract(name: Annotated[str, PathParameter(pattern=r"^[a-z-]{1,40}$")], request: Request) -> Response:
        return await forward(request, f"/api/contracts/{name}")

    @router.get("/api/exports/{name}")
    async def export(name: Literal["receipts", "handoffs", "verify"], request: Request) -> Response:
        return await forward(request, f"/api/exports/{name}")

    @router.get("/api/runs/{trace_id}")
    async def run(trace_id: TraceId, request: Request) -> Response:
        return await forward(request, f"/api/runs/{trace_id}")

    @router.get("/api/duty/{case_id}")
    async def duty(case_id: Annotated[str, PathParameter(pattern=r"^[A-Z]{2,10}-\d{2}$")], request: Request) -> Response:
        return await forward(request, f"/api/duty/{case_id}")

    @router.get("/api/runs/{trace_id}/conversation")
    async def conversation(trace_id: TraceId, request: Request) -> Response:
        return await forward(request, f"/api/runs/{trace_id}/conversation")

    @router.get("/api/runs/{trace_id}/a2a")
    async def as_task(trace_id: TraceId, request: Request) -> Response:
        return await forward(request, f"/api/runs/{trace_id}/a2a")

    @router.get("/{agent}/tasks/{trace_id}")
    async def task(agent: Agent, trace_id: TraceId, request: Request) -> Response:
        return await forward(request, f"/agents/{agent}/tasks/{trace_id}")

    @router.post("/api/runs/{trace_id}/{name}")
    async def run_change(trace_id: TraceId, name: Literal["resume", "label"], request: Request) -> Response:
        return await forward(request, f"/api/runs/{trace_id}/{name}")

    @router.post("/api/cards/ack")
    async def card_seen(request: Request) -> Response:
        return await forward(request, "/api/cards/ack")

    @router.post("/api/{name}")
    async def write(name: Literal["key", "review", "decision", "duty", "live-test", "review-focus", "satellite", "image-check", "intake"], request: Request) -> Response:
        return await forward(request, f"/api/{name}")

    @router.get("/api/hydro/status")
    async def hydro_status(request: Request) -> Response:
        return await forward(request, "/api/hydro/status")

    @router.post("/api/hydro/{name}")
    async def hydro(name: Literal["search", "chat"], request: Request) -> Response:
        return await forward(request, f"/api/hydro/{name}")

    @router.delete("/api/key")
    async def forget(request: Request) -> Response:
        return await forward(request, "/api/key")

    @router.get("/{agent}/.well-known/agent-card.json")
    async def card(agent: Agent, request: Request) -> Response:
        return await forward(request, f"/agents/{agent}/.well-known/agent-card.json")

    @router.get("/{name}/instructions")
    async def instructions(name: Literal["plan", "evidence", "vision", "satellite", "brief", "triage", "challenger", "citations", "guardrail", "review", "monitor"],
                           request: Request) -> Response:
        return await forward(request, f"/agents/{name}/instructions")

    @router.post("/{agent}/message:send")
    async def send(agent: Agent, request: Request) -> Response:
        return await forward(request, f"/agents/{agent}/message:send")

    return router
