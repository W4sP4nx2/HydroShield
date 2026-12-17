"""Who is asking: the role in the signed access token, and the table of what each role may do."""

from __future__ import annotations

from collections.abc import Callable

from flask import Flask, Response, current_app, jsonify, request
from pydantic import ValidationError

from hydroshield.roles import Permission, RoleId, RoleRefused, need
from hydroshield.sessions import ACCESS, ACCESS_SECONDS, ACCOUNTS, Sessions, SignIn, Signer, SignInOff

from .contracts import read
from .http_input import RequestError, read_body


def current_role() -> RoleId:
    """From the signed token. Without a valid one, a person may only look."""
    return current_app.config["HYDROSHIELD_SIGNER"].role(request.cookies.get(ACCESS))


def require(permission: Permission) -> RoleId:
    role = current_role()
    need(role, permission)
    return role


def register(app: Flask, signer: Signer, hosted: bool, count: Callable[[str], None]) -> None:
    app.config["HYDROSHIELD_SIGNER"] = signer

    @app.errorhandler(RoleRefused)
    def refused(error: RoleRefused) -> tuple[Response, int]:
        count("role.refused")
        return jsonify(error=str(error)), error.status

    @app.get("/api/roles")
    def roles() -> Response:
        return jsonify(signer.table(request.cookies.get(ACCESS)).model_dump(mode="json"))

    if hosted:
        return  # The dashboard signs people in. This service only checks the token.

    @app.post("/api/session")
    def sign_in() -> Response:
        """For this service's own page and for MCP, both on this computer. There is no renewal here: sign in again after ten minutes."""
        try:
            account = read(SignIn, read_body({"account"})).account
        except ValidationError:
            account = ""
        if account not in ACCOUNTS:
            raise RequestError(400, "Choose one of the listed demo accounts.")
        try:
            grant = Sessions(signer).sign_in(account)
        except SignInOff as error:
            raise RequestError(503, str(error)) from None
        reply = jsonify(signer.table(grant.access).model_dump(mode="json"))
        reply.set_cookie(ACCESS, grant.access, max_age=ACCESS_SECONDS, httponly=True, samesite="Strict", secure=request.is_secure)
        return reply

    @app.delete("/api/session")
    def sign_out() -> Response:
        reply = jsonify(signer.table(None).model_dump(mode="json"))
        reply.delete_cookie(ACCESS, httponly=True, samesite="Strict", secure=request.is_secure)
        return reply
