"""The Account page's settings. The account, role and tenant come from the signed token, never from the request."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from hydroshield.accounts import Accounts, AccountSettings, AccountView
from hydroshield.sessions import ACCESS, Claims, Sessions, SignInOff

from .role_routes import own_page

MOST_BYTES = 1000


def account_router(sessions: Sessions, browser_run: Callable[[Request], str]) -> APIRouter:
    router, accounts = APIRouter(prefix="/demo", include_in_schema=False), Accounts(sessions)

    def answer(request: Request, work: Callable[[Claims, str], AccountView]) -> Response:
        if not (claims := sessions.signer.read(request.cookies.get(ACCESS))):
            raise HTTPException(401, "Sign in to open your account.")
        try:
            return JSONResponse(work(claims, browser_run(request)).model_dump(mode="json"), headers={"Cache-Control": "no-store"})
        except SignInOff as error:
            raise HTTPException(503, str(error)) from None

    @router.get("/account")
    def read(request: Request) -> Response:
        return answer(request, accounts.read)

    @router.put("/account")
    async def save(request: Request) -> Response:
        own_page(request)
        body = await request.body()
        try:
            if len(body) > MOST_BYTES:
                raise ValueError
            settings = AccountSettings.model_validate_json(body)
        except ValueError:
            settings = None

        def work(claims: Claims, browser: str) -> AccountView:
            if settings is None:
                raise HTTPException(400, "These settings were not saved. Use an alias of up to 40 letters, not an email address.")
            return accounts.save(claims, browser, settings)
        return answer(request, work)

    @router.delete("/account")
    def reset(request: Request) -> Response:
        own_page(request)
        return answer(request, accounts.reset)

    return router
