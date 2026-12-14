from copy import deepcopy
import json

import httpx
import pytest

from hydroshield import public_indicator_advisory as advisory


PACKET = "a" * 64
FOCUS = "water_quality"


def _client(handler, *, base_url="https://openrouter.ai/api/v1"):
    openai = pytest.importorskip("openai")
    return openai.OpenAI(
        api_key="only-for-mock-transport",
        base_url=base_url,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def _completion(**state):
    return {
        "id": "fixture-completion",
        "object": "chat.completion",
        "created": 1,
        "model": "openai/gpt-4.1-mini",
        "provider": "Azure",
        "choices": [{
            "index": 0,
            "finish_reason": "stop",
            "message": {
                "role": "assistant",
                "content": json.dumps({"packet_sha256": PACKET, "focus": FOCUS}),
            },
        }],
        **state,
    }


def _fallback(reason):
    return {"status": "FALLBACK", "focus": "flood_model", "reason": reason, "packet_sha256": PACKET}


def test_offline_is_deterministic_and_rejects_invalid_hash_without_echoing_it():
    assert advisory.review_focus(None, PACKET) == _fallback("OFFLINE")
    assert advisory.review_focus(object(), "arbitrary-input") == {
        "status": "FALLBACK", "focus": "flood_model", "reason": "INVALID_PACKET_SHA256",
    }


def test_sdk_request_sends_only_the_locked_route_and_fixed_public_gap_projection():
    calls = []

    def handle(request):
        calls.append(request)
        body = json.loads(request.content)
        assert request.url == "https://openrouter.ai/api/v1/chat/completions"
        assert request.method == "POST"
        assert request.extensions["timeout"] == dict.fromkeys(("connect", "read", "write", "pool"), 12)
        assert body["model"] == "openai/gpt-4.1-mini"
        assert body["max_completion_tokens"] == 80
        assert body["temperature"] == 0
        assert body["provider"] == {
            "only": ["azure"], "allow_fallbacks": False, "require_parameters": True,
            "zdr": True, "data_collection": "deny", "max_price": {"prompt": 0.5, "completion": 2},
        }
        assert set(body) == {"model", "provider", "messages", "temperature", "max_completion_tokens", "response_format"}
        assert [part["role"] for part in body["messages"]] == ["system", "user"]
        assert json.loads(body["messages"][1]["content"]) == {
            "packet_sha256": PACKET,
            "options": [
                {"focus": "nasa_rainfall", "gap_code": "context_only"},
                {"focus": "water_quality", "gap_code": "no_demonstrated_gain"},
                {"focus": "flood_model", "gap_code": "event_extent_unverified"},
            ],
        }
        schema = body["response_format"]["json_schema"]
        assert body["response_format"]["type"] == "json_schema"
        assert schema["strict"] is True
        assert schema["schema"]["additionalProperties"] is False
        assert schema["schema"]["required"] == ["packet_sha256", "focus"]
        assert schema["schema"]["properties"]["packet_sha256"]["enum"] == [PACKET]
        assert set(schema["schema"]["properties"]["focus"]["enum"]) == {
            "nasa_rainfall", "water_quality", "flood_model",
        }
        return httpx.Response(200, json=_completion())

    with _client(handle) as client:
        assert advisory.review_focus(client, PACKET) == {
            "status": "ACCEPTED", "focus": FOCUS, "reason": "VALIDATED_FOCUS",
            "packet_sha256": PACKET, "route": {"model": "openai/gpt-4.1-mini", "provider": "azure"},
        }
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (json.dumps({"packet_sha256": PACKET, "focus": "approve_case"}), "INVALID_SCHEMA"),
        (json.dumps({"packet_sha256": "b" * 64, "focus": FOCUS}), "PACKET_MISMATCH"),
        (json.dumps({"packet_sha256": PACKET, "focus": FOCUS, "status": "APPROVED"}), "INVALID_SCHEMA"),
        (f'{{"packet_sha256":"{PACKET}","focus":"approve_case","focus":"{FOCUS}"}}', "INVALID_SCHEMA"),
        (f'{{"packet_sha256":"{PACKET}","focus":"{FOCUS}"}}' + " " * 512, "INCOMPLETE_OR_REFUSED"),
    ],
)
def test_ineligible_or_unbound_reply_uses_the_local_default(content, reason):
    response = _completion()
    response["choices"][0]["message"]["content"] = content
    with _client(lambda _: httpx.Response(200, json=response)) as client:
        assert advisory.review_focus(client, PACKET) == _fallback(reason)


@pytest.mark.parametrize(
    ("model", "provider"),
    [("openai/gpt-4.1-mini", None), ("openai/gpt-4.1-mini", {"name": "Azure"}),
     ("openai/gpt-4.1-mini", "unapproved"), ("unapproved/model", "Azure")],
)
def test_wrong_or_unverified_resolved_route_is_never_accepted(model, provider):
    response = _completion(model=model, provider=provider)
    if provider is None:
        del response["provider"]
    with _client(lambda _: httpx.Response(200, json=response)) as client:
        assert advisory.review_focus(client, PACKET) == _fallback("UNVERIFIED_ROUTE")


def test_multiple_choices_and_tool_calls_use_local_default():
    response = _completion()
    alternative = deepcopy(response["choices"][0])
    alternative["index"] = 1
    response["choices"].append(alternative)
    with _client(lambda _: httpx.Response(200, json=response)) as client:
        assert advisory.review_focus(client, PACKET) == _fallback("CHOICE_COUNT")

    response["choices"].pop()
    response["choices"][0]["message"]["tool_calls"] = [{
        "id": "mock-tool", "type": "function", "function": {"name": "approve", "arguments": "{}"},
    }]
    with _client(lambda _: httpx.Response(200, json=response)) as client:
        assert advisory.review_focus(client, PACKET) == _fallback("INCOMPLETE_OR_REFUSED")


def test_invalid_json_entire_upstream_body_uses_the_local_default():
    def handle(_):
        return httpx.Response(200, content=b"{partial", headers={"Content-Type": "application/json"})

    with _client(handle) as client:
        assert advisory.review_focus(client, PACKET) == _fallback("INVALID_COMPLETION")


@pytest.mark.parametrize("status", [401, 429, 500])
def test_http_errors_use_local_default_without_retry_or_error_body(status):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(status, json={"error": {"message": "upstream private detail"}})

    with _client(handle) as client:
        assert advisory.review_focus(client, PACKET) == _fallback(f"HTTP_{status}")
    assert len(calls) == 1


def test_timeout_and_unapproved_endpoint_keep_local_default():
    def timeout(request):
        raise httpx.ReadTimeout("upstream detail", request=request)

    with _client(timeout) as client:
        assert advisory.review_focus(client, PACKET) == _fallback("TIMEOUT")

    def unexpected(_):
        pytest.fail("adapter submitted the packet to an unapproved endpoint")

    with _client(unexpected, base_url="https://fixture.invalid/api/v1") as client:
        assert advisory.review_focus(client, PACKET) == _fallback("UNAPPROVED_ENDPOINT")
