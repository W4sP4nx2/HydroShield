"""Minimal Gemini client (Interactions API). The key is passed per call and never logged or stored here."""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import secrets
from time import monotonic, perf_counter, sleep
from typing import Any

import httpx
from pydantic import SecretStr

from .models import PickedModel
from .openrouter import ProviderError, parse_object, tool_call

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
LOG = logging.getLogger("hydroshield.agents")
API_REVISION = "2026-05-20"
KEY_FORMAT = re.compile(r"AIza[A-Za-z0-9_-]{30,60}|AQ\.[A-Za-z0-9_.-]{20,200}")
MIN_OUTPUT = 4096  # Thinking tokens may count against the limit, so leave room for a short JSON answer.
BUDGET_SECONDS = 25  # For one call. The review starts no new call after 30 seconds, and the hosted function stops at 60.
MAX_WAIT, TRIES = 5, 2
RETRY = re.compile(r'"retrydelay": "(\d+)(?:\.\d+)?s"')


def explain(reply: httpx.Response) -> tuple[str, str, int | None]:
    """Turn a Gemini error into a code, safe wording and a wait in seconds. Google's own text is never shown."""
    code = reply.status_code
    try:
        text = json.dumps(reply.json()).lower()
    except ValueError:
        text = ""
    found = RETRY.search(text)
    header = reply.headers.get("Retry-After", "")
    wait = int(header) if header.isdigit() else int(found[1]) if found else None
    if "api_key_invalid" in text or "api key not valid" in text:
        return "KEY_NOT_VALID", "Google says this Gemini key is not valid. Copy it again or make a new one in Google AI Studio.", None
    if "service_disabled" in text or "has not been used in project" in text:
        return "API_NOT_ENABLED", "The Gemini API is not turned on for this key's Google project.", None
    if "location is not supported" in text:
        return "REGION_NOT_SUPPORTED", "Google does not offer this Gemini access in the server's region.", None
    if code == 400:
        return "REQUEST_REJECTED", "Gemini rejected the request. The key itself was not reported as wrong.", None
    if code == 401:
        return "KEY_NOT_ACCEPTED", "Gemini did not accept this key. A new key can take a minute to start working.", None
    if code == 402:
        return "NO_CREDIT", "The Google project has no prepaid credit left.", None
    if code == 403:
        return "PROJECT_BLOCKED", "Google blocked this key's project. Check its status and billing in Google AI Studio.", None
    if code == 404:
        return "MODEL_NOT_FOUND", "This Gemini model was not found or is not available to your key.", None
    if code == 429:
        if re.search(r'limit: 0\b|"quotavalue": "0"', text):
            return "NO_QUOTA", "This key's project has no quota for the model. Turn on billing or use another project.", None
        if "perday" in text or "per day" in text:
            return "DAILY_QUOTA", "This key's project has used its Gemini quota for today.", None
        when = f"Try again in {wait} seconds." if wait else "Wait a minute, then try again."
        return "RATE_LIMIT", f"This key's project has reached a Gemini limit. {when}", wait
    if code == 503:
        return "MODEL_OVERLOADED", "Google's Gemini models are overloaded right now. Your key is fine. Try again in a few minutes.", wait
    return f"HTTP_{code}", f"Gemini returned an error (HTTP {code}). Try again later.", wait


SCHEMA_WORDS = {"type", "properties", "required", "items", "enum", "description"}


def simple_schema(schema: dict) -> dict:
    """Gemini reads part of JSON Schema. The full limits are checked again when the tool runs."""
    kept = {name: value for name, value in schema.items() if name in SCHEMA_WORDS}
    if "properties" in kept:
        kept["properties"] = {name: simple_schema(value) for name, value in kept["properties"].items()}
    if "items" in kept:
        kept["items"] = simple_schema(kept["items"])
    return kept


