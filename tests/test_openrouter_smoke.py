import json
import os
import sys

import httpx
import pytest

from hydroshield.cli import openrouter_smoke as smoke


def test_openrouter_missing_key(monkeypatch, capsys):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["openrouter_smoke"])
    assert smoke.main() == 2
    message = capsys.readouterr().err
    assert "OPENROUTER_API_KEY" in message
    assert "https://openrouter.ai/keys" in message


def completion(source_id=smoke.EVIDENCE_ID):
    return {
        "id": "gen-fixture",
        "object": "chat.completion",
        "created": 1,
        "model": smoke.DEFAULT_MODEL,
        "provider": "Azure",
        "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
        "choices": [{
            "index": 0, "finish_reason": "stop",
            "message": {
                "role": "assistant",
                "content": json.dumps({"source_id": source_id, "summary": "Rainfall coverage is missing."}),
            },
        }],
    }


def test_sdk_request_and_cache(monkeypatch, capsys, tmp_path):
    sdk = pytest.importorskip("openai")
    actual_client = sdk.OpenAI
    calls = []

    def handle(request):
        assert request.url == "https://openrouter.ai/api/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-only-key"
        body = json.loads(request.content)
        assert body["model"] == smoke.DEFAULT_MODEL
        assert body["provider"]["only"] == ["azure"]
        assert body["max_completion_tokens"] == 120
        assert body["provider"]["zdr"] is True
        assert body["provider"]["allow_fallbacks"] is False
        assert body["response_format"]["type"] == "json_schema"
        calls.append(body)
        return httpx.Response(200, json=completion())

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-only-key")
    monkeypatch.setattr(sys, "argv", ["openrouter_smoke", "--cache-dir", str(tmp_path)])
    monkeypatch.setattr(
        sdk, "OpenAI",
        lambda **kwargs: actual_client(**kwargs, http_client=httpx.Client(transport=httpx.MockTransport(handle))),
    )
    assert smoke.main() == 0
    assert json.loads(capsys.readouterr().out)["cache_hit"] is False
    assert smoke.main() == 0
    assert json.loads(capsys.readouterr().out)["cache_hit"] is True
    assert len(calls) == 1
    assert len(list(tmp_path.iterdir())) == 1
    cache_file = next(tmp_path.iterdir())
    assert "test-only-key" not in cache_file.read_text()
    os.utime(cache_file, (1, 1))
    assert smoke.main() == 0
    assert json.loads(capsys.readouterr().out)["cache_hit"] is False
    assert len(calls) == 2


def test_free_fixture_uses_free_router_with_local_validation(monkeypatch, capsys):
    sdk = pytest.importorskip("openai")
    actual_client = sdk.OpenAI

    def handle(request):
        body = json.loads(request.content)
        assert body["model"] == "openrouter/free"
        assert body["max_tokens"] == 256
        assert body["response_format"] == {"type": "json_object"}
        assert "provider" not in body and "tools" not in body
        assert smoke.EVIDENCE_ID in body["messages"][0]["content"]
        assert "fictional study" in body["messages"][1]["content"]
        return httpx.Response(200, json=completion())

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-only-key")
    monkeypatch.setattr(sys, "argv", ["openrouter_smoke", "--free-fixture"])
    monkeypatch.setattr(
        sdk, "OpenAI",
        lambda **kwargs: actual_client(
            **kwargs, http_client=httpx.Client(transport=httpx.MockTransport(handle)),
        ),
    )
    assert smoke.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["evidence_class"] == "synthetic_fixture"
    assert report["zero_data_retention_required"] is False
    assert report["allowed_provider"] is None
    assert report["result"]["source_id"] == smoke.EVIDENCE_ID


@pytest.mark.parametrize(
    ("status", "payload", "message"),
    [
        (401, {"error": {"message": "sensitive upstream detail"}}, "HTTP 401"),
        (200, completion("invented-source"), "invalid schema or source ID"),
    ],
)
def test_sdk_failures_do_not_print_upstream_body(status, payload, message):
    sdk = pytest.importorskip("openai")
    transport = httpx.MockTransport(lambda request: httpx.Response(status, json=payload))
    with sdk.OpenAI(
        api_key="test-only-key",
        base_url=smoke.BASE_URL,
        max_retries=0,
        http_client=httpx.Client(transport=transport),
    ) as client:
        with pytest.raises(smoke.SmokeError, match=message) as error:
            smoke.request_summary(client, smoke.request_body(smoke.DEFAULT_MODEL, smoke.DEFAULT_PROVIDER))
    assert "sensitive upstream detail" not in str(error.value)


@pytest.mark.parametrize(
    ("lead", "extra", "accepted"),
    [("missing", {}, True), ("observed", {}, True), ("invented", {}, False),
     ("missing", {"summary": "Invented recommendation"}, False)],
)
def test_fact_order_route_uses_only_model_selected_order(lead, extra, accepted):
    sdk = pytest.importorskip("openai")

    def handle(request):
        body = json.loads(request.content)
        assert "tools" not in body
        assert body["provider"]["require_parameters"] is True
        assert body["provider"]["allow_fallbacks"] is False
        schema = body["response_format"]["json_schema"]
        assert schema["strict"] is True
        assert schema["schema"]["properties"]["lead"]["enum"] == ["observed", "missing"]
        payload = completion()
        payload["choices"][0]["message"]["content"] = json.dumps(
            {"source_id": smoke.EVIDENCE_ID, "lead": lead, **extra},
        )
        return httpx.Response(200, json=payload)

    with sdk.OpenAI(
        api_key="test-only-key", base_url=smoke.BASE_URL, max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handle)),
    ) as client:
        body = smoke.request_body(smoke.DEFAULT_MODEL, smoke.DEFAULT_PROVIDER, fact_order=True)
        if accepted:
            result = smoke.request_summary(client, body, fact_order=True).result
            second = "missing" if lead == "observed" else "observed"
            assert result.summary == f"{smoke.FIXTURE_FACTS[lead]} {smoke.FIXTURE_FACTS[second]}"
        else:
            with pytest.raises(smoke.SmokeError, match="invalid schema"):
                smoke.request_summary(client, body, fact_order=True)
