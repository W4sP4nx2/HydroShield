"""Gemini follows the same limits as OpenRouter. No test contacts a provider."""

import json

import httpx
import pytest
from pydantic import SecretStr

pytest.importorskip("flask")
from backend.agents.app import create_app  # noqa: E402
from backend.agents.gemini import explain  # noqa: E402
from backend.agents.providers import Providers  # noqa: E402
from tests.agent_mocks import team_reply, tool_reply  # noqa: E402
from tests.test_agents import acting  # noqa: E402

GEMINI_KEY, ROUTER_KEY = "AQ." + "b" * 40, "sk-or-v1-" + "a" * 32
TRIAGE = {"action": "CHECK_SENSOR_FEED", "cited_fact_ids": ["R2"], "question_scope": "NO_QUESTION"}


class Scene:
    """A stand-in for the satellite model, so no data folder is needed."""

    source = "test"
    config = {"scenes": {"SAT-01": "a" * 64}, "hugging_face": {"repo_id": None, "revision": None}}

    def status(self):
        return {"status": "UNAVAILABLE", "reason": "test", "scenes": ["SAT-01"]}

    def analyze(self, scene_id):
        return {"images": [{"src": "data:image/png;base64,iVBORw0KGgo="}], "model_water": 0.2, "index_water": 0.3}


def google(triage=TRIAGE, *, status="completed", code=200, seen=None, image=None):
    def handle(request):
        if seen is not None:
            seen.append(request)
        if code != 200:
            return httpx.Response(code, json={"error": {"message": "secret provider text"}})
        if request.method == "GET":
            return httpx.Response(200, json={"name": "models/test"})
        body = json.loads(request.content)
        if "tools" in body:
            calls = tool_reply(body["tools"], lambda final: {"concern": "NONE", "cited_fact_ids": ["C1"]} if final["name"] == "raise_concern" else triage)
            return httpx.Response(200, json={
                "model": "gemini-test", "status": "requires_action" if status == "completed" else status, "usage": {"total_tokens": 12},
                "steps": [{"type": "thought", "signature": "s"}, *({"type": "function_call", "id": f"c{len(body['input'])}{number}", "name": name, "arguments": args}
                                                 for number, (name, args) in enumerate(calls))]})
        fields = body["response_format"]["schema"]["properties"]
        answer = team_reply(body["response_format"]["schema"], json.loads(body["input"][0]["text"])) or ({"answer": "A reading is missing.", "citations": [1], "scope": "ANSWERED"} if "citations" in fields else
                  (image or {"water": "SOME", "view": "CLEAR"}) if "water" in fields else
                  {name: spec["enum"][0] for name, spec in fields.items()} if "lead" in fields or "focus" in fields else triage)
        return httpx.Response(200, json={
            "model": "gemini-test", "status": status, "usage": {"total_tokens": 12},
            "steps": [{"type": "thought"}, {"type": "model_output", "content": [{"type": "text", "text": json.dumps(answer)}]}]})
    return httpx.MockTransport(handle)


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    down = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503)))

    def build(transport, key=GEMINI_KEY):
        client = acting(create_app(transport=transport, vision=down, state_dir=tmp_path, satellite=Scene()).test_client(), "supervisor")
        if key:
            assert client.post("/api/key", json={"key": key}).status_code == 200
        return client
    return build


def review(client, case="INTAKE-02"):
    return client.post("/api/review", json={"case_id": case, "question": ""}).json


def test_gemini_runs_both_agents_and_the_hold_stays(make):
    seen = []
    result = review(make(google(seen=seen)))
    assert (result["mode"], result["hold"], result["concern"]["code"]) == ("AI_ASSISTED", True, "NONE")
    assert [item["provider"] for item in result["usage"]] == ["Gemini"] * 3
    assert {request.url.host for request in seen} == {"generativelanguage.googleapis.com"}
    body = json.loads(seen[-1].content)
    assert body["store"] is False and body["generation_config"]["tool_choice"] == "any"
    # Google's own steps go back unchanged, followed by one result for each call.
    assert {"type": "thought", "signature": "s"} in body["input"]
    asked = {step["id"] for step in body["input"] if step["type"] == "function_call"}
    assert asked and asked == {step["call_id"] for step in body["input"] if step["type"] == "function_result"}
    assert "additionalProperties" not in json.dumps(body["tools"]) and "$ref" not in json.dumps(body["tools"])
    assert all(request.headers["x-goog-api-key"] == GEMINI_KEY and "key=" not in str(request.url) for request in seen)


