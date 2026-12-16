"""The role this visitor chose, and the table of what each role may do."""

from __future__ import annotations

from collections.abc import Callable

from flask import Flask, Response, jsonify, request
from pydantic import ValidationError

from hydroshield.roles import COOKIE, Permission, RoleChoice, RoleId, RoleRefused, matrix, need, role_of

from .contracts import read
from .http_input import RequestError, read_body


def current_role() -> RoleId:
    return role_of(request.cookies.get(COOKIE))


def require(permission: Permission) -> RoleId:
    role = current_role()
    need(role, permission)
    return role


def register(app: Flask, tenant: str, count: Callable[[str], None]) -> None:
    @app.errorhandler(RoleRefused)
    def refused(error: RoleRefused) -> tuple[Response, int]:
        count("role.refused")
        return jsonify(error=str(error)), 403

    @app.get("/api/roles")
    def roles() -> Response:
        return jsonify(matrix(current_role(), tenant).model_dump(mode="json"))

    @app.post("/api/role")
    def choose() -> Response:
        try:
            role = read(RoleChoice, read_body({"role"})).role
        except ValidationError:
            raise RequestError(400, "Choose one of the listed roles.") from None
        reply = jsonify(matrix(role, tenant).model_dump(mode="json"))
        reply.set_cookie(COOKIE, role, httponly=True, samesite="Strict", secure=request.is_secure)
        return reply
