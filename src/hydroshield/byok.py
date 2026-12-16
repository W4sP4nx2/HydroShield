"""Bring-your-own-key OpenRouter checks for the synthetic product demo.

The key is supplied for one call at a time and is never stored or logged here.
Only validated fields are returned. Model output stays advisory: it can order two
fixed synthetic facts or pick one fixed review focus. It cannot change a case
decision, and a failed check falls back to the deterministic default.
"""

from __future__ import annotations

import json
import re
from time import perf_counter
from typing import Literal

import httpx
from pydantic import ValidationError

from .cli.openrouter_smoke import (
    BASE_URL,
    DEFAULT_MODEL,
    DEFAULT_PROVIDER,
    FREE_FIXTURE_MODEL,
    CoverageOrder,
    Summary,
    request_body,
)
from .public_indicator_advisory import (
    DEFAULT_FOCUS,
    MAX_REPLY_CHARS,
    FocusResponse,
    _request_body as focus_request_body,
    _unique_object,
)

Route = Literal["strict", "free"]
KEY_PATTERN = re.compile(r"sk-or-[A-Za-z0-9_-]{16,200}")
DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}")
TIMEOUT_SECONDS = 15.0
HINTS = {
    401: "OpenRouter did not accept this key. Check that it is active and copied in full.",
    402: "The key has no credit left. Add credit at openrouter.ai, then try again.",
    403: "The key's account or routing rules refused this request.",
    404: "No provider that meets the privacy settings is available for this model.",
    408: "OpenRouter timed out. Try again.",
    429: "The key hit a rate limit. Wait a minute before trying again.",
}


class ByokFailure(Exception):
    """A failure that is safe to show: it never carries provider text or the key."""

    def __init__(self, reason: str, hint: str) -> None:
        super().__init__(reason)
        self.reason = reason
        self.hint = hint


def _flatten(body: dict) -> dict:
    """Move the OpenAI SDK's extra_body fields to the top level of a raw request."""
    body = dict(body)
    body.update(body.pop("extra_body", {}))
    return body


class OpenRouterByok:
    """Make bounded OpenRouter calls with a key supplied for one request."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport

    def _send(self, key: str, method: str, path: str, body: dict | None = None) -> dict:
        if KEY_PATTERN.fullmatch(key) is None:
            raise ByokFailure("INVALID_KEY_FORMAT", "This is not a complete OpenRouter key. Copy it again in full.")
        try:
            with httpx.Client(
                base_url=BASE_URL, transport=self._transport, timeout=TIMEOUT_SECONDS,
                follow_redirects=False, trust_env=False, headers={"Authorization": f"Bearer {key}"},
            ) as client:
                response = client.request(method, path, json=body)
        except httpx.TimeoutException:
            raise ByokFailure("TIMEOUT", HINTS[408]) from None
        except httpx.HTTPError:
            raise ByokFailure("CONNECTION_ERROR", "The server could not reach OpenRouter.") from None
        if response.status_code != 200:
            hint = HINTS.get(response.status_code, "OpenRouter returned an error. Check its status page and try again.")
            raise ByokFailure(f"HTTP_{response.status_code}", hint)
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            raise ByokFailure("INVALID_RESPONSE", "OpenRouter returned an unexpected response.")
        return payload

    @staticmethod
    def _content(payload: dict, *, model: str | None, provider: str | None) -> str:
        if model is not None and payload.get("model") != model:
            raise ByokFailure("UNVERIFIED_ROUTE", "OpenRouter served a different model than the pinned route.")
        reported = payload.get("provider")
        if provider is not None and (not isinstance(reported, str) or reported.casefold() != provider):
            raise ByokFailure("UNVERIFIED_ROUTE", "OpenRouter served a different provider than the pinned route.")
        choices = payload.get("choices")
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise ByokFailure("CHOICE_COUNT", "OpenRouter did not return exactly one answer.")
        message = choices[0].get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if (
            not isinstance(message, dict)
            or choices[0].get("finish_reason") != "stop"
            or message.get("role") != "assistant"
            or not isinstance(content, str)
            or not 0 < len(content) <= MAX_REPLY_CHARS
            or message.get("refusal")
            or message.get("tool_calls")
            or message.get("function_call")
        ):
            raise ByokFailure("INCOMPLETE_OR_REFUSED", "The model did not return a complete answer.")
        return content

    @staticmethod
    def _meta(payload: dict, started: float) -> dict:
        usage = payload.get("usage")
        tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        model, provider = payload.get("model"), payload.get("provider")
        return {
            "resolved_model": model if isinstance(model, str) and len(model) <= 120 else None,
            "reported_provider": provider if isinstance(provider, str) and len(provider) <= 80 else None,
            "total_tokens": tokens if isinstance(tokens, int) and not isinstance(tokens, bool) else None,
            "latency_ms": round((perf_counter() - started) * 1000),
        }

    def smoke(self, key: str, route: Route) -> dict:
        """Send the fixed synthetic coverage request and validate the answer."""
        free = route == "free"
        body = request_body(DEFAULT_MODEL, DEFAULT_PROVIDER, free_fixture=free, fact_order=not free)
        started = perf_counter()
        payload = self._send(key, "POST", "/chat/completions", _flatten(body))
        content = self._content(
            payload, model=None if free else DEFAULT_MODEL, provider=None if free else DEFAULT_PROVIDER)
        try:
            result = Summary.model_validate_json(content) if free else CoverageOrder.model_validate_json(content).render()
        except ValidationError:
            raise ByokFailure("INVALID_SCHEMA", "The model's answer did not match the fixed schema.") from None
        return {"route": route, "requested_model": FREE_FIXTURE_MODEL if free else DEFAULT_MODEL,
                "zero_data_retention_required": not free, "summary": result.summary,
                "source_id": result.source_id, **self._meta(payload, started)}

    def review_focus(self, key: str, packet_sha256: str) -> dict:
        """Ask for one fixed review focus. Fall back to the local default on any failure."""
        if DIGEST_PATTERN.fullmatch(packet_sha256 or "") is None:
            raise ByokFailure("INVALID_PACKET_SHA256", "The public study digest is invalid.")
        fallback = {"status": "FALLBACK", "focus": DEFAULT_FOCUS, "packet_sha256": packet_sha256}
        started = perf_counter()
        try:
            payload = self._send(key, "POST", "/chat/completions", _flatten(focus_request_body(packet_sha256, study=True)))
            content = self._content(payload, model=DEFAULT_MODEL, provider=DEFAULT_PROVIDER)
            response = FocusResponse.model_validate(json.loads(content, object_pairs_hook=_unique_object))
        except ByokFailure as failure:
            return {**fallback, "reason": failure.reason, "hint": failure.hint}
        except (ValueError, RecursionError):
            return {**fallback, "reason": "INVALID_SCHEMA", "hint": "The model's answer did not match the fixed options."}
        if response.packet_sha256 != packet_sha256:
            return {**fallback, "reason": "PACKET_MISMATCH", "hint": "The model changed the study digest."}
        return {"status": "ACCEPTED", "focus": response.focus, "reason": "VALIDATED_FOCUS",
                "packet_sha256": packet_sha256, **self._meta(payload, started)}