@pytest.mark.parametrize("triage", [
    {**TRIAGE, "action": "REFER_WATER_QUALITY"}, {**TRIAGE, "action": "OPEN_VALVE"}, {**TRIAGE, "cited_fact_ids": ["INVENTED"]}])
def test_gemini_cannot_leave_the_permitted_steps(make, triage):
    result = review(make(google(triage)))
    assert (result["mode"], result["action"], result["hold"]) == ("RULES_FALLBACK", "CHECK_SENSOR_FEED", True)


def test_cut_off_answer_falls_back(make):
    assert review(make(google(status="incomplete")))["mode"] == "RULES_FALLBACK"


def test_rejected_gemini_key_hides_provider_text_and_is_not_kept(make, caplog):
    client = make(google(code=400), key=None)
    with caplog.at_level("INFO"):
        reply = client.post("/api/key", json={"key": GEMINI_KEY})
    assert reply.status_code == 502 and "secret" not in reply.text and GEMINI_KEY not in reply.text + caplog.text
    assert client.get("/api/state").json["key_source"] is None


def test_a_key_only_goes_to_the_company_that_issued_it(make):
    seen = []

    def handle(request):
        seen.append(request.url.host)
        return httpx.Response(401, json={})
    client = make(httpx.MockTransport(handle), key=None)
    for key in (GEMINI_KEY, ROUTER_KEY):
        client.post("/api/key", json={"key": key})
    assert seen == ["generativelanguage.googleapis.com", "openrouter.ai"]
    assert client.post("/api/key", json={"key": "nope"}).status_code == 400 and len(seen) == 2
    assert Providers().find(SecretStr("nope")) is None


def test_key_tests_and_chat_work_with_gemini(make, monkeypatch):
    monkeypatch.setenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", "tests/fixtures/public/HydroShield-public-study-v5.json")
    client = make(google())
    smoke = client.post("/api/live-test", json={"route": "strict"}).json
    assert (smoke["status"], smoke["reported_provider"]) == ("PASS", "Gemini")
    assert client.post("/api/review-focus", json={}).json["status"] == "ACCEPTED"
    assert client.post("/api/hydro/chat", json={"message": "Why is INTAKE-02 on hold?"}).json["mode"] == "AI_ASSISTED"


def test_image_check_is_research_only_and_never_decides(make):
    seen = []
    client = make(google(seen=seen))
    reply = client.post("/api/image-check", json={"scene_id": "SAT-01"}).json
    assert (reply["status"], reply["hold"], reply["changes_case"]) == ("RESEARCH_ONLY", True, False)
    assert json.loads(seen[-1].content)["input"][1]["type"] == "image"
    assert client.post("/api/image-check", json={"scene_id": "../secret"}).status_code == 404
    odd = make(google(image={"water": "SAFE_TO_DRINK", "view": "CLEAR"}))
    assert odd.post("/api/image-check", json={"scene_id": "SAT-01"}).status_code == 502
    assert make(google(), key=None).post("/api/image-check", json={"scene_id": "SAT-01"}).status_code == 400


