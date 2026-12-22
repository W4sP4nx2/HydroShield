"""A model on a server that the owner runs, such as Ollama on this computer or on a rented GPU server.

The idea of one private model behind the chat follows Akamai's sample akamai-functions-llm-chatbot. No code comes from it, because it has
no license. Its server answers anyone over plain http. This client takes http only on this computer. Any other server needs https and a token.
"""

from __future__ import annotations

import ipaddress
import re
import secrets
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

from .openrouter import OpenRouter, ProviderError

NAME = "Own server"
MIN_TOKEN = 24
LOCAL_KEY = SecretStr(secrets.token_urlsafe(32))  # Stands for the local model, which has no key. New in each process.
ADVICE = {
    401: ("KEY_NOT_ACCEPTED", "The model server did not accept its token."),
    403: ("KEY_NOT_ACCEPTED", "The model server did not accept its token."),
    404: ("MODEL_NOT_FOUND", "The model server does not have this model."),
    429: ("RATE_LIMIT", "The model server is busy. Try again in a minute."),
    503: ("MODEL_OVERLOADED", "The model server is busy. Try again in a minute."),
}


def checked_address(text: str, token: SecretStr | None) -> str:
    """The server's address without its last slash. The errors never repeat it."""
    parts = urlsplit(text.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("HYDROSHIELD_LLM_URL must be an address such as http://127.0.0.1:11434/v1")
    try:
        here = parts.hostname == "localhost" or ipaddress.ip_address(parts.hostname).is_loopback
    except ValueError:
        here = False
    if not here and parts.scheme != "https":
        raise ValueError("HYDROSHIELD_LLM_URL needs https, unless the model runs on this computer.")
    if not here and (token is None or len(token.get_secret_value()) < MIN_TOKEN):
        raise ValueError(f"A model on another server needs HYDROSHIELD_LLM_TOKEN with at least {MIN_TOKEN} characters.")
    if token is not None and not re.fullmatch(r"[\x21-\x7e]+", token.get_secret_value()):
        raise ValueError("HYDROSHIELD_LLM_TOKEN may hold only plain characters without spaces.")
    return text.strip().rstrip("/")


class OwnModel(OpenRouter):
    name = NAME
    seconds = 60  # A small server is slower than a paid service.

    def __init__(self, url: str, model: str, fast: str | None = None, transport: httpx.BaseTransport | None = None) -> None:
        self.model, self.fast = model, fast or model
        self._client = httpx.Client(base_url=url, timeout=self.seconds, transport=transport, trust_env=False)

    def _explain(self, reply: httpx.Response) -> tuple[str, str]:
        code = reply.status_code
        return ADVICE.get(code, (f"HTTP_{code}", f"The model server returned an error (HTTP {code})."))

    def _limits(self, max_tokens: int) -> dict:
        return {"model": self.model, "temperature": 0, "max_tokens": max_tokens, "reasoning_effort": "none"}  # Thinking would use up the short answer.

    def check_key(self, key: SecretStr) -> None:
        self._send("GET", "/models", key)

    def choose(self, key: SecretStr, *, images: tuple[bytes, ...] = (), **request: Any) -> tuple[dict, dict]:
        if images:
            raise ProviderError("The model server is not set up for images. Use an OpenRouter or Gemini key for the image check.", "NO_IMAGES")
        return super().choose(key, **request)
