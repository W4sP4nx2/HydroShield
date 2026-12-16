"""DeepSeek client. Its API follows the same format as OpenRouter's, with a few differences.

DeepSeek processes and stores prompts in China and may train on them, so only synthetic data may be sent.
"""

from __future__ import annotations

import os
import re

import httpx
from pydantic import SecretStr

from .openrouter import OpenRouter, ProviderError

# DeepSeek does not document its key format. Keys made so far have this one, and no other provider here shares it.
KEY_FORMAT = re.compile(r"sk-[0-9a-f]{32}")


class DeepSeek(OpenRouter):
    name = "DeepSeek"
    base_url = "https://api.deepseek.com"
    advice = {
        400: "DeepSeek rejected the request.",
        401: "DeepSeek rejected the API key.",
        402: "The DeepSeek account has no balance left. Top it up, then try again.",
        422: "DeepSeek rejected the request.",
        429: "DeepSeek is rate limiting this account. Wait, then try again.",
        503: "DeepSeek is overloaded. Try again in a minute.",
    }

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self.model = os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
        self._connect(transport)

    def check_key(self, key: SecretStr) -> None:
        """Read the balance, which generates nothing."""
        if self._send("GET", "/user/balance", key).get("is_available") is not True:
            raise ProviderError(self.advice[402], "NO_CREDIT")

    def choose(self, key: SecretStr, *, system: str, packet: dict, schema: dict,
               max_tokens: int = 300, images: tuple[bytes, ...] = ()) -> tuple[dict, dict]:
        """DeepSeek has no fixed-schema answers, so the model must call one tool whose arguments are the answer."""
        tool = {"name": "answer", "description": "Give your answer.", "parameters": schema}
        message = {"role": "user", "text": self._content(packet, images)}
        reply, usage = self.turn(key, system=system, messages=[message], tools=[tool], max_tokens=max_tokens)
        if len(reply["calls"]) != 1 or reply["calls"][0]["name"] != "answer":
            raise ProviderError("The model returned an incomplete answer.", "BAD_ANSWER")
        return reply["calls"][0]["args"], usage

    def _extras(self) -> dict:
        return {"thinking": {"type": "disabled"}}  # A forced tool call is refused while thinking is on.
