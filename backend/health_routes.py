"""GET /health and GET /ready for the dashboard. Readiness includes the separate agent service."""

from __future__ import annotations

import os
import re
from collections.abc import Callable

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from hydroshield.health import Check, Health, Readiness, check, health, readiness

from .agents_proxy import agents_url

NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def agents_ready_url() -> str | None:
    """A hosted build sets one fixed address. On a computer, the local agent service answers."""
    if hosted := os.getenv("HYDROSHIELD_AGENTS_READY_URL"):
        return hosted
    return f"{local}/ready" if (local := agents_url()) else None


def preview_headers(request: Request, url: str | None) -> dict[str, str]:
    """Only the fixed, matching preview may receive its own Vercel access proof."""
    host = os.getenv("VERCEL_URL", "")
    if (os.getenv("VERCEL_ENV") != "preview"
            or not re.fullmatch(r"hydroshield-demo-[a-z0-9-]+\.vercel\.app", host)
            or request.url.scheme != "https" or request.url.netloc != host
            or url != f"https://{host}/agents/ready"):
        return {}
    # Do not forward application cookies, Authorization or other request headers.
    proof = request.headers.get("x-vercel-protection-bypass", "")
    if re.fullmatch(r"[a-zA-Z0-9._~-]{1,512}", proof):
        return {"x-vercel-protection-bypass": proof}
    session = request.cookies.get("_vercel_jwt", "")
    if re.fullmatch(r"[a-zA-Z0-9._~-]{1,8192}", session):
        return {"Cookie": f"_vercel_jwt={session}"}
    return {}


async def agent_checks(url: str | None, transport: httpx.AsyncBaseTransport | None = None,
                       *, headers: dict[str, str] | None = None) -> list[Check]:
    down = [Check(name="agents", ready=False, required=True, detail="The agent service did not answer.")]
    if url is None:
        return down
    try:
        async with httpx.AsyncClient(transport=transport, timeout=15, trust_env=False) as client:
            reply = await client.get(url, headers=headers, follow_redirects=False)
            if reply.status_code not in (200, 503):
                return down
        report = Readiness.model_validate_json(reply.content)  # A 503 answer still lists its checks.
    except (httpx.HTTPError, ValidationError):
        return down
    local = health("dashboard")
    if report.service != "agents":
        return down
    if report.version != local.version or (local.commit != "unknown" and local.commit != report.commit):
        return [Check(name="agents", ready=False, required=True, detail="Dashboard and agents revisions differ.")]
    return report.checks


def register(app: FastAPI, dashboard: Callable[[], str], transport: httpx.AsyncBaseTransport | None = None) -> None:
    @app.get("/health", include_in_schema=False)
    async def dashboard_health() -> JSONResponse:
        answer: Health = health("dashboard")
        return JSONResponse(answer.model_dump(), headers=NO_STORE)

    @app.get("/ready", include_in_schema=False)
    async def dashboard_ready(request: Request) -> JSONResponse:
        own = check("dashboard", dashboard, "The dashboard page or its local records are not available.")
        url = agents_ready_url()
        checks = await agent_checks(url, transport, headers=preview_headers(request, url))
        answer = readiness("dashboard", [own, *checks])
        return JSONResponse(answer.model_dump(), 200 if answer.status == "READY" else 503, headers=NO_STORE)
