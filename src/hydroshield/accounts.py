"""What a person may set on the Account page: a display name, a language and whether the bell shows a count.

No email address, password, birth year or gender is asked for or accepted. Many people share a demo account, so the settings belong to
one browser: nobody sees a name that somebody else typed.
"""

from __future__ import annotations

import hashlib
import unicodedata
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, ValidationError

from .roles import RoleId, RoleModel, TenantId
from .sessions import MAX_SECONDS, Claims, Sessions


def _alias(value: str) -> str:
    value = value.strip()
    if "@" in value:
        raise ValueError("Use an alias, not an email address.")
    if any(unicodedata.category(letter).startswith("C") for letter in value):
        raise ValueError("Use letters, digits and spaces only.")
    return value


class AccountSettings(RoleModel):
    """An empty name shows the role instead."""

    display_name: Annotated[str, Field(max_length=40), AfterValidator(_alias)] = ""
    language: Literal["en", "pt-BR", "th"] = "en"
    notifications: bool = True


class AccountView(RoleModel):
    account: str
    role: RoleId
    tenant: TenantId
    settings: AccountSettings
    saved: bool
    linked_accounts: list[str] = Field(max_length=0)  # The demo links no other service.


class Accounts:
    """Kept beside the sessions, for eight hours after the last change."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    @staticmethod
    def _name(claims: Claims, browser: str) -> str:
        return f"account:{claims.sub}:{hashlib.sha256(browser.encode()).hexdigest()[:32]}"

    def read(self, claims: Claims, browser: str) -> AccountView:
        try:
            found = AccountSettings.model_validate_json(self._sessions.read(self._name(claims, browser)) or "")
        except ValidationError:
            found = None
        return self._view(claims, found)

    def save(self, claims: Claims, browser: str, settings: AccountSettings) -> AccountView:
        self._sessions.keep(self._name(claims, browser), settings.model_dump_json(), MAX_SECONDS)
        return self._view(claims, settings)

    def reset(self, claims: Claims, browser: str) -> AccountView:
        self._sessions.keep(self._name(claims, browser), None, 0)
        return self._view(claims, None)

    @staticmethod
    def _view(claims: Claims, settings: AccountSettings | None) -> AccountView:
        return AccountView(account=claims.sub, role=claims.role, tenant=claims.tenant, settings=settings or AccountSettings(),
                           saved=settings is not None, linked_accounts=[])
