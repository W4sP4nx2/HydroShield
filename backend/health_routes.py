"""GET /health and GET /ready for the dashboard. Readiness includes the separate agent service."""

from __future__ import annotations

import os
from collections.abc import Callable

import httpx
from fastapi import FastAPI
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


async def agent_checks(url: str | None, transport: httpx.AsyncBaseTransport | None = None) -> list[Check]:
    down = [Check(name="agents", ready=False, required=True, detail="The agent service did not answer.")]
    if url is None:
        return down
    try:
        async with httpx.AsyncClient(transport=transport, timeout=15, trust_env=False) as client:
            reply = await client.get(url)
        report = Readiness.model_validate_json(reply.content)  # A 503 answer still lists its checks.
    except (httpx.HTTPError, ValidationError):
        return down
    return report.checks if report.service == "agents" else down


def register(app: FastAPI, dashboard: Callable[[], str], transport: httpx.AsyncBaseTransport | None = None) -> None:
    @app.get("/health", include_in_schema=False)
    async def dashboard_health() -> JSONResponse:
        answer: Health = health("dashboard")
        return JSONResponse(answer.model_dump(), headers=NO_STORE)

    @app.get("/ready", include_in_schema=False)
    async def dashboard_ready() -> JSONResponse:
        own = check("dashboard", dashboard, "The dashboard page or its local records are not available.")
        answer = readiness("dashboard", [own, *await agent_checks(agents_ready_url(), transport)])
        return JSONResponse(answer.model_dump(), 200 if answer.status == "READY" else 503, headers=NO_STORE)
