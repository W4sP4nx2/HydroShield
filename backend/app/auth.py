from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Iterable, Mapping


class Role(StrEnum):
    VIEWER = "viewer"
    ANALYST = "analyst"
    DATA_STEWARD = "data_steward"
    EVALUATOR = "evaluator"
    APPROVER = "approver"
    RECORDER = "recorder"


ROLE_PERMISSIONS: Mapping[Role, frozenset[str]] = {
    Role.VIEWER: frozenset({"system:read", "review:read"}),
    Role.ANALYST: frozenset(
        {"system:read", "review:read", "evidence:search", "case:evaluate", "review:create"}
    ),
    Role.DATA_STEWARD: frozenset({"system:read", "evidence:ingest"}),
    Role.EVALUATOR: frozenset({"system:read", "metrics:evaluate", "review:read"}),
    Role.APPROVER: frozenset({"system:read", "review:read", "review:approve"}),
    Role.RECORDER: frozenset({"system:read", "review:read", "review:commit"}),
}

LOCAL_READ_PERMISSIONS = frozenset(
    {"system:read", "review:read", "evidence:search", "case:evaluate", "metrics:evaluate"}
)


@dataclass(frozen=True, slots=True)
class Principal:
    principal_id: str
    roles: frozenset[Role]

    def permits(self, permission: str) -> bool:
        return any(permission in ROLE_PERMISSIONS[role] for role in self.roles)


class AuthorizationError(RuntimeError):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class RoleAuthorizer:
    """Authenticate hashed bearer tokens and enforce a small role matrix."""

    def __init__(self, principals_by_token_hash: Mapping[str, Principal] | None = None):
        self._principals = dict(principals_by_token_hash or {})

    @property
    def configured(self) -> bool:
        return bool(self._principals)

    @classmethod
    def from_sources(
        cls,
        registry_path: Path | None,
        legacy_api_token: str | None,
    ) -> "RoleAuthorizer":
        principals: dict[str, Principal] = {}
        if registry_path is not None:
            payload = json.loads(registry_path.read_text(encoding="utf-8"))
            if payload.get("schema_version") != 1:
                raise ValueError("token registry schema_version must be 1")
            entries = payload.get("principals")
            if not isinstance(entries, list):
                raise ValueError("token registry principals must be a list")
            for entry in entries:
                principal = cls._principal_from_entry(entry)
                token_hash = str(entry["token_sha256"]).lower()
                if token_hash in principals:
                    raise ValueError("token registry contains a duplicate token hash")
                principals[token_hash] = principal
        if legacy_api_token:
            token_hash = hashlib.sha256(legacy_api_token.encode("utf-8")).hexdigest()
            principals[token_hash] = Principal(
                principal_id="legacy-api-token",
                roles=frozenset(Role),
            )
        return cls(principals)

    @staticmethod
    def _principal_from_entry(entry: object) -> Principal:
        if not isinstance(entry, Mapping):
            raise ValueError("token registry principal must be an object")
        principal_id = str(entry.get("principal_id", "")).strip()
        token_hash = str(entry.get("token_sha256", "")).lower()
        raw_roles = entry.get("roles")
        if not principal_id or len(principal_id) > 128:
            raise ValueError("principal_id must contain 1-128 characters")
        if len(token_hash) != 64 or any(ch not in "0123456789abcdef" for ch in token_hash):
            raise ValueError("token_sha256 must be a lowercase SHA-256 digest")
        if not isinstance(raw_roles, list) or not raw_roles:
            raise ValueError("principal roles must be a non-empty list")
        try:
            roles = frozenset(Role(str(role)) for role in raw_roles)
        except ValueError as exc:
            raise ValueError("token registry contains an unknown role") from exc
        return Principal(principal_id=principal_id, roles=roles)

    @classmethod
    def from_plaintext_for_tests(
        cls, entries: Iterable[tuple[str, str, Iterable[Role]]]
    ) -> "RoleAuthorizer":
        principals = {
            hashlib.sha256(token.encode("utf-8")).hexdigest(): Principal(
                principal_id=principal_id,
                roles=frozenset(roles),
            )
            for token, principal_id, roles in entries
        }
        return cls(principals)

    def authorize(self, authorization: str | None, permission: str) -> Principal:
        if not self.configured:
            if permission in LOCAL_READ_PERMISSIONS:
                return Principal("local-read-only", frozenset({Role.VIEWER, Role.ANALYST, Role.EVALUATOR}))
            raise AuthorizationError(
                503,
                "Role credentials must be configured before governed writes are enabled",
            )
        token = ""
        if authorization and authorization.startswith("Bearer "):
            token = authorization.removeprefix("Bearer ").strip()
        supplied = hashlib.sha256(token.encode("utf-8")).hexdigest()
        principal = next(
            (
                candidate
                for digest, candidate in self._principals.items()
                if secrets.compare_digest(supplied, digest)
            ),
            None,
        )
        if principal is None:
            raise AuthorizationError(401, "A valid bearer credential is required")
        if not principal.permits(permission):
            raise AuthorizationError(403, f"Principal is not permitted to perform {permission}")
        return principal
