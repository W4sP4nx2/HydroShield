"""Choose a review focus from fixed public indicator gaps with no action authority."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict

from .cli.openrouter_smoke import BASE_URL, DEFAULT_MODEL, DEFAULT_PROVIDER

if TYPE_CHECKING:
    from openai import OpenAI


Focus = Literal["nasa_rainfall", "water_quality", "flood_model", "buoy_transfer"]
DEFAULT_FOCUS: Focus = "flood_model"
PUBLIC_GAPS: tuple[tuple[Focus, str], ...] = (
    ("nasa_rainfall", "context_only"),
    ("water_quality", "no_demonstrated_gain"),
    ("flood_model", "event_extent_unverified"),
)
MAX_REPLY_CHARS = 512
STUDY_GAPS = PUBLIC_GAPS + (("buoy_transfer", "site_unresolved_and_low_rise_detection"),)


class FocusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    packet_sha256: str
    focus: Focus


def _request_body(packet_sha256: str, *, study: bool = False) -> dict:
    gaps = STUDY_GAPS if study else PUBLIC_GAPS
    schema = FocusResponse.model_json_schema()
    schema["properties"]["packet_sha256"]["enum"] = [packet_sha256]
    schema["properties"]["focus"]["enum"] = [key for key, _ in gaps]
    return {
        "model": DEFAULT_MODEL,
        "temperature": 0,
        "max_completion_tokens": 80,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Choose one public evidence gap for human review from the options supplied. "
                    "Return only its focus ID and the unchanged packet_sha256."
                ),
            },
            {
                "role": "user",
                "content": json.dumps({
                    "packet_sha256": packet_sha256,
                    "options": [{"focus": focus, "gap_code": gap} for focus, gap in gaps],
                }),
            },
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "hydroshield_public_indicator_focus",
                "strict": True,
                "schema": schema,
            },
        },
        "extra_body": {
            "provider": {
                "only": [DEFAULT_PROVIDER],
                "allow_fallbacks": False,
                "require_parameters": True,
                "zdr": True,
                "data_collection": "deny",
                "max_price": {"prompt": 0.5, "completion": 2},
            },
        },
    }


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    payload = dict(pairs)
    if len(payload) != len(pairs):
        raise ValueError("duplicate JSON member")
    return payload


def review_focus(client: OpenAI | None, packet_sha256: str, *, study: bool = False) -> dict:
    """Return one public advisory focus or the deterministic local default."""
    fallback = {"status": "FALLBACK", "focus": DEFAULT_FOCUS}
    if not isinstance(packet_sha256, str) or re.fullmatch(r"[0-9a-f]{64}", packet_sha256) is None:
        return {**fallback, "reason": "INVALID_PACKET_SHA256"}
    fallback["packet_sha256"] = packet_sha256
    if client is None:
        return {**fallback, "reason": "OFFLINE"}
    if str(client.base_url).rstrip("/") != BASE_URL:
        return {**fallback, "reason": "UNAPPROVED_ENDPOINT"}

    from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError

    try:
        routed = client.with_options(max_retries=0, timeout=12)
        completion = routed.chat.completions.create(**_request_body(packet_sha256, study=study))
    except APIStatusError as exc:
        return {**fallback, "reason": f"HTTP_{exc.status_code}"}
    except APITimeoutError:
        return {**fallback, "reason": "TIMEOUT"}
    except APIConnectionError:
        return {**fallback, "reason": "CONNECTION_ERROR"}
    except APIError:
        return {**fallback, "reason": "API_ERROR"}
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
        return {**fallback, "reason": "INVALID_COMPLETION"}

    provider = getattr(completion, "provider", None)
    if (
        getattr(completion, "model", None) != DEFAULT_MODEL
        or not isinstance(provider, str)
        or provider.casefold() != DEFAULT_PROVIDER
    ):
        return {**fallback, "reason": "UNVERIFIED_ROUTE"}
    choices = getattr(completion, "choices", None)
    if not isinstance(choices, list) or len(choices) != 1:
        return {**fallback, "reason": "CHOICE_COUNT"}
    choice = choices[0]
    message = getattr(choice, "message", None)
    content = getattr(message, "content", None)
    if (
        getattr(choice, "finish_reason", None) != "stop"
        or getattr(message, "role", None) != "assistant"
        or not isinstance(content, str)
        or not 0 < len(content) <= MAX_REPLY_CHARS
        or getattr(message, "refusal", None)
        or getattr(message, "tool_calls", None)
        or getattr(message, "function_call", None)
    ):
        return {**fallback, "reason": "INCOMPLETE_OR_REFUSED"}
    try:
        response = FocusResponse.model_validate(json.loads(content, object_pairs_hook=_unique_object))
    except (ValueError, RecursionError):
        return {**fallback, "reason": "INVALID_SCHEMA"}
    if response.packet_sha256 != packet_sha256:
        return {**fallback, "reason": "PACKET_MISMATCH"}
    if not study and response.focus == "buoy_transfer":
        return {**fallback, "reason": "INVALID_SCHEMA"}
    return {
        "status": "ACCEPTED",
        "focus": response.focus,
        "reason": "VALIDATED_FOCUS",
        "packet_sha256": packet_sha256,
        "route": {"model": DEFAULT_MODEL, "provider": DEFAULT_PROVIDER},
    }
