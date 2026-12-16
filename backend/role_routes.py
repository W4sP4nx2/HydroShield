"""The dashboard's role switcher: read the table and choose a role. The agent service reads the same cookie."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response

from hydroshield.roles import COOKIE, Permission, RoleChoice, RoleId, RoleMatrix, RoleRefused, matrix, need, role_of


def current_role(request: Request) -> RoleId:
    return role_of(request.cookies.get(COOKIE))


def require(request: Request, permission: Permission) -> RoleId:
    role = current_role(request)
    try:
        need(role, permission)
    except RoleRefused as error:
        raise HTTPException(403, str(error)) from None
    return role


def role_router(tenant: str) -> APIRouter:
    router = APIRouter(prefix="/demo", include_in_schema=False)

    @router.get("/roles")
    def roles(request: Request, response: Response) -> RoleMatrix:
        response.headers["Cache-Control"] = "no-store"
        return matrix(current_role(request), tenant)

    @router.post("/role")
    async def choose(request: Request, response: Response) -> RoleMatrix:
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "Choose a role from the HydroShield page.")
        try:
            role = RoleChoice.model_validate_json(await request.body()).role
        except ValueError:
            raise HTTPException(400, "Choose one of the listed roles.") from None
        response.headers["Cache-Control"] = "no-store"
        response.set_cookie(COOKIE, role, httponly=True, samesite="strict", secure=request.url.scheme == "https")
        return matrix(role, tenant)

    return router
