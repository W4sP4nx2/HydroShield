"""Middleware for the HydroShield backend."""
from __future__ import annotations

from .role_scoping import (
    RoleScopingMiddleware,
    get_request_role,
    require_permission,
)

__all__ = [
    "RoleScopingMiddleware",
    "get_request_role",
    "require_permission",
]