def test_openrouter_image_uses_its_private_route(make):
    bodies = []

    def handle(request):
        if request.method == "GET":
            return httpx.Response(200, json={})
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {
            "content": '{"water": "NONE", "view": "UNCLEAR"}'}}]})
    reply = make(httpx.MockTransport(handle), ROUTER_KEY).post("/api/image-check", json={"scene_id": "SAT-01"})
    parts = bodies[0]["messages"][-1]["content"]
    assert reply.status_code == 200 and parts[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert bodies[0]["provider"]["zdr"] and bodies[0]["provider"]["data_collection"] == "deny"


def test_every_handoff_is_listed_and_the_receipt_names_who_decided(make):
    client = make(google(), key=None)
    result = review(client, "INTAKE-01")
    assert [(step["agent"], step["hands_to"]) for step in result["trace"]] == [
        ("evidence", "vision"), ("vision", "triage"), ("triage", "challenger"), ("challenger", "review"), ("review", "person")]
    record = client.post("/api/decision", json={
        "review_id": result["review_id"], "decision": "APPROVE", "reviewer": "Auditor"}).json
    assert (record["handoff_to"], record["reviewer"]) == ("Water-quality analyst", "Auditor")
    held = review(client)
    refused = client.post("/api/decision", json={"review_id": held["review_id"], "decision": "REJECT", "reviewer": "A"}).json
    assert refused["handoff_to"] is None and refused["hold"]


def error(code, status="", reason="", message="", **detail):
    return httpx.Response(code, json={"error": {"code": code, "status": status, "message": f"secret {message}",
                                                "details": [{"reason": reason, **detail}]}})


@pytest.mark.parametrize("reply, code", [
    (error(400, reason="API_KEY_INVALID"), "KEY_NOT_VALID"), (error(403, reason="SERVICE_DISABLED"), "API_NOT_ENABLED"),
    (error(400, message="User location is not supported for the API use."), "REGION_NOT_SUPPORTED"),
    (error(400), "REQUEST_REJECTED"), (error(401), "KEY_NOT_ACCEPTED"), (error(402), "NO_CREDIT"),
    (error(403), "PROJECT_BLOCKED"), (error(404), "MODEL_NOT_FOUND"),
    (error(429, message="limit: 0, model: x"), "NO_QUOTA"), (error(429, quotaId="RequestsPerDayPerProject"), "DAILY_QUOTA"),
    (error(429, retryDelay="34s"), "RATE_LIMIT"), (error(503), "MODEL_OVERLOADED"), (httpx.Response(500, text="x"), "HTTP_500")])
def test_each_failure_has_its_own_message(reply, code):
    found, message, wait = explain(reply)
    assert found == code and "secret" not in message
    assert code != "RATE_LIMIT" or (wait == 34 and "34 seconds" in message)


def busy(models_down, seen, code=503, headers=None):
    working = google().handler

    def handle(request):
        if request.method == "GET":
            return httpx.Response(200, json={})
        model = json.loads(request.content)["model"]
        seen.append(model)
        return httpx.Response(code, json={}, headers=headers) if model in models_down else working(request)
    return httpx.MockTransport(handle)


@pytest.fixture
def waits(monkeypatch):
    found = []
    monkeypatch.setattr("backend.agents.gemini.sleep", found.append)
    return found


def test_overloaded_model_is_retried_then_the_backup_answers(make, waits):
    seen = []
    result = review(make(busy({"gemini-4-hydrogen"}, seen)))
    assert result["mode"] == "AI_ASSISTED" and result["hold"]
    assert seen[:3] == ["gemini-4-hydrogen", "gemini-4-hydrogen", "gemini-3.8-flash"]
    assert 1 <= waits[0] < 2 <= waits[1] < 3


def test_all_models_overloaded_says_the_key_is_fine(make, waits):
    seen = []
    client = make(busy({"gemini-4-hydrogen", "gemini-3.8-flash"}, seen))
    result = client.post("/api/live-test", json={"route": "strict"}).json
    assert (result["status"], result["reason"], len(seen)) == ("FAIL", "MODEL_OVERLOADED", 4)
    assert "key is fine" in result["hint"]


def test_short_rate_limit_is_honoured_and_a_long_one_is_reported(make, waits):
    seen = []
    client = make(busy({"gemini-4-hydrogen"}, seen, 429, {"Retry-After": "3"}))
    assert client.post("/api/live-test", json={}).json["reason"] == "RATE_LIMIT" and waits == [3] and len(seen) == 2
    waits.clear()
    seen.clear()
    client = make(busy({"gemini-4-hydrogen"}, seen, 429, {"Retry-After": "40"}))
    assert "40 seconds" in client.post("/api/live-test", json={}).json["hint"] and waits == [] and len(seen) == 1
