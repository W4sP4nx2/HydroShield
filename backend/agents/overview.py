"""Counts for the System overview page, and the recent events. Counts are in memory, so a restart sets them to zero."""

from __future__ import annotations

import os
import resource
import sys
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from threading import Lock
from time import perf_counter
from typing import Literal

from flask import Flask, Response, g, jsonify, request
from pydantic import Field, ValidationError

from hydroshield import __version__
from hydroshield.events import Event, EventLog, EventQuery, uptime
from hydroshield.health import commit
from hydroshield.roles import Permission, TenantId

from .access import current_role, require
from .cache import BoundedCache
from .cards import decisions_waiting
from .contracts import CONTRACTS, Contract, Effort, SharedRecords, checked
from .http_input import RequestError
from .run_contracts import StepFailure
from .shared import VisitorStore
from .store import RecordLog

FailureCategory = StepFailure.model_fields["category"].annotation
QUIET = {"/health", "/ready", "/api/alerts", "/api/cards", "/api/roles", "/api/overview", "/api/events", "/api/handovers"}  # Polled by the page.


class ProviderUse(Contract):
    provider: Literal["OpenRouter", "Gemini", "Groq", "Own server"]
    calls: int = Field(ge=0)
    tokens: int = Field(ge=0)


class CacheUse(Contract):
    hits: int = Field(ge=0)
    misses: int = Field(ge=0)


class HydroUse(Contract):
    answered: int = Field(ge=0)
    refused: int = Field(ge=0)


class KeyUse(Contract):
    """Whether this request has an AI key and where it came from. Never the key."""

    set: bool
    source: Literal["request", "session", "environment", "none"]
    server_key: Literal["OFF", "LOCAL", "ACCESS_TOKEN"]


class SystemOverview(Contract):
    """What the agent service has done since it started. Numbers only: no case text, names, keys or questions."""

    version: str
    commit: str
    tenant: TenantId
    hosted: bool
    uptime_seconds: int = Field(ge=0)
    runs_today: int = Field(ge=0)
    effort_today: dict[Effort, int]
    key: KeyUse
    ai: list[ProviderUse]
    failures: dict[FailureCategory, int]
    cache: CacheUse
    holds_open: int = Field(ge=0)
    cards_waiting: int = Field(ge=0)
    decisions_waiting: int = Field(ge=0)
    peak_memory_mb: int = Field(ge=0)
    hydro: HydroUse
    records: SharedRecords | None


class AiUse:
    """Every real call to an AI provider, whoever made it. A reused answer is not a call."""

    def __init__(self, log: EventLog) -> None:
        self._log, self._lock = log, Lock()
        self.calls: Counter[str] = Counter()
        self.tokens: Counter[str] = Counter()
        self.failures: Counter[str] = Counter()

    def called(self, provider: str, usage: dict | None, failure: dict | None, latency_ms: int) -> None:
        with self._lock:
            self.calls[provider] += 1
            if usage and type(usage.get("tokens")) is int:
                self.tokens[provider] += usage["tokens"]
        if failure:
            self.failed(failure["category"], latency_ms, failure["provider_status"])
        else:
            self._log.add("ai_call", "ANSWERED", latency_ms=latency_ms)

    def failed(self, category: str, latency_ms: int | None = None, status: int | None = None) -> None:
        with self._lock:
            self.failures[category] += 1
        self._log.add("ai_call", "FAILED", level="WARNING", reason=category, latency_ms=latency_ms, status=status)


def peak_memory_mb() -> int:
    used = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(used / (1024 * 1024 if sys.platform == "darwin" else 1024))


def register(app: Flask, log: EventLog, ai: AiUse, counts: Counter[str], caches: list[BoundedCache], store: RecordLog, tenant: str,
             scope: Callable[[], str], key: Callable[[], tuple[str, str]], held: Callable[[], int], cards: Callable[[], list[dict]]) -> None:
    @app.before_request
    def begin() -> None:
        g.started = perf_counter()

    @app.after_request
    def record(response: Response) -> Response:
        """Log each change and each refusal. Plain reads by the page are left out."""
        rule = request.url_rule.rule if request.url_rule else None
        bad = response.status_code >= 400
        if (request.method in ("GET", "HEAD", "OPTIONS") and not bad) or (rule in QUIET and response.status_code < 500):
            return response
        log.add("request", "REFUSED" if bad else "DONE",
                level="ERROR" if response.status_code >= 500 else "WARNING" if bad else "INFO",
                trace_id=request.headers.get("X-Request-ID") if os.getenv("HYDROSHIELD_CLUSTER") == "1" else None,
                route=f"{request.method} {rule}" if rule and request.method.isalpha() else None, status=response.status_code,
                latency_ms=round((perf_counter() - g.get("started", perf_counter())) * 1000), role=current_role(), scope=scope())
        return response

    @app.get("/api/overview")
    def overview() -> Response:
        today = store.read("SELECT effort, COUNT(*) AS runs FROM agent_runs WHERE tenant_id = ? AND created_at >= ? GROUP BY effort",
                           (tenant, datetime.now(UTC).date().isoformat()))
        source, mode = key()
        return jsonify(checked(SystemOverview, {
            "version": __version__, "commit": commit(), "tenant": tenant, "hosted": bool(os.getenv("VERCEL")), "uptime_seconds": uptime(),
            "runs_today": sum(row["runs"] for row in today), "effort_today": {row["effort"]: row["runs"] for row in today},
            "key": {"set": source != "none", "source": {"browser": "request", "server": "environment"}.get(source, source), "server_key": mode},
            "ai": [{"provider": name, "calls": ai.calls[name], "tokens": ai.tokens[name]} for name in ("OpenRouter", "Gemini", "Groq", "Own server")
                   if ai.calls[name] or name != "Own server"],
            "failures": dict(ai.failures),
            "cache": {"hits": sum(item.hits for item in caches), "misses": sum(item.misses for item in caches)},
            "holds_open": held(), "cards_waiting": len(cards()), "decisions_waiting": decisions_waiting(store, scope()), "peak_memory_mb": peak_memory_mb(),
            "records": shared.model_dump() if isinstance(store, VisitorStore) and (shared := store.usage()) else None,
            "hydro": {"answered": counts["hydro.scope.ANSWERED"],
                      "refused": counts["hydro.scope.SAFETY_OR_CONTROL"] + counts["hydro.scope.NOT_IN_SOURCES"]}}))

    @app.get("/api/events")
    def events() -> Response:
        require(Permission.LOGS)
        try:
            query = EventQuery.model_validate(request.args.to_dict())
        except ValidationError:
            raise RequestError(400, "Filter by level, block or trace_id only.") from None
        return jsonify(log.feed(query, scope()).model_dump(mode="json"))


CONTRACTS.update({
    "system-overview": (SystemOverview, "Agent service", "Overview and System overview pages", "Numbers only. No case text, name, key or question."),
    "log-event": (Event, "Every service", "Log file and System overview page", "Fixed fields with strict patterns. Only two roles see the list."),
})
