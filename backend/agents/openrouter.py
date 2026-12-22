"""Minimal OpenRouter client. The key is passed per call and never logged or stored here."""

from __future__ import annotations

import base64
import json
import os
import re
from time import perf_counter
from typing import Any

import httpx
from pydantic import SecretStr

from .models import PickedModel, picked

BASE_URL = "https://openrouter.ai/api/v1"
KEY_FORMAT = re.compile(r"sk-or-[A-Za-z0-9_-]{16,200}")
REASONING_OUTPUT = 4096  # Thinking counts against the output limit, so leave room for a short JSON answer.
ADVICE = {
    400: "The model or provider rejected the request.",
    401: "OpenRouter rejected the API key.",
    402: "The OpenRouter account has no credit left for this request.",
    403: "The OpenRouter account settings block this request.",
    404: "No provider for this model meets the privacy settings.",
    429: "OpenRouter is rate limiting this key. Wait, then try again.",
}
# One short list of reasons for the run record, whatever the provider calls them.
CATEGORIES = {
    "DAILY_QUOTA": "QUOTA", "NO_QUOTA": "QUOTA", "NO_CREDIT": "QUOTA", "HTTP_402": "QUOTA",
    "RATE_LIMIT": "RATE_LIMIT", "HTTP_429": "RATE_LIMIT",
    "MODEL_OVERLOADED": "OVERLOADED", "HTTP_502": "OVERLOADED", "HTTP_503": "OVERLOADED",
    "KEY_NOT_VALID": "INVALID_KEY", "KEY_NOT_ACCEPTED": "INVALID_KEY", "HTTP_401": "INVALID_KEY", "KEY_GONE": "INVALID_KEY",
    "TIMEOUT": "TIMEOUT", "HTTP_408": "TIMEOUT", "HTTP_504": "TIMEOUT", "CONNECTION_ERROR": "CONNECTION",
    "BAD_ANSWER": "BAD_ANSWER", "TOKEN_LIMIT": "TOKEN_LIMIT",
}


class ProviderError(RuntimeError):
    """A provider failure with text that is safe to show to the user."""

    def __init__(self, message: str, code: str = "PROVIDER_ERROR", status: int | None = None) -> None:
        super().__init__(message)
        self.code, self.status = code, status

    def failure(self) -> dict:
        """What a run record keeps: a fixed category and the provider's status number. Never any provider text."""
        return {"category": CATEGORIES.get(self.code, "OTHER"), "provider_status": self.status}


def parse_object(reply: httpx.Response, name: str) -> dict[str, Any]:
    try:
        payload = reply.json()
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        raise ProviderError(f"{name} returned an unreadable response.", "BAD_ANSWER", reply.status_code)
    return payload


def tool_call(call_id: object, name: object, args: object) -> dict:
    """The neutral form of a tool call. A malformed one stops the run."""
    if not (isinstance(call_id, str) and call_id and isinstance(name, str) and isinstance(args, dict)):
        raise ValueError
    return {"id": call_id, "name": name, "args": args}


