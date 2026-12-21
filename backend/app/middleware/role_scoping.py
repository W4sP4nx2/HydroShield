"""Scope demo routes using the same tenant-bound signed session as the dashboard."""

from __future__ import annotations

from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from hydroshield.roles import Permission, RoleId, need
from hydroshield.sessions import ACCESS


class RoleScopingMiddleware(BaseHTTPMiddleware):
    """Middleware that enforces role-based access control."""

    # Map route patterns to required permissions
    ROUTE_PERMISSIONS: dict[str, Permission] = {
        "/api/acknowledge": Permission.ACKNOWLEDGE,
        "/api/refer": Permission.REFER,
        "/api/approve": Permission.APPROVE,
        "/api/reject": Permission.REJECT,
        "/api/export": Permission.EXPORT,
        "/api/label": Permission.LABEL,
        "/api/release": Permission.RELEASE,
        "/v1/mcp": Permission.MCP,
        "/edge/v1/mcp": Permission.MCP,
    }

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """Check role permissions before processing request."""
        sessions = getattr(request.app.state, "sessions", None)
        current_role = sessions.signer.role(request.cookies.get(ACCESS)) if sessions else RoleId.EVERYONE

        # Check if this route requires a permission
        path = request.url.path
        required_permission = None

        for route_pattern, permission in self.ROUTE_PERMISSIONS.items():
            if path == route_pattern or path.startswith(route_pattern + "/"):
                required_permission = permission
                break

        # If permission required, check it
        if required_permission is not None:
            try:
                need(current_role, required_permission)
            except PermissionError as e:
                return JSONResponse(
                    status_code=403,
                    content={
                        "error": "forbidden",
                        "message": str(e),
                        "required_permission": required_permission.value,
                        "current_role": current_role.value,
                    },
                )

        # Attach role to request state for downstream handlers
        request.state.role = current_role

        response = await call_next(request)
        return response


def get_request_role(request: Request) -> RoleId:
    """Extract role from request state (set by middleware)."""
    return getattr(request.state, "role", RoleId.EVERYONE)


def require_permission(request: Request, permission: Permission) -> None:
    """Raise PermissionError if the current role lacks the permission.

    Use this in route handlers for additional checks beyond route-level scoping.
    """
    current_role = get_request_role(request)
    need(current_role, permission)