class Gemini:
    name = "Gemini"
    provider = "google"
    model = PickedModel()
    fast = PickedModel()  # A picked model also does the small search calls.

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self.model = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")
        self.backup = os.getenv("GEMINI_BACKUP_MODEL", "gemini-3.8-flash")  # Used only when the first is overloaded.
        self.fast = os.getenv("GEMINI_FAST_MODEL") or self.model  # For the many small search calls of the research team.
        self._client = httpx.Client(base_url=BASE_URL, transport=transport, trust_env=False)

    def _once(self, method: str, path: str, key: SecretStr, body: dict | None, timeout: float) -> httpx.Response:
        try:
            return self._client.request(method, path, json=body, timeout=timeout,
                                        headers={"x-goog-api-key": key.get_secret_value(), "Api-Revision": API_REVISION})
        except httpx.TimeoutException:
            raise ProviderError(f"Gemini did not answer within {BUDGET_SECONDS} seconds.", "TIMEOUT") from None
        except httpx.HTTPError:
            raise ProviderError("Could not reach Gemini.", "CONNECTION_ERROR") from None

    def _send(self, method: str, path: str, key: SecretStr, body: dict | None = None, first: str | None = None) -> dict[str, Any]:
        """Retry short limits and overload with growing waits, then try the backup model."""
        end = monotonic() + BUDGET_SECONDS
        models = list(dict.fromkeys([first or self.model, self.backup])) if body else [self.model]
        failure = ProviderError("Gemini is not available.", "NOT_AVAILABLE")
        for model in models:
            for attempt in range(TRIES):
                reply = self._once(method, path, key, {**body, "model": model} if body else None,
                                   max(1.0, end - monotonic()))
                if reply.status_code == 200:
                    return parse_object(reply, self.name)
                code, message, wait = explain(reply)
                LOG.info(json.dumps({"event": "gemini_error", "status": reply.status_code, "code": code, "model": model}))
                failure = ProviderError(message, code, reply.status_code)
                if code not in ("RATE_LIMIT", "MODEL_OVERLOADED"):
                    raise failure
                pause = wait if wait is not None else 2 ** attempt + secrets.randbelow(500) / 1000
                if pause > MAX_WAIT or monotonic() + pause + 2 > end:
                    break
                if attempt + 1 < TRIES or (code == "MODEL_OVERLOADED" and model != models[-1]):
                    sleep(pause)
            if failure.code != "MODEL_OVERLOADED":
                break
        raise failure

    def check_key(self, key: SecretStr) -> None:
        """Validate the key without generating anything."""
        self._send("GET", f"/models/{self.model}", key)

    def choose(self, key: SecretStr, *, system: str, packet: dict, schema: dict, max_tokens: int = 300,
               images: tuple[bytes, ...] = (), fast: bool = False) -> tuple[dict, dict]:
        """Return one schema-bound choice and its usage. No tools are offered and nothing is stored."""
        started = perf_counter()
        payload = self._send("POST", "/interactions", key, {
            "store": False,
            "system_instruction": system,
            "input": [{"type": "text", "text": json.dumps(packet)}, *(
                {"type": "image", "mime_type": "image/png", "data": base64.b64encode(image).decode()}
                for image in images)],
            "response_format": {"type": "text", "mime_type": "application/json", "schema": schema},
            "generation_config": {"thinking_level": "low", "max_output_tokens": max(MIN_OUTPUT, max_tokens)},
        }, self.fast if fast else None)
        try:
            if payload["status"] != "completed":
                raise ValueError
            (step,) = [step for step in payload["steps"] if step["type"] == "model_output"]
            answer = json.loads("".join(part["text"] for part in step["content"] if part["type"] == "text"))
            if not isinstance(answer, dict):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise ProviderError("The model returned an incomplete answer.", "BAD_ANSWER") from None
        return answer, self._usage(payload, started)

    def turn(self, key: SecretStr, *, system: str, messages: list[dict], tools: list[dict], max_tokens: int) -> tuple[dict, dict]:
        """One agent step. The model has to call at least one of the offered tools. Nothing is stored at Google."""
        sent = []
        for item in messages:
            if item["role"] == "assistant":
                sent += item["raw"]  # Google wants its own steps back exactly as it sent them.
            elif item["role"] == "tool":
                sent.append({"type": "function_result", "name": item["name"], "call_id": item["id"],
                             "result": [{"type": "text", "text": item["text"]}]})
            else:
                sent.append({"type": "user_input", "content": [{"type": "text", "text": item["text"]}]})
        started = perf_counter()
        payload = self._send("POST", "/interactions", key, {
            "store": False, "system_instruction": system, "input": sent,
            "tools": [{"type": "function", "name": tool["name"], "description": tool["description"],
                       "parameters": simple_schema(tool["parameters"])} for tool in tools],
            "generation_config": {"thinking_level": "low", "max_output_tokens": max(MIN_OUTPUT, max_tokens), "tool_choice": "any"},
        })
        try:
            if payload["status"] not in ("completed", "requires_action"):
                raise ValueError
            calls = [tool_call(step["id"], step["name"], step["arguments"]) for step in payload["steps"] if step["type"] == "function_call"]
        except (KeyError, TypeError, ValueError):
            raise ProviderError("The model returned an incomplete answer.", "BAD_ANSWER") from None
        return {"calls": calls, "raw": payload["steps"]}, self._usage(payload, started)

    def _usage(self, payload: dict, started: float) -> dict:
        usage = payload.get("usage")
        return {
            "provider": self.name, "model": str(payload.get("model") or self.model),
            "tokens": usage.get("total_tokens") if isinstance(usage, dict) else None,
            "cost_usd": None, "latency_ms": round((perf_counter() - started) * 1000),
        }
