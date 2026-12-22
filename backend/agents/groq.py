"""Groq client. It speaks the same OpenAI-style requests as OpenRouter. The key is passed per call and never logged or stored here."""

from __future__ import annotations

import os
import re
from time import sleep
from typing import Any

import httpx
from pydantic import SecretStr

from .openrouter import OpenRouter, ProviderError

KEY_FORMAT = re.compile(r"gsk_[A-Za-z0-9]{20,200}")
MIN_OUTPUT = 2048  # The model reasons before it answers, and that counts against the limit.
MAX_WAIT = 8  # Seconds. A free key allows few tokens a minute, so one short wait often helps.
ADVICE = {
    400: ("REQUEST_REJECTED", "Groq rejected the request. The key itself was not reported as wrong."),
    401: ("KEY_NOT_VALID", "Groq says this key is not valid. Copy it again or make a new one in the Groq console."),
    403: ("PROJECT_BLOCKED", "This Groq project may not use the model. Check its limits in the Groq console."),
    404: ("MODEL_NOT_FOUND", "This Groq model was not found or is not available to your key."),
    413: ("RATE_LIMIT", "This request is larger than your Groq key allows in one minute."),
    498: ("MODEL_OVERLOADED", "Groq is overloaded right now. Your key is fine. Try again in a few minutes."),
    503: ("MODEL_OVERLOADED", "Groq is overloaded right now. Your key is fine. Try again in a few minutes."),
}
BAD_OUTPUT = {"tool_use_failed", "json_validate_failed"}  # Groq's codes for an answer that broke the requested form.


def wait_seconds(reply: httpx.Response) -> int | None:
    text = reply.headers.get("Retry-After", "")
    return int(float(text)) + 1 if re.fullmatch(r"\d{1,6}(\.\d+)?", text) else None


def explain(reply: httpx.Response) -> tuple[str, str]:
    code = reply.status_code
    if code == 429:
        wait = wait_seconds(reply)
        if reply.headers.get("x-ratelimit-remaining-requests") == "0":
            return "DAILY_QUOTA", f"This Groq key has used its requests for today.{f' Try again in {-(-wait // 60)} minutes.' if wait else ''}"
        return "RATE_LIMIT", f"This Groq key has reached a limit. {f'Try again in {wait} seconds.' if wait else 'Wait a minute, then try again.'}"
    if code == 400:
        try:
            error = reply.json()["error"]["code"]
        except (ValueError, KeyError, TypeError):
            error = None
        if error in BAD_OUTPUT:
            return "BAD_ANSWER", "The model returned an answer that broke the required form."
    return ADVICE.get(code, (f"HTTP_{code}", f"Groq returned an error (HTTP {code}). Try again later."))


class Groq(OpenRouter):
    name, url = "Groq", "https://api.groq.com/openai/v1"

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        super().__init__(transport)
        self.model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
        self.fast = os.getenv("GROQ_FAST_MODEL") or self.model

    def _explain(self, reply: httpx.Response) -> tuple[str, str]:
        return explain(reply)

    def _limits(self, max_tokens: int) -> dict:
        return {"model": self.model, "temperature": 0, "max_completion_tokens": max(max_tokens, MIN_OUTPUT),
                "reasoning_effort": "low", "include_reasoning": False}

    def _send(self, method: str, path: str, key: SecretStr, body: dict | None = None) -> dict[str, Any]:
        try:
            return super()._send(method, path, key, body)
        except ProviderError as error:
            if error.code == "BAD_ANSWER" and body:  # Groq threw the model's malformed answer away. Asking once more often works, but not at temperature 0.
                return super()._send(method, path, key, {**body, "temperature": 0.3})
            wait = re.search(r"in (\d+) seconds", str(error)) if error.code == "RATE_LIMIT" else None
            if wait is None or int(wait[1]) > MAX_WAIT:
                raise
            sleep(int(wait[1]))
        return super()._send(method, path, key, body)

    def check_key(self, key: SecretStr) -> None:
        """Validate the key without using the model."""
        self._send("GET", "/models", key)

    def choose(self, key: SecretStr, *, images: tuple[bytes, ...] = (), **request: Any) -> tuple[dict, dict]:
        if images:
            raise ProviderError("This Groq model cannot read images. Use an OpenRouter or Gemini key for the image check.", "NO_IMAGES")
        return super().choose(key, **request)
