"""AI keys from the environment or a local .env file, and the rules for using them on a public site.

A key is a SecretStr from the moment it is read, so printing, logging or an error shows only stars.
Run `python -m backend.agents.settings` to see which names are set. It never shows a value.
"""

from __future__ import annotations

import hmac
import ipaddress
import os
import stat
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from . import own_model
from .http_input import RequestError

ROOT = Path(__file__).resolve().parents[2]
NAMES = {"OpenRouter": "openrouter_api_key", "Gemini": "gemini_api_key", "Groq": "groq_api_key"}
MIN_TOKEN = 24
UNCOUNTED = 4000  # Tokens to assume when a provider does not report them.
CLIENTS = 1000


class Settings(BaseSettings):
    """Values from the environment win over the .env file. Errors never repeat what was typed."""

    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True, env_ignore_empty=True, frozen=True)

    openrouter_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    redis_url: SecretStr | None = None  # Only for a check from your own computer. The local demo keeps its records in SQLite.
    hydroshield_ai_provider: Literal["openrouter", "gemini", "groq", "own"] | None = None
    hydroshield_llm_url: str | None = None  # A model on the owner's own server. It comes before a paid key, unless a provider is named.
    hydroshield_llm_model: str | None = None
    hydroshield_llm_fast_model: str | None = None
    hydroshield_llm_token: SecretStr | None = None
    hydroshield_allow_server_key: bool = False
    hydroshield_access_token: SecretStr | None = None
    hydroshield_server_key_calls_per_hour: int = Field(default=20, ge=1)
    hydroshield_server_key_tokens_per_day: int = Field(default=100_000, ge=1)

    @model_validator(mode="after")
    def own_server(self):
        if self.hydroshield_llm_url:
            if not self.hydroshield_llm_model:
                raise ValueError("HYDROSHIELD_LLM_URL also needs HYDROSHIELD_LLM_MODEL.")
            own_model.checked_address(self.hydroshield_llm_url, self.hydroshield_llm_token)
        return self

    def own_key(self) -> SecretStr:
        return self.hydroshield_llm_token or own_model.LOCAL_KEY

    def names_set(self) -> list[str]:
        return [name.upper() for name in NAMES.values() if getattr(self, name)]

    def chosen(self) -> tuple[str, SecretStr] | None:
        """The provider and key to use: the preferred one, or the first that is set."""
        found = {name: key for name, field in NAMES.items() if (key := getattr(self, field))}
        if self.hydroshield_llm_url and self.hydroshield_ai_provider in (None, "own"):
            return own_model.NAME, self.own_key()
        for name, key in found.items():
            if name.lower() == self.hydroshield_ai_provider:
                return name, key
        return next(iter(found.items()), None)


def env_file() -> Path | None:
    """The local .env file. HYDROSHIELD_ENV_FILE names another one, and an empty value turns it off."""
    named = os.getenv("HYDROSHIELD_ENV_FILE")
    if named == "" or os.getenv("VERCEL"):
        return None
    path = Path(named) if named else ROOT / ".env"
    return path if path.is_file() else None


def read_settings() -> Settings:
    return Settings(_env_file=env_file())


def open_to_others(path: Path | None) -> bool:
    return bool(path) and bool(stat.S_IMODE(path.stat().st_mode) & 0o077)


def is_public(header_mode: bool, extra_hosts: tuple[str, ...]) -> bool:
    """True when people other than the owner could reach this service. When unsure, it counts as public."""
    if header_mode or extra_hosts or os.getenv("VERCEL") or os.getenv("RAILWAY_ENVIRONMENT"):
        return True
    host = os.getenv("HYDROSHIELD_AGENT_BIND", "127.0.0.1:8790").rpartition(":")[0].strip("[]")
    try:
        loopback = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = False
    return not loopback and os.getenv("HYDROSHIELD_PRIVATE_NETWORK") != "1"


class ServerKey:
    """The key of whoever runs the service. On a public site it needs a switch, an access token and limits."""

    def __init__(self, settings: Settings, public: bool, usable: Callable[[str, SecretStr], bool],
                 now: Callable[[], float] = monotonic) -> None:
        self._settings, self._now, self._lock = settings, now, Lock()
        self._token = settings.hydroshield_access_token
        self._calls: dict[str, deque[float]] = {}
        self._day, self._tokens = "", 0
        self.public = public
        found = settings.chosen()
        self.unknown = found[0] if found and not usable(*found) else None
        strong = self._token is not None and len(self._token.get_secret_value()) >= MIN_TOKEN
        allowed = not public or (settings.hydroshield_allow_server_key and strong)
        self._key = found[1] if found and allowed and not self.unknown else None

    @property
    def mode(self) -> Literal["OFF", "LOCAL", "ACCESS_TOKEN"]:
        return "OFF" if self._key is None else "ACCESS_TOKEN" if self.public else "LOCAL"

    def key(self, token: str | None) -> SecretStr | None:
        """The key, if this request may use it. Without a token a public visitor simply has no server key."""
        if self._key is None or not self.public:
            return self._key
        if token is None:
            return None
        if not hmac.compare_digest(token.encode(), self._token.get_secret_value().encode()):
            raise RequestError(401, "The access token is not right.")
        return self._key

    def spend(self, key: SecretStr, client: str) -> None:
        """Before a public request that uses this key: check the caller's hourly limit and the daily token cap."""
        if key is not self._key or not self.public:
            return
        now = self._now()
        with self._lock:
            self._roll()
            if self._tokens >= self._settings.hydroshield_server_key_tokens_per_day:
                raise RequestError(429, "The daily AI limit of this site is used up. Use your own key, or try again tomorrow.")
            self._calls = {name: calls for name, calls in self._calls.items() if now - calls[-1] < 3600}
            if client not in self._calls and len(self._calls) >= CLIENTS:
                raise RequestError(429, "This site is busy. Use your own key, or try again later.")
            calls = self._calls.setdefault(client, deque())
            while calls and now - calls[0] >= 3600:
                calls.popleft()
            if len(calls) >= self._settings.hydroshield_server_key_calls_per_hour:
                raise RequestError(429, "You reached this site's hourly AI limit. Use your own key, or try again later.")
            calls.append(now)

    def used(self, key: SecretStr, tokens: int | None) -> None:
        """Count what each call cost, also when it failed."""
        if key is self._key and self.public:
            with self._lock:
                self._roll()
                self._tokens += UNCOUNTED if tokens is None else tokens

    def _roll(self) -> None:
        today = datetime.now(UTC).date().isoformat()
        if today != self._day:
            self._day, self._tokens = today, 0


def main() -> None:
    path, settings = env_file(), read_settings()
    chosen = settings.chosen()
    print(f"   AI keys set          {', '.join(settings.names_set()) or 'none, so paste one on the page or use the fixed rules'}")
    if path and path.stat().st_size and not chosen:
        wanted = ", ".join(f"{name.upper()}=" for name in NAMES.values())
        print(f"   NOTE: your .env file has text, but no line starts with a name that works: {wanted}")
    if chosen:
        print(f"   AI provider in use   {chosen[0]}{f', model {settings.hydroshield_llm_model}' if chosen[0] == own_model.NAME else ''}")
    if open_to_others(path):
        print("   WARNING: other people on this computer can read your .env file. Run: chmod 600 .env")


if __name__ == "__main__":
    main()
