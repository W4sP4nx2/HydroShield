"""/health never depends on another part. /ready fails when a required part is down, and reveals nothing private."""

import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

pytest.importorskip("flask")
from backend.agents.app import create_app  # noqa: E402
from backend.agents.knowledge import Knowledge, KnowledgeUnavailable  # noqa: E402
from backend.agents.satellite import SatelliteModel  # noqa: E402
from backend.health_routes import register  # noqa: E402
from hydroshield.health import Check, Health, Readiness, commit  # noqa: E402
from tests.test_satellite_agent import package  # noqa: E402, F401

SECRET = "https://user:secret@private.example/Users/someone"


def agents(package, vision=503):  # noqa: F811
    def no_provider(request):
        raise AssertionError("No AI provider may be called.")
    status = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(
        vision, json={"message": {"parts": [{"data": {"service_status": "READY", "blockers": []}}]}})))
    return create_app(transport=httpx.MockTransport(no_provider), vision=status, state_dir=package / "state",
                      satellite=SatelliteModel(package, package / "config.json")).test_client()


def dashboard(reply, monkeypatch, own=lambda: "Page available."):
    monkeypatch.setenv("HYDROSHIELD_AGENTS_READY_URL", "https://agents.example/agents/ready")
    app = FastAPI()
    register(app, own, httpx.MockTransport(reply))
    return TestClient(app)


def by_name(body):
    return {item["name"]: item for item in body["checks"]}


def test_agents_are_ready_without_the_optional_model_service(package):  # noqa: F811
    client = agents(package)
    assert client.get("/health").json["status"] == "ok"
    reply = client.get("/ready")
    parts = by_name(reply.json)
    assert reply.status_code == 200 and reply.json["status"] == "READY"
    assert set(parts) == {"agents", "contracts", "hydro_search", "flood_model", "record_store", "model_service"}
    assert not parts["model_service"]["ready"] and not parts["model_service"]["required"]
    assert "41 passages" in parts["hydro_search"]["detail"] and "Set-Cookie" not in reply.headers
    assert by_name(agents(package, vision=200).get("/ready").json)["model_service"]["ready"]


@pytest.mark.parametrize("part", ["flood_model", "hydro_search"])
def test_a_missing_required_part_is_503_but_health_stays_ok(package, monkeypatch, part):  # noqa: F811
    if part == "flood_model":
        (package / "model.onnx").unlink()
    else:
        def broken(self):
            raise KnowledgeUnavailable(SECRET)
        monkeypatch.setattr(Knowledge, "_load", broken)
    client = agents(package)
    reply = client.get("/ready")
    assert reply.status_code == 503 and not by_name(reply.json)[part]["ready"]
    assert client.get("/health").status_code == 200
    assert "secret" not in reply.text and str(package) not in reply.text


def test_dashboard_includes_every_agent_part(package, monkeypatch):  # noqa: F811
    answer = agents(package).get("/ready")
    client = dashboard(lambda _: httpx.Response(200, content=answer.data), monkeypatch)
    reply = client.get("/ready")
    assert reply.status_code == 200 and reply.headers["cache-control"] == "no-store"
    assert list(by_name(reply.json())) == ["dashboard", "agents", "contracts", "hydro_search", "flood_model", "record_store", "model_service"]
    assert client.get("/health").json()["service"] == "dashboard"


def timeout(request):
    raise httpx.ConnectTimeout(SECRET, request=request)


@pytest.mark.parametrize("reply", [timeout, lambda _: httpx.Response(200, json={"status": "READY"}),
                                   lambda _: httpx.Response(502, text=SECRET)])
def test_dashboard_is_not_ready_without_a_valid_agent_answer(monkeypatch, reply):
    client = dashboard(reply, monkeypatch)
    answer = client.get("/ready")
    assert answer.status_code == 503 and not by_name(answer.json())["agents"]["ready"] and "secret" not in answer.text
    assert client.get("/health").status_code == 200


