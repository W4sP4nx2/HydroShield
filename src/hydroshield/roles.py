"""Who may do what. The dashboard and the agent service both check this one table.

The limits follow docs/SCENARIOS.md. A person signs in with a demo account for one role (sessions.py), and the signed token carries the role.
The demo accounts have no password, so this is not security yet. The model service already has some: backend/app/auth.py checks its bearer tokens, and
this table does not replace it. Both follow configs/staged_water_risk.yaml: agents open or annotate a case, people decide,
and only new evidence ends a hold. The tenant is different: each server sets its own, and no request can change it.
"""

from __future__ import annotations

import os
import re
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

DEMO_TENANT = "demo"
TenantId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{1,30}$")]
NOTICE = "Demo accounts have no password, so anyone can use them. They show who does what and do not prove who you are."


class RoleId(StrEnum):
    EVERYONE = "everyone"
    ENERGY = "energy"
    OPERATOR = "operator"
    ANALYST = "analyst"
    SUPERVISOR = "supervisor"


class Permission(StrEnum):
    VIEW = "view"
    ACKNOWLEDGE = "acknowledge"
    REFER = "refer"
    FLAG_GAP = "flag_gap"
    APPROVE = "approve"
    REJECT = "reject"
    LABEL = "label_runs"
    EXPORT = "export_records"
    MCP = "use_mcp"
    LOGS = "view_logs"
    RELEASE = "release_hold"


NAMES = {
    Permission.VIEW: "View cases, ask Hydro and run a review",
    Permission.ACKNOWLEDGE: "Acknowledge a case that meets its rule",
    Permission.REFER: "Refer an intake case to a specialist",
    Permission.FLAG_GAP: "Flag a gap in a case",
    Permission.APPROVE: "Forward the agents' suggested step (approve)",
    Permission.REJECT: "Reject the agents' suggested step",
    Permission.LABEL: "Label a run good or bad",
    Permission.EXPORT: "Download receipts and handoffs",
    Permission.MCP: "Use HydroShield from another AI app (MCP)",
    Permission.LOGS: "See the event log",
    Permission.RELEASE: "Release a hold",
}


class RoleModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class RoleCard(RoleModel):
    id: RoleId
    name: str = Field(min_length=1, max_length=40)
    does: str = Field(min_length=1, max_length=200)
    may: list[Permission]

    @model_validator(mode="after")
    def limits(self):
        if Permission.VIEW not in self.may:
            raise ValueError("Every role can view.")
        if Permission.RELEASE in self.may:
            raise ValueError("The scenarios let no role release a hold. New evidence does.")
        if {Permission.ACKNOWLEDGE, Permission.APPROVE} <= set(self.may):
            raise ValueError("The person who acknowledges a case cannot approve it.")
        return self


class PermissionName(RoleModel):
    id: Permission
    name: str


class RoleMatrix(RoleModel):
    """The whole table, the role in use and the tenant."""

    roles: list[RoleCard]
    permissions: list[PermissionName]
    current: RoleId
    tenant: TenantId
    notice: str
    sign_in: bool  # Whether this service can sign anyone in.
    ends_at: int | None  # When the access token ends, in seconds since 1970. None when signed out.
    ends_others: bool  # Whether this person may sign everyone out.


_WORK = [Permission.VIEW, Permission.LABEL, Permission.MCP]
ROLES: dict[RoleId, RoleCard] = {card.id: card for card in (
    RoleCard(id=RoleId.EVERYONE, name="Everyone", does="Looks around. Cannot change anything.", may=[Permission.VIEW]),
    RoleCard(id=RoleId.ENERGY, name="Energy and control", does="Reads the sensor-feed status and plant alarms. Controls nothing and cannot decide a water case.",
             may=[Permission.VIEW, Permission.MCP, Permission.LOGS]),
    RoleCard(id=RoleId.OPERATOR, name="Operator", does="Acknowledges a case that meets the intake rule.",
             may=[*_WORK, Permission.ACKNOWLEDGE, Permission.FLAG_GAP]),
    RoleCard(id=RoleId.ANALYST, name="Water-quality analyst", does="Compares the readings, the lab result and the satellite maps.", may=_WORK),
    RoleCard(id=RoleId.SUPERVISOR, name="Supervisor", does="Approves or rejects each step and each referral.",
             may=[*_WORK, Permission.REFER, Permission.FLAG_GAP, Permission.APPROVE, Permission.REJECT, Permission.EXPORT, Permission.LOGS]),
)}


class RoleRefused(PermissionError):
    """The text is safe to show. The status is 401 when nobody is signed in, and 403 for a role without the right."""

    def __init__(self, permission: Permission, role: RoleId = RoleId.EVERYONE) -> None:
        self.status = 401 if role is RoleId.EVERYONE else 403
        able = [card.name for card in ROLES.values() if permission in card.may]
        super().__init__(f"Only this role can do that: {' or '.join(able)}. Sign in with that demo account at the top of the page." if able
                         else "No role can do that.")


def need(role: RoleId | str, permission: Permission) -> None:
    if permission not in ROLES[RoleId(role)].may:
        raise RoleRefused(permission, RoleId(role))


def tenant() -> str:
    """The server's own setting. A wrong value stops the start, so records never go to the wrong tenant."""
    value = os.getenv("HYDROSHIELD_TENANT", "").strip() or DEMO_TENANT
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", value):
        raise ValueError("HYDROSHIELD_TENANT must be 2 to 31 lowercase letters, digits or dashes, and start with a letter.")
    return value


def matrix(role: RoleId, owner: str, *, sign_in: bool, ends_at: int | None, ends_others: bool) -> RoleMatrix:
    return RoleMatrix(roles=list(ROLES.values()), permissions=[PermissionName(id=item, name=name) for item, name in NAMES.items()],
                      current=role, tenant=owner, notice=NOTICE, sign_in=sign_in, ends_at=ends_at, ends_others=ends_others)
