"""Alerts are read-only, the webhook cannot change the model, and cross-origin access is an exact list."""

import json
from types import SimpleNamespace

import httpx
import pytest

pytest.importorskip("flask")
from backend.agents.app import create_app  # noqa: E402
from tests.test_agents import acting  # noqa: E402

SECRET, REPO, PINNED, PUSHED = "test-secret", "someone/model", "a" * 40, "b" * 40
LOCAL = "http://127.0.0.1:8765"


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("HF_WEBHOOK_SECRET", raising=False)
    pinned = {"repo_id": REPO, "revision": PINNED}
    scenes = SimpleNamespace(config={"hugging_face": pinned}, source=None, status=lambda: {
        "status": "UNAVAILABLE", "reason": "The satellite model files are not on this server.", "scenes": []})
    down = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503)))

    def build(secret=SECRET, origins=""):
        if secret:
            monkeypatch.setenv("HF_WEBHOOK_SECRET", secret)
        monkeypatch.setenv("HYDROSHIELD_CORS_ORIGINS", origins)
        return acting(create_app(vision=down, state_dir=tmp_path, satellite=scenes).test_client(), "supervisor")
    build.pinned = pinned
    return build


def push(client, secret=SECRET, repo=REPO, scope="repo.content", revision=PUSHED):
    return client.post("/api/hooks/huggingface", headers={"X-Webhook-Secret": secret}, json={
        "event": {"action": "update", "scope": scope}, "repo": {"type": "model", "name": repo, "headSha": revision}})


def feed(client):
    return {item["source"]: item for item in client.get("/api/alerts").json["alerts"]}


def test_feed_lists_cases_and_service_problems(make):
    client = make()
    items = feed(client)
    assert items["INTAKE-01"]["kind"] == "CASE_WAITING" and items["INTAKE-02"]["kind"] == "CASE_HELD"
    assert {"satellite-model", "camera-model"} <= items.keys()
    assert all({"id", "severity", "message", "created_at", "needs_person"} <= item.keys() for item in items.values())


def test_decision_clears_the_waiting_case_but_a_hold_stays(make):
    client = make()
    for case_id in ("INTAKE-01", "INTAKE-02"):
        review = client.post("/api/review", json={"case_id": case_id}).json
        client.post("/api/decision", json={"review_id": review["review_id"], "decision": "APPROVE", "reviewer": "T"})
    items = feed(client)
    assert "INTAKE-01" not in items and items["INTAKE-02"]["needs_person"] is False


def test_webhook_raises_one_alert_and_keeps_the_pin(make):
    client = make()
    assert push(client).json == {"status": "recorded"}
    push(client)
    found = [item for item in make().get("/api/alerts").json["alerts"] if item["kind"] == "MODEL_REVISION"]
    assert [item["source"] for item in found] == [PUSHED[:12]] and SECRET not in json.dumps(found)
    assert make.pinned == {"repo_id": REPO, "revision": PINNED}


@pytest.mark.parametrize("change", [
    {"repo": "other/model"}, {"scope": "discussion"}, {"revision": PINNED}, {"revision": "../x"}])
def test_webhook_ignores_other_events(make, change):
    client = make()
    assert push(client, **change).json == {"status": "ignored"}


def test_webhook_needs_its_secret(make):
    assert push(make(), secret="wrong").status_code == 401
    assert make().post("/api/hooks/huggingface", data="x").status_code == 401


def test_webhook_is_off_without_a_secret(make):
    assert push(make(secret=None)).status_code == 503


def preflight(client, origin, path="/api/live-test"):
    return client.options(path, headers={"Origin": origin, "Access-Control-Request-Method": "POST"})


def test_listed_origin_is_allowed_without_credentials(make):
    client = make(origins=LOCAL)
    for reply in (preflight(client, LOCAL), client.get("/api/state", headers={"Origin": LOCAL})):
        assert reply.headers["Access-Control-Allow-Origin"] == LOCAL and "Origin" in reply.headers["Vary"]
        assert "Access-Control-Allow-Credentials" not in reply.headers
    assert preflight(client, LOCAL).status_code == 204
    assert client.post("/api/review", json={"case_id": "INTAKE-01"}, headers={"Origin": LOCAL}).status_code == 200


@pytest.mark.parametrize("origin", ["https://evil.example", "null", LOCAL + ".evil.example"])
def test_other_origins_are_refused(make, origin):
    reply = preflight(make(origins=LOCAL), origin)
    assert reply.status_code == 403 and "Access-Control-Allow-Origin" not in reply.headers


def test_decisions_and_the_default_setup_stay_same_origin(make):
    assert preflight(make(origins=LOCAL), LOCAL, "/api/decision").status_code == 403
    assert preflight(make(), LOCAL).status_code == 403


def test_the_alerts_follow_the_intake_page_and_a_hold_never_ends(make):
    client = make()
    step = lambda case_id, name: client.post("/api/intake", json={"case_id": case_id, "step": name})  # noqa: E731
    assert step("INTAKE-01", "REFERRED").status_code == 409  # Not before the acknowledgement.
    assert step("INTAKE-01", "ACKNOWLEDGED").status_code == 403  # The supervisor approves, so someone else acknowledges.
    acting(client, "operator")
    assert step("INTAKE-02", "ACKNOWLEDGED").status_code == 400
    assert step("INTAKE-01", "ACKNOWLEDGED").status_code == step("INTAKE-01", "ACKNOWLEDGED").status_code == 200
    assert feed(client)["INTAKE-01"]["kind"] == "CASE_ACKNOWLEDGED"
    assert all(card["case_id"] != "INTAKE-01" for card in client.get("/api/cards").json["cards"])  # The operator is done.
    acting(client, "supervisor")
    card = next(card for card in client.get("/api/cards").json["cards"] if card["case_id"] == "INTAKE-01")
    assert card["title"] == "INTAKE-01 was acknowledged. Approve the referral?" and card["roles"] == ["supervisor"]
    assert step("INTAKE-01", "REFERRED").status_code == step("INTAKE-02", "REFERRED").status_code == 200
    items = feed(client)
    assert "INTAKE-01" not in items and (items["INTAKE-02"]["kind"], items["INTAKE-02"]["needs_person"]) == ("CASE_HELD", False)
    held = next(case for case in client.get("/api/state").json["cases"] if case["case_id"] == "INTAKE-02")
    assert held["state"] == "HELD" and client.post("/api/review", json={"case_id": "INTAKE-02"}).json["hold"] is True
    assert client.post("/api/intake", json={"case_id": "INTAKE-01", "step": "ACKNOWLEDGED", "hold": False}).status_code == 400
    assert step("INTAKE-01", "OPEN").status_code == 200  # The intake page was reset, so the alert waits again.
    assert feed(client)["INTAKE-01"]["kind"] == "CASE_WAITING"
    acting(client, "analyst")
    assert step("INTAKE-01", "OPEN").status_code == 403
