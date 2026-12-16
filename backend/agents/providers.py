"""Pick OpenRouter or Gemini from the format of the caller's key."""

from __future__ import annotations

import httpx

from . import gemini, openrouter
from .openrouter import ProviderError

KEY_HELP = "Paste an OpenRouter key (starts with sk-or-) or a Gemini key (starts with AQ. or AIza)."


class Providers:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self.openrouter = openrouter.OpenRouter(transport)
        self.gemini = gemini.Gemini(transport)

    def find(self, key: str) -> openrouter.OpenRouter | gemini.Gemini | None:
        if openrouter.KEY_FORMAT.fullmatch(key):
            return self.openrouter
        return self.gemini if gemini.KEY_FORMAT.fullmatch(key) else None

    def _for(self, key: str) -> openrouter.OpenRouter | gemini.Gemini:
        # A key is only ever sent to the company that issued it.
        if (client := self.find(key)) is None:
            raise ProviderError(KEY_HELP)
        return client

    def check_key(self, key: str) -> None:
        self._for(key).check_key(key)

    def choose(self, key: str, **request: object) -> tuple[dict, dict]:
        return self._for(key).choose(key, **request)

    def describe(self, key: str | None) -> dict:
        client = self.find(key) if key else None
        return {"provider": client.name if client else None, "model": client.model if client else None}

    def options(self) -> list[dict]:
        return [{"provider": item.name, "model": item.model} for item in (self.openrouter, self.gemini)]
