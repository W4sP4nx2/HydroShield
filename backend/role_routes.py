"""Demo sign-in on the dashboard: sign in, renew, sign out, and the permission table. The agent service checks the same token."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.background import BackgroundTask

from hydroshield.roles import Permission, RoleId, RoleMatrix, RoleRefused, need
from hydroshield.sessions import (
    ACCESS, ACCESS_SECONDS, ACCOUNTS, IDLE_SECONDS, REFRESH, REFRESH_PATH, Grant, SessionEnded, Sessions, SignIn, SignInOff)


def current_role(request: Request) -> RoleId:
    """From the signed token. Without a valid one, a person may only look."""
    return request.app.state.sessions.signer.role(request.cookies.get(ACCESS))


def require(request: Request, permission: Permission) -> RoleId:
    role = current_role(request)
    try:
        need(role, permission)
    except RoleRefused as error:
        raise HTTPException(error.status, str(error)) from None
    return role


def own_page(request: Request) -> None:
    """The browser sends the cookies by itself, so a write must also come from this site's own page."""
    if request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Sign in from the HydroShield page.")


def role_router(sessions: Sessions, *, on_session_end: Callable[[str | None], Awaitable[None]] | None = None) -> APIRouter:
    router = APIRouter(prefix="/demo", include_in_schema=False)

    def answer(request: Request, grant: Grant | None, *, clear: bool = False, status: int = 200, error: str | None = None) -> Response:
        table = sessions.signer.table(grant.access if grant else None if clear else request.cookies.get(ACCESS))
        reply = JSONResponse({"detail": error} if error else table.model_dump(mode="json"), status, headers={"Cache-Control": "no-store"})
        if on_session_end and (clear or (grant and grant.refresh)):
            previous = sessions.signer.read(request.cookies.get(ACCESS))
            if previous and (not grant or previous.sid != grant.claims.sid):
                reply.background = BackgroundTask(on_session_end, previous.sid)
        safe = {"httponly": True, "samesite": "strict", "secure": request.url.scheme == "https"}
        if grant:
            reply.set_cookie(ACCESS, grant.access, max_age=ACCESS_SECONDS, **safe)
            if grant.refresh:
                reply.set_cookie(REFRESH, grant.refresh, max_age=IDLE_SECONDS, path=REFRESH_PATH, **safe)
        elif clear:
            reply.delete_cookie(ACCESS, **safe)
            reply.delete_cookie(REFRESH, path=REFRESH_PATH, **safe)
        return reply

    @router.get("/roles")
    def roles(request: Request, response: Response) -> RoleMatrix:
        response.headers["Cache-Control"] = "no-store"
        return sessions.signer.table(request.cookies.get(ACCESS))

    @router.post("/session")
    async def sign_in(request: Request) -> Response:
        own_page(request)
        try:
            account = SignIn.model_validate_json(await request.body()).account
        except ValueError:
            account = ""
        if account not in ACCOUNTS:
            raise HTTPException(400, "Choose one of the listed demo accounts.")
        try:
            grant = sessions.sign_in(account)
            sessions.sign_out(request.cookies.get(REFRESH))  # One browser has one session.
        except SignInOff as error:
            raise HTTPException(503, str(error)) from None
        return answer(request, grant)

    @router.post("/session/renew")
    def renew(request: Request) -> Response:
        own_page(request)
        if not (cookie := request.cookies.get(REFRESH)):
            return answer(request, None)
        try:
            return answer(request, sessions.renew(cookie))
        except SessionEnded as error:
            return answer(request, None, clear=True, status=401, error=str(error))
        except SignInOff as error:
            raise HTTPException(503, str(error)) from None

    @router.delete("/session")
    def sign_out(request: Request) -> Response:
        own_page(request)
        try:
            sessions.sign_out(request.cookies.get(REFRESH))
        except SignInOff:
            pass  # The cookies go anyway, and the session ends by itself.
        return answer(request, None, clear=True)

    @router.post("/session/end-all")
    def sign_out_all(request: Request) -> Response:
        """End every session of this tenant. Not on a public site, where any visitor can open the demo supervisor account."""
        own_page(request)
        table = sessions.signer.table(request.cookies.get(ACCESS))
        if not table.ends_others:
            raise HTTPException(401 if table.current is RoleId.EVERYONE else 403, "Only a supervisor can sign everyone out, and not on the public demo.")
        sessions.sign_out_all()
        reply = answer(request, None, clear=True)
        if on_session_end:
            reply.background = BackgroundTask(on_session_end, None)
        return reply

    return router
