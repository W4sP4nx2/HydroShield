"""Pick OpenRouter, Gemini or DeepSeek from the format of the caller's key."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from collections.abc import Callable
from time import perf_counter

import httpx
from pydantic import SecretStr

from . import deepseek, gemini, openrouter
from .cache import BoundedCache
from .openrouter import ProviderError

KEY_HELP = "Paste an OpenRouter key (starts with sk-or-), a Gemini key (starts with AQ. or AIza) or a DeepSeek key (sk- and 32 characters)."
Client = openrouter.OpenRouter | gemini.Gemini | deepseek.DeepSeek


class Providers:
    def __init__(self, transport: httpx.BaseTransport | None = None,
                 on_call: Callable[[str, dict | None, dict | None, int], None] = lambda *call: None) -> None:
        self._on_call = on_call
        self.on_spend: Callable[[SecretStr, int | None], None] = lambda key, tokens: None
        self.openrouter = openrouter.OpenRouter(transport)
        self.gemini = gemini.Gemini(transport)
        self.deepseek = deepseek.DeepSeek(transport)
        # Answers are kept under a keyed hash, so neither a key nor a question can be read back from the cache names.
        self._secret = secrets.token_bytes(32)
        self.answers = BoundedCache(items=128, max_bytes=1_000_000, seconds=600)

    def find(self, key: SecretStr) -> Client | None:
        for client, pattern in ((self.openrouter, openrouter.KEY_FORMAT), (self.gemini, gemini.KEY_FORMAT),
                                (self.deepseek, deepseek.KEY_FORMAT)):
            if pattern.fullmatch(key.get_secret_value()):
                return client
        return None

    def _for(self, key: SecretStr) -> Client:
        # A key is only ever sent to the company that issued it.
        if (client := self.find(key)) is None:
            raise ProviderError(KEY_HELP)
        return client

    def check_key(self, key: SecretStr) -> None:
        self._for(key).check_key(key)

    def _tag(self, text: str) -> str:
        return hmac.new(self._secret, text.encode(), hashlib.sha256).hexdigest()

    def choose(self, key: SecretStr, *, reuse: bool = False, **request: object) -> tuple[dict, dict]:
        """Ask the model. With `reuse`, the same request with the same key within 10 minutes gets the same answer."""
        client = self._for(key)
        return self._reused(client, "choose", key, request) if reuse else self._counted(client, "choose", key, request)

    def turn(self, key: SecretStr, **request: object) -> tuple[dict, dict]:
        """One step of an agent: the model must call at least one of the offered tools. Repeats are reused, as in `choose`."""
        return self._reused(self._for(key), "turn", key, request)

    def _reused(self, client: Client, method: str, key: SecretStr, request: dict) -> tuple[dict, dict]:
        name = (self._tag(key.get_secret_value()), self._tag(json.dumps([client.model, method, request], sort_keys=True)))
        if (saved := self.answers.get(name)) is not None:
            answer, usage = json.loads(saved)
            return answer, {**usage, "tokens": 0, "cost_usd": 0.0, "latency_ms": 0, "cached": True}
        answer, usage = self._counted(client, method, key, request)
        saved = json.dumps([answer, usage])
        self.answers.put(name, saved, len(saved))
        return answer, usage

    def _counted(self, client: Client, method: str, key: SecretStr, request: dict) -> tuple[dict, dict]:
        """Report each real call: the provider, its token count or a failure category, and the time."""
        started, usage, failure = perf_counter(), None, None
        try:
            answer, usage = getattr(client, method)(key, **request)
            return answer, usage
        except ProviderError as error:
            failure = error.failure()
            raise
        finally:
            if usage or failure:
                self._on_call(client.name, usage, failure, round((perf_counter() - started) * 1000))
                self.on_spend(key, usage and usage["tokens"])

    def forget(self, key: SecretStr) -> None:
        """Remove every answer that this key paid for."""
        tag = self._tag(key.get_secret_value())
        self.answers.drop(lambda name: name[0] == tag)

    def describe(self, key: SecretStr | None) -> dict:
        client = self.find(key) if key else None
        return {"provider": client.name if client else None, "model": client.model if client else None}

    def options(self) -> list[dict]:
        return [{"provider": item.name, "model": item.model} for item in (self.openrouter, self.gemini, self.deepseek)]
