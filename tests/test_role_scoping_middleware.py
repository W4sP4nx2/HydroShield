"""Test role-based scoping middleware."""

from __future__ import annotations

import secrets
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend.app.middleware.role_scoping import (
    RoleScopingMiddleware,
    get_request_role,
    require_permission,
)
from hydroshield.roles import Permission, RoleId
from hydroshield.sessions import ACCESS, MemoryKeys, Sessions, Signer


@pytest.fixture
def app():
    """Create a test FastAPI app with role scoping middleware."""
    app = FastAPI()
    app.state.sessions = Sessions(Signer("demo", secrets.token_urlsafe(48)), MemoryKeys())
    app.add_middleware(RoleScopingMiddleware)

    @app.get("/api/public")
    async def public_route():
        return {"message": "public"}

    @app.post("/api/acknowledge")
    async def acknowledge_route(request: Request):
        role = get_request_role(request)
        return {"message": "acknowledged", "role": role.value}

    @app.post("/api/refer")
    async def refer_route(request: Request):
        role = get_request_role(request)
        return {"message": "referred", "role": role.value}

    @app.get("/api/export")
    async def export_route(request: Request):
        # Additional permission check in handler
        require_permission(request, Permission.EXPORT)
        return {"message": "exported"}

    return app


@pytest.fixture
def client(app):
    """Create test client."""
    return TestClient(app)


def sign_in(client, role):
    grant = client.app.state.sessions.sign_in("demo-" + role.value)
    client.cookies.set(ACCESS, grant.access)


def test_public_route_no_role(client):
    """Public routes work without a role."""
    response = client.get("/api/public")
    assert response.status_code == 200
    assert response.json() == {"message": "public"}


def test_acknowledge_as_operator(client):
    """Operator can acknowledge cases."""
    sign_in(client, RoleId.OPERATOR)
    response = client.post("/api/acknowledge")
    assert response.status_code == 200
    assert response.json()["message"] == "acknowledged"
    assert response.json()["role"] == RoleId.OPERATOR.value


def test_acknowledge_as_everyone_blocked(client):
    """Everyone role cannot acknowledge."""
    client.cookies.set(ACCESS, "everyone")
    response = client.post("/api/acknowledge")
    assert response.status_code == 403
    data = response.json()
    assert data["error"] == "forbidden"
    assert data["required_permission"] == Permission.ACKNOWLEDGE.value
    assert data["current_role"] == RoleId.EVERYONE.value


def test_refer_as_supervisor(client):
    """Supervisor can refer cases."""
    sign_in(client, RoleId.SUPERVISOR)
    response = client.post("/api/refer")
    assert response.status_code == 200
    assert response.json()["message"] == "referred"


def test_refer_as_operator_blocked(client):
    """Operator cannot refer cases."""
    sign_in(client, RoleId.OPERATOR)
    response = client.post("/api/refer")
    assert response.status_code == 403


def test_export_as_supervisor(client):
    """Supervisor can export records."""
    sign_in(client, RoleId.SUPERVISOR)
    response = client.get("/api/export")
    assert response.status_code == 200
    assert response.json()["message"] == "exported"


def test_export_as_analyst_blocked(client):
    """Analyst cannot export records."""
    sign_in(client, RoleId.ANALYST)
    response = client.get("/api/export")
    assert response.status_code == 403


def test_no_cookie_defaults_to_everyone(client):
    """Missing cookie defaults to everyone role with minimal permissions."""
    response = client.post("/api/acknowledge")
    assert response.status_code == 403
    assert response.json()["current_role"] == RoleId.EVERYONE.value


def test_invalid_cookie_defaults_to_everyone(client):
    """Invalid role cookie defaults to everyone."""
    client.cookies.set(ACCESS, "invalid_role")
    response = client.post("/api/acknowledge")
    assert response.status_code == 403
    assert response.json()["current_role"] == RoleId.EVERYONE.value


def test_role_attached_to_request_state(client):
    """Middleware attaches role to request state."""
    sign_in(client, RoleId.OPERATOR)
    response = client.post("/api/acknowledge")
    assert response.status_code == 200
    # Role was successfully extracted in the route handler
    assert response.json()["role"] == RoleId.OPERATOR.value


@pytest.mark.parametrize("failure", ["unsigned", "expired", "other_tenant", "disabled", "no_session_store"])
def test_only_active_signed_roles_are_used(client, failure):
    secret = secrets.token_urlsafe(48)
    clock = [1000]
    signer = Signer("demo", secret, now=lambda: clock[0])
    client.app.state.sessions = Sessions(signer, MemoryKeys())
    if failure == "other_tenant":
        signer = Signer("second", secret, now=lambda: clock[0])
    _, token = signer.write("demo-supervisor", secrets.token_hex(16))
    if failure == "expired":
        clock[0] += 900
    elif failure == "disabled":
        client.app.state.sessions = Sessions(Signer("demo", None), MemoryKeys())
    elif failure == "no_session_store":
        del client.app.state.sessions
    client.cookies.set(ACCESS, "supervisor" if failure == "unsigned" else token)
    response = client.get("/api/export")
    assert response.status_code == 403
    assert response.json()["current_role"] == "everyone"


def test_even_supervisor_cannot_release_hold(client):
    sign_in(client, RoleId.SUPERVISOR)
    assert client.post("/api/release/case").status_code == 403
