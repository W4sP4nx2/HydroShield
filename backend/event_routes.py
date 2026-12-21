"""Log what the dashboard server did, and show the recent events to the roles that may see them."""

from __future__ import annotations

from time import perf_counter

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import ValidationError

from hydroshield.events import EventFeed, EventLog, EventQuery
from hydroshield.roles import Permission
from hydroshield.sessions import ACCESS

from .role_routes import require

QUIET = {"/health", "/ready", "/demo/events", "/demo/roles", "/demo/session/renew", "/a2a/v1/message:send"}  # The last is the agents asking for camera status.


def register(app: FastAPI, tenant: str) -> EventLog:
    log = EventLog("dashboard", tenant)

    @app.middleware("http")
    async def record(request: Request, call_next) -> Response:
        """Log each change and each refusal. The agent service logs its own requests."""
        started, status = perf_counter(), 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            path = getattr(request.scope.get("route"), "path", None)
            ours = not request.url.path.startswith("/agents/") or status >= 500
            if ours and (status >= 400 or request.method == "POST") and (path not in QUIET or status >= 500):
                log.add("request", "REFUSED" if status >= 400 else "DONE",
                        level="ERROR" if status >= 500 else "WARNING" if status >= 400 else "INFO",
                        trace_id=getattr(request.state, "trace", None),
                        route=f"{request.method} {path}" if path else None, status=status,
                        latency_ms=round((perf_counter() - started) * 1000), role=app.state.sessions.signer.role(request.cookies.get(ACCESS)))

    @app.get("/demo/events", include_in_schema=False)
    def events(request: Request, response: Response) -> EventFeed:
        require(request, Permission.LOGS)
        response.headers["Cache-Control"] = "no-store"
        try:
            return log.feed(EventQuery.model_validate(dict(request.query_params)))
        except ValidationError:
            raise HTTPException(400, "Filter by level, block or trace_id only.") from None

    return log
