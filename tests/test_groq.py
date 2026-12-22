"""Groq follows the same limits as the other providers. No test contacts a provider."""

import json

import httpx
import pytest

pytest.importorskip("flask")

from tests.test_agents import provider  # noqa: E402
from tests.test_gemini import ROUTER_KEY, make, review  # noqa: E402, F401

GROQ_KEY = "gsk_" + "a" * 52


def test_groq_runs_both_agents_and_the_hold_stays(make):  # noqa: F811
    seen = []
    client = make(provider(triage={"action": "CHECK_SENSOR_FEED", "cited_fact_ids": ["R2"], "question_scope": "NO_QUESTION"}, seen=seen), key=GROQ_KEY)
    result = review(client)
    assert (result["mode"], result["hold"]) == ("AI_ASSISTED", True)
    assert {item["provider"] for item in result["usage"]} == {"Groq"}
    assert {request.url.host for request in seen} == {"api.groq.com"}  # A key only goes to the company that issued it.
    body = json.loads(seen[-1].content)
    assert body["model"] == "openai/gpt-oss-120b" and "provider" not in body and "max_tokens" not in body
    assert GROQ_KEY not in json.dumps(result) and GROQ_KEY not in client.get("/api/state").text


@pytest.mark.parametrize("triage", [{"action": "OPEN_VALVE", "cited_fact_ids": ["R2"], "question_scope": "NO_QUESTION"},
                                    {"action": "REFER_WATER_QUALITY", "cited_fact_ids": ["R1"], "question_scope": "NO_QUESTION"}])
def test_groq_cannot_leave_the_permitted_steps(make, triage):  # noqa: F811
    result = review(make(provider(triage=triage), key=GROQ_KEY))
    assert result["hold"] is True and result["action"] == "CHECK_SENSOR_FEED"


@pytest.mark.parametrize("code, body, headers, category, words", [
    (401, {}, {}, "INVALID_KEY", "not valid"),
    (429, {}, {"Retry-After": "40"}, "RATE_LIMIT", "Try again in 41 seconds"),
    (429, {}, {"x-ratelimit-remaining-requests": "0"}, "QUOTA", "for today"),
    (503, {}, {}, "OVERLOADED", "overloaded"),
    (400, {"code": "tool_use_failed"}, {}, "BAD_ANSWER", "broke the required form"),
])
def test_every_groq_failure_shows_its_reason_and_keeps_the_hold(make, code, body, headers, category, words):  # noqa: F811
    def handle(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        return httpx.Response(code, headers=headers, json={"error": {"message": "secret provider text", **body}})
    client = make(httpx.MockTransport(handle), key=GROQ_KEY)
    result = review(client)
    steps = client.get(f"/api/runs/{result['review_id']}").json["run"]["steps"]
    assert result["mode"] == "RULES_FALLBACK" and result["hold"] is True and words in result["notice"]
    assert {step["failure"]["category"] for step in steps if step.get("failure")} == {category}
    assert "secret provider text" not in json.dumps([result, steps])


def test_a_short_limit_is_waited_out_once(make, monkeypatch):  # noqa: F811
    waits, good = [], provider()
    monkeypatch.setattr("backend.agents.groq.sleep", waits.append)

    def handle(request):
        if request.method == "POST" and not waits:
            return httpx.Response(429, headers={"Retry-After": "2.5"}, json={})
        return good.handle_request(request)
    assert review(make(httpx.MockTransport(handle), key=GROQ_KEY), "INTAKE-01")["mode"] == "AI_ASSISTED" and waits == [3]


def test_a_malformed_answer_is_asked_for_once_more(make):  # noqa: F811
    asked, good = [], provider()

    def handle(request):
        if request.method == "POST":
            asked.append(json.loads(request.content)["temperature"])
            if len(asked) == 1:
                return httpx.Response(400, json={"error": {"code": "tool_use_failed"}})
        return good.handle_request(request)
    assert review(make(httpx.MockTransport(handle), key=GROQ_KEY), "INTAKE-01")["mode"] == "AI_ASSISTED" and asked[:2] == [0, 0.3]


def test_groq_says_why_it_cannot_check_an_image(make):  # noqa: F811
    reply = make(provider(), key=GROQ_KEY).post("/api/image-check", json={"scene_id": "SAT-01"})
    assert reply.status_code != 200 and "cannot read images" in reply.json["error"]
