"""Structured logs for the dashboard and the agents: one JSON line for each event, and a short list in memory.

An event has fixed fields only. Each one has a strict pattern, so a key, a prompt, a name or a path has nowhere to go.
Other programs' log lines are free text, so a filter removes those things before a line is written.
"""

from __future__ import annotations

import json
import logging
import re
from collections import deque
from datetime import datetime, timezone
from threading import Lock
from time import monotonic
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from hydroshield.roles import RoleId, TenantId

LOG = logging.getLogger("hydroshield.events")
REMOVED = "[removed]"
KEPT = 300  # Events in memory. Older ones leave first.
STARTED = monotonic()
_FREE_TEXT = re.compile(
    r"""(?ix)
    \b(?:sk-[a-z0-9_-]{8,} | aiza[a-z0-9_-]{20,} | aq\.[a-z0-9_.-]{20,} | gsk_[a-z0-9]{16,} | hf_[a-z0-9]{16,} | gh[a-z]_[a-z0-9]{20,})
    | \b(?:bearer|basic)\s+[^\s"',]+
    | \b(?:api[_-]?key|x-[a-z-]*key|token|secret|password|cookie|authorization|reviewer|approver(?:_id)?|user|name|question|prompt|message|text)
      ["']?\s*[:=]\s*(?:"[^"]*"|'[^']*'|[^\s,;&}]+)
    | \b[a-z][a-z0-9+.-]*://[^\s"']+
    | [\w.+-]+@[\w-]+\.[\w.]+
    | \b[a-z]:\\[^\s"']+
    | (?<![\w.])~?/[\w.@~+-]+(?:/[\w.@~+%-]+)+(?:\?[^\s"']*)?
    | \b[a-z0-9_-]{40,}\b""")

Code = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z_]{1,39}$")]
TraceId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
Level = Literal["INFO", "WARNING", "ERROR"]


def scrub(text: str) -> str:
    """Remove keys, tokens, names, prompts, addresses and file paths from free text."""
    return _FREE_TEXT.sub(REMOVED, text)


class Event(BaseModel):
    """One thing that happened. The route is the server's own pattern, never the address that was asked for."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    at: str = Field(pattern=r"^\d{4}-\d\d-\d\dT[\d:.]+\+00:00$")
    level: Level
    service: Literal["dashboard", "agents"]
    block: Code
    outcome: Code
    reason: Code | None = None
    route: str | None = Field(default=None, pattern=r"^[A-Z]{3,7} /[\w/{}<>:.-]{0,100}$")
    status: int | None = Field(default=None, ge=100, le=599)
    latency_ms: int | None = Field(default=None, ge=0)
    trace_id: TraceId | None = None
    tenant: TenantId | None = None
    role: RoleId | None = None


class EventQuery(BaseModel):
    """The filters of the event list."""

    model_config = ConfigDict(extra="forbid")

    level: Level | None = None
    block: Code | None = None
    trace_id: TraceId | None = None


class EventFeed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    events: list[Event]
    kept: int = Field(ge=0)


class EventLog:
    def __init__(self, service: Literal["dashboard", "agents"], tenant: str, size: int = KEPT) -> None:
        self._service, self._tenant, self._lock = service, tenant, Lock()
        self._ring: deque[tuple[str | None, Event]] = deque(maxlen=size)

    def add(self, block: str, outcome: str, *, level: Level = "INFO", scope: str | None = None, **fields: object) -> None:
        """Keep and write one event. `scope` says whose it is. It is never written or shown."""
        base = {"at": datetime.now(timezone.utc).isoformat(), "service": self._service, "tenant": self._tenant}
        try:
            event = Event(**base, level=level, block=block, outcome=outcome, **{k: v for k, v in fields.items() if v is not None})
        except (ValidationError, TypeError):
            event = Event(**base, level="ERROR", block="log", outcome="EVENT_REFUSED")  # Its content is not repeated.
        from . import cluster
        if cluster.enabled():
            key = cluster.prefix() + "events:" + self._service
            try:
                with cluster.cache().pipeline() as db:
                    db.rpush(key, json.dumps([scope, event.model_dump(mode="json")]))
                    db.ltrim(key, -self._ring.maxlen, -1)
                    db.expire(key, 86400)
                    db.execute()
            except OSError:
                pass  # Keep the redacted process log available.
            except Exception as exc:
                LOG.warning("Shared event log unavailable (%s)", type(exc).__name__)
        else:
            with self._lock:
                self._ring.append((scope, event))
        LOG.log(getattr(logging, event.level), "", extra={"hydroshield_event": event.model_dump(mode="json", exclude_none=True)})

    def feed(self, query: EventQuery, scope: str | None = None) -> EventFeed:
        """Newest first. An event of another visitor is left out."""
        from . import cluster
        if cluster.enabled():
            rows = cluster.cache().lrange(cluster.prefix() + "events:" + self._service, 0, -1)
            found = [Event.model_validate_json(json.dumps(event)) for owner, event in map(json.loads, rows)
                     if owner in (None, scope)]
        else:
            with self._lock:
                found = [event for owner, event in self._ring if owner in (None, scope)]
        wanted = query.model_dump(exclude_none=True)
        shown = [event for event in reversed(found) if all(getattr(event, name) == value for name, value in wanted.items())]
        return EventFeed(events=shown, kept=len(found))


class Redact(logging.Filter):
    """Clean a free-text record in place. A traceback holds paths, so only the kind of error is kept."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg, record.args = scrub(record.getMessage()), ()
        if record.exc_info and record.exc_info[0]:
            record.msg = f"{record.msg} ({record.exc_info[0].__name__})".strip()
        record.exc_info = record.exc_text = record.stack_info = None
        return True


class JsonLines(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        if event := getattr(record, "hydroshield_event", None):
            return json.dumps(event)
        return json.dumps({"at": datetime.fromtimestamp(record.created, timezone.utc).isoformat(), "level": record.levelname,
                           "logger": record.name, "message": record.getMessage()})


def install() -> None:
    """Send every log line of this process through the filter."""
    handler = logging.StreamHandler()
    handler.addFilter(Redact())
    handler.setFormatter(JsonLines())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def uptime() -> int:
    return round(monotonic() - STARTED)