def test_failed_agent_part_and_failed_dashboard_are_both_reported(package, monkeypatch):  # noqa: F811
    (package / "model.onnx").unlink()
    answer = agents(package).get("/ready")

    def broken():
        raise OSError(SECRET)
    body = dashboard(lambda _: httpx.Response(503, content=answer.data), monkeypatch, broken).get("/ready")
    parts = by_name(body.json())
    assert body.status_code == 503 and not parts["dashboard"]["ready"] and not parts["flood_model"]["ready"]
    assert parts["hydro_search"]["ready"] and "secret" not in body.text


def test_models_are_strict():
    base = {"service": "agents", "version": "0.1.0", "commit": "unknown"}
    part = {"name": "agents", "ready": False, "required": True, "detail": "x"}
    for model, value in ((Health, {**base, "status": "ok"}), (Check, part),
                         (Readiness, {**base, "status": "NOT_READY", "checks": [part]})):
        model.model_validate_json(json.dumps(value))
        with pytest.raises(ValidationError, match="Extra inputs"):
            model.model_validate_json(json.dumps({**value, "surprise": 1}))
    with pytest.raises(ValidationError, match="must match"):
        Readiness.model_validate_json(json.dumps({**base, "status": "READY", "checks": [part]}))


@pytest.mark.parametrize("value,shown", [("37c570c", "37c570c"), ("37c570c-changed", "37c570c-changed"),
                                         ("/Users/someone", "unknown"), ("", "unknown")])
def test_commit_is_only_ever_a_commit(monkeypatch, value, shown):
    monkeypatch.setenv("HYDROSHIELD_COMMIT", value)
    assert commit() == shown


def test_dashboard_rejects_mixed_deployment(package, monkeypatch):
    data = agents(package).get("/ready").json
    data["commit"] = "1234567"
    monkeypatch.setenv("HYDROSHIELD_COMMIT", "abcdef0")
    client = dashboard(lambda _: httpx.Response(200, json=data), monkeypatch)
    response = client.get("/ready")
    assert response.status_code == 503
    assert "revisions differ" in by_name(response.json())["agents"]["detail"]


@pytest.mark.parametrize("auth", ["browser", "automation"])
def test_preview_readiness_auth_stays_on_same_origin(package, monkeypatch, auth):
    host = "hydroshield-demo-test-project.vercel.app"
    url = f"https://{host}/agents/ready"
    proof = "test-only"
    incoming = {"authorization": "private", "cookie": f"_vercel_jwt={proof}; hydroshield_access=private"}
    if auth == "automation":
        incoming["x-vercel-protection-bypass"] = proof
    report = agents(package).get("/ready").json
    seen = []

    def receive(request):
        seen.append(request)
        return httpx.Response(200, json=report)

    monkeypatch.setenv("VERCEL_URL", host)
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("HYDROSHIELD_AGENTS_READY_URL", url)
    app = FastAPI()
    register(app, lambda: "Page available.", httpx.MockTransport(receive))
    client = TestClient(app, base_url=f"https://{host}")
    answer = client.get("/ready", headers=incoming)
    assert answer.status_code == 200 and proof not in answer.text
    assert seen[0].headers.get("cookie") == (f"_vercel_jwt={proof}" if auth == "browser" else None)
    assert seen[0].headers.get("x-vercel-protection-bypass") == (proof if auth == "automation" else None)
    assert "authorization" not in seen[0].headers
    client.get("https://other.example/ready", headers=incoming)
    monkeypatch.setenv("HYDROSHIELD_AGENTS_READY_URL", "https://other.example/ready")
    client.get("/ready", headers=incoming)
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("HYDROSHIELD_AGENTS_READY_URL", url)
    client.get("/ready", headers=incoming)
    assert len(seen) == 4
    for request in seen[1:]:
        assert not {"cookie", "authorization", "x-vercel-protection-bypass"} & set(request.headers)