class OpenRouter:
    name, url = "OpenRouter", BASE_URL
    model = PickedModel()
    fast = PickedModel()  # A picked model also does the small search calls.
    seconds = 30

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self.model = os.getenv("OPENROUTER_MODEL", "openai/gpt-4.1-mini")
        self.fast = os.getenv("OPENROUTER_FAST_MODEL") or self.model  # For the many small search calls of the research team.
        self.provider = os.getenv("OPENROUTER_PROVIDER", "azure")
        self._client = httpx.Client(base_url=self.url, timeout=self.seconds, transport=transport, trust_env=False)

    def _explain(self, reply: httpx.Response) -> tuple[str, str]:
        """A code and safe wording for a refused request. The provider's own text is never shown."""
        return (f"HTTP_{reply.status_code}",
                ADVICE.get(reply.status_code, f"{self.name} returned HTTP {reply.status_code}."))

    def _send(self, method: str, path: str, key: SecretStr, body: dict | None = None) -> dict[str, Any]:
        try:
            reply = self._client.request(
                method, path, json=body, headers={"Authorization": f"Bearer {key.get_secret_value()}"}
            )
        except httpx.TimeoutException:
            raise ProviderError(f"{self.name} took longer than {self.seconds} seconds.", "TIMEOUT") from None
        except httpx.HTTPError:
            raise ProviderError(f"Could not reach {self.name}.", "CONNECTION_ERROR") from None
        if reply.status_code != 200:
            code, text = self._explain(reply)
            raise ProviderError(text, code, reply.status_code)
        return parse_object(reply, self.name)

    def check_key(self, key: SecretStr) -> None:
        """Validate the key without spending credit."""
        self._send("GET", "/key", key)

    def choose(self, key: SecretStr, *, system: str, packet: dict, schema: dict,
               max_tokens: int = 300, images: tuple[bytes, ...] = (), fast: bool = False) -> tuple[dict, dict]:
        """Return one schema-bound choice and its usage. No tools are offered."""
        started = perf_counter()
        payload = self._send("POST", "/chat/completions", key, {
            **self._limits(max_tokens), "model": self.fast if fast else self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": self._content(packet, images)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "hydroshield_choice", "strict": True, "schema": schema},
            },
        })
        try:
            choice = payload["choices"][0]
            if choice["finish_reason"] != "stop" or choice["message"].get("tool_calls"):
                raise ValueError
            answer = json.loads(choice["message"]["content"])
            if not isinstance(answer, dict):
                raise ValueError
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            raise ProviderError("The model returned an incomplete answer.", "BAD_ANSWER") from None
        return answer, self._usage(payload, started)

    def turn(self, key: SecretStr, *, system: str, messages: list[dict], tools: list[dict], max_tokens: int) -> tuple[dict, dict]:
        """One agent step. The model has to call at least one of the offered tools."""
        sent = [{"role": "system", "content": system}]
        for item in messages:
            sent.append(item["raw"] if item["role"] == "assistant"
                        else {"role": "tool", "tool_call_id": item["id"], "content": item["text"]} if item["role"] == "tool"
                        else {"role": "user", "content": item["text"]})
        started = perf_counter()
        payload = self._send("POST", "/chat/completions", key, {
            **self._limits(max_tokens), "messages": sent,
            "tools": [{"type": "function", "function": tool} for tool in tools], "tool_choice": "required",
        })
        try:
            choice = payload["choices"][0]
            if choice["finish_reason"] not in ("tool_calls", "stop"):
                raise ValueError
            asked = choice["message"]["tool_calls"]
            calls = [tool_call(item["id"], item["function"]["name"], json.loads(item["function"]["arguments"] or "{}")) for item in asked]
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            raise ProviderError("The model returned an incomplete answer.", "BAD_ANSWER") from None
        raw = {"role": "assistant", "content": None, "tool_calls": asked}
        return {"calls": calls, "raw": raw}, self._usage(payload, started)

    @staticmethod
    def _content(packet: dict, images: tuple[bytes, ...]) -> str | list[dict]:
        text = json.dumps(packet)
        return [{"type": "text", "text": text}, *(
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{base64.b64encode(image).decode()}"}}
            for image in images)] if images else text

    def _limits(self, max_tokens: int) -> dict:
        """The model, its output limit and the privacy rules for each request."""
        choice = picked(self.name)
        if choice and choice.reasons:
            return {"model": self.model, "max_tokens": max(max_tokens, REASONING_OUTPUT), "reasoning": {"effort": "low", "exclude": True},
                    "provider": self._routing()}
        return {"model": self.model, "temperature": 0, "max_tokens": max_tokens, "provider": self._routing()}

    def _routing(self) -> dict:
        choice = picked(self.name)
        return {"only": [choice.route if choice and choice.route else self.provider], "allow_fallbacks": False, "require_parameters": True, "zdr": True, "data_collection": "deny"}

    def _usage(self, payload: dict, started: float) -> dict:
        usage = payload.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        return {
            "provider": self.name, "model": str(payload.get("model") or self.model),
            "tokens": usage.get("total_tokens"),
            "cost_usd": usage.get("cost"),
            "latency_ms": round((perf_counter() - started) * 1000),
        }
