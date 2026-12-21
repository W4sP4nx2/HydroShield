"""Local, signed-session MCP connections for the dashboard."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import secrets
import sqlite3
from threading import Lock
from time import monotonic, time
from typing import Literal
from weakref import WeakValueDictionary

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from hydroshield.roles import Permission
from hydroshield.sessions import ACCESS, Claims, hosted

from .plugin_mcp import PLUGINS, Connection, PluginError
from .role_routes import own_page, require

IDLE = 5 * 60
PREFERENCE_SECONDS = 365 * 24 * 60 * 60
RETRY_SECONDS = 60  # After a failed automatic reconnect, so that tab switches can't hammer a provider.
Key = tuple[str, str]
Action = Literal["connect", "test", "disconnect"]


@dataclass
class Active:
    connection: Connection
    expires: float
    result: dict | None = None


class PluginHub:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self.transport = transport
        self.active: dict[Key, Active] = {}
        self.locks: WeakValueDictionary[Key, asyncio.Lock] = WeakValueDictionary()

    def client(self) -> httpx.AsyncClient:
        # Each action uses a fresh cookie jar, without proxy or credential inheritance.
        return httpx.AsyncClient(transport=self.transport, trust_env=False, follow_redirects=False, timeout=9)

    def state(self, key: Key) -> dict:
        entry = self.active.get(key)
        if not entry or entry.expires <= monotonic():
            return {"connected": False}
        return {"connected": True, "sample": entry.result, "seconds": max(1, int(entry.expires - monotonic()))}

    async def remove(self, key: Key) -> bool:
        entry = self.active.pop(key, None)
        if entry is None or entry.connection.session is None:
            return True
        async with self.client() as client:
            return await entry.connection.close(client)

    async def release(self, sid: str | None = None, *, expired_only: bool = False) -> None:
        async def finish(key: Key) -> None:
            async with self.locks.setdefault(key, asyncio.Lock()):
                if not expired_only or not self.state(key)["connected"]:
                    await self.remove(key)

        keys = set(self.active) | set(self.locks)
        await asyncio.gather(*(finish(key) for key in keys if sid is None or key[0] == sid))

    @asynccontextmanager
    async def lifespan(self, app):
        async def expire():
            while True:
                await asyncio.sleep(60)
                await self.release(expired_only=True)

        task = asyncio.create_task(expire())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await self.release()

    async def perform(self, key: Key, action: Action) -> tuple[dict, int]:
        lock = self.locks.setdefault(key, asyncio.Lock())
        if lock.locked():
            return {**self.state(key), "error": "busy"}, 409
        async with lock:
            if action == "disconnect":
                closed = await self.remove(key)
                return {"connected": False, "closed": closed}, 200
            if not self.state(key)["connected"]:
                await self.remove(key)
            if action == "test" and key not in self.active:
                return {"connected": False, "error": "expired"}, 409
            if action == "connect" and key in self.active:
                return self.state(key), 200
            if len(self.active) >= 96 and action == "connect":
                return {"connected": False, "error": "busy"}, 503
            connection = self.active[key].connection if action == "test" else Connection(key[1])
            try:
                async with self.client() as client, asyncio.timeout(18):
                    if action == "connect":
                        await connection.connect(client)
                        self.active[key] = Active(connection, monotonic() + IDLE)
                    else:
                        entry = self.active[key]
                        entry.result = None
                        entry.result = await connection.test(client)
                        entry.expires = monotonic() + IDLE
                return self.state(key), 200
            except PluginError as exc:
                code = str(exc)
            except (TimeoutError, httpx.TimeoutException):
                code = "timeout"
            except httpx.HTTPError:
                code = "unavailable"
            except (ValueError, RecursionError, OverflowError):
                code = "invalid"
            finally:
                if action == "connect" and key not in self.active and connection.session:
                    async with self.client() as client:
                        await connection.close(client)
            if code in ("expired", "denied"):
                await self.remove(key)
            return {**self.state(key), "error": code}, 502


class ChoiceFile:
    """Remembered plugin choices in a local file, so that they survive a restart outside cluster mode.
    Only hashed names and end times are kept: no session, token or plugin result."""

    def __init__(self, path: Path) -> None:
        self._path, self._lock = path, Lock()
        with self._open() as db:
            db.execute("CREATE TABLE IF NOT EXISTS plugin_choices (name TEXT PRIMARY KEY, ends REAL NOT NULL)")

    def _open(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=5, isolation_level=None)

    def read(self, name: str) -> str | None:
        with self._lock, self._open() as db:
            row = db.execute("SELECT 1 FROM plugin_choices WHERE name = ? AND ends > ?", (name, time())).fetchone()
        return "1" if row else None

    def keep(self, name: str, value: str | None, seconds: int) -> None:
        with self._lock, self._open() as db:
            db.execute("DELETE FROM plugin_choices WHERE name = ? OR ends <= ?", (name, time()))
            if value is not None:
                db.execute("INSERT INTO plugin_choices (name, ends) VALUES (?, ?)", (name, time() + seconds))


def preference(claims: Claims, name: str, token: str) -> str:
    # An opaque browser identifier is only a preference. Access always needs the current signed session.
    digest = sha256(token.encode()).hexdigest()
    return f"mcp-choice:{claims.sub}:{name}:{digest}"


def cookie_name(claims: Claims, name: str) -> str:
    return f"mcp_{claims.role.value}_{name}"


def plugin_router(hub: PluginHub, choices: ChoiceFile | None = None) -> APIRouter:
    """`choices` keeps remembered plugins in a local file. Without one they stay beside the sessions (Redis in cluster mode)."""
    router = APIRouter(prefix="/demo/plugins", include_in_schema=False, lifespan=hub.lifespan)
    headers = {"Cache-Control": "no-store"}

    def store(request: Request):
        return choices or request.app.state.sessions

    def remembered(request: Request, claims: Claims, name: str) -> bool:
        token = request.cookies.get(cookie_name(claims, name))
        return bool(token and store(request).read(preference(claims, name, token)))

    def session(request: Request) -> Claims:
        if not getattr(request.state, "staging_member", False) and (hosted() or request.url.hostname not in ("localhost", "127.0.0.1")
                or not request.client or request.client.host not in ("127.0.0.1", "::1")):
            raise HTTPException(403, "Local dashboard only.")
        require(request, Permission.MCP)
        claims = request.app.state.sessions.signer.read(request.cookies.get(ACCESS))
        if claims is None or not request.app.state.sessions.active(claims):
            raise HTTPException(401, "Sign in again.")
        return claims

    @router.get("")
    async def connections(request: Request):
        claims = session(request)
        states = {}
        for name in PLUGINS:
            state = hub.state((claims.sid, name))
            if remembered(request, claims, name):
                state["reconnect"] = True
            states[name] = state
        return JSONResponse(states, headers=headers)

    @router.post("/{name}/{action}")
    async def change(request: Request, name: str, action: Literal["connect", "reconnect", "test", "disconnect"]):
        own_page(request)
        claims = session(request)
        if name not in PLUGINS:
            raise HTTPException(404, "Unknown plugin.")
        if request.query_params:
            raise HTTPException(400, "Plugin actions take no arguments.")
        async for chunk in request.stream():
            if chunk:
                raise HTTPException(400, "Plugin actions take no arguments.")
        sessions = request.app.state.sessions
        key = claims.sid, name
        cookie = cookie_name(claims, name)
        options = dict(path="/demo/plugins", httponly=True, secure=request.url.scheme == "https", samesite="strict")
        if action == "disconnect":
            # Invalidate on the server before remote cleanup, including requests from stale tabs.
            if token := request.cookies.get(cookie):
                store(request).keep(preference(claims, name, token), None, 0)
        if action == "reconnect" and not remembered(request, claims, name):
            return JSONResponse({"connected": False, "reconnect": False}, status_code=409, headers=headers)
        retry = f"mcp-retry:{claims.sub}:{name}"
        if action == "reconnect" and sessions.read(retry):
            return JSONResponse({"connected": False, "reconnect": True, "error": "wait"}, status_code=429, headers=headers)

        payload, status = await hub.perform(key, "connect" if action == "reconnect" else action)
        if action == "reconnect" and not payload["connected"] and payload.get("error") != "busy":
            sessions.keep(retry, "1", RETRY_SECONDS)
        if action in ("connect", "reconnect") and payload["connected"]:
            if not sessions.active(claims) or (action == "reconnect" and not remembered(request, claims, name)):
                await hub.perform(key, "disconnect")
                return JSONResponse({"connected": False, "reconnect": False}, status_code=409, headers=headers)

        response = JSONResponse(payload, status_code=status, headers=headers)
        if action == "connect" and status == 200 and payload["connected"]:
            token = request.cookies[cookie] if remembered(request, claims, name) else secrets.token_hex(16)
            store(request).keep(preference(claims, name, token), "1", PREFERENCE_SECONDS)
            response.set_cookie(cookie, token, max_age=PREFERENCE_SECONDS, **options)
        elif action == "disconnect":
            response.delete_cookie(cookie, **options)
        return response

    return router
