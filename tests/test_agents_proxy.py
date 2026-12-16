"""The dashboard forwards a short list of agent requests and keeps nothing."""

import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.agents_proxy import AGENT_COOKIE, agents_router, agents_url


def client(handle) -> TestClient:
    app = FastAPI()
    app.include_router(agents_router("http://127.0.0.1:8790", httpx.MockTransport(handle)))
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_forwards_key_body_origin_and_only_the_agent_cookie():
    seen = []

    def handle(request):
        seen.append(request)
        return httpx.Response(200, json={"key_source": "session"},
                              headers={"set-cookie": f"{AGENT_COOKIE}=new; HttpOnly; SameSite=Strict", "x-internal": "1"})

    browser = client(handle)
    browser.cookies.set(AGENT_COOKIE, "abc")
    browser.cookies.set("hydroshield_intake_run", "private")
    reply = browser.post("/agents/api/key", json={"key": "dummy"}, headers={"Origin": "http://127.0.0.1:8765"})
    assert reply.status_code == 200 and "HttpOnly" in reply.headers["set-cookie"]
    assert "x-internal" not in reply.headers and "dummy" not in reply.text
    (request,) = seen
    assert str(request.url) == "http://127.0.0.1:8790/api/key" and json.loads(request.content) == {"key": "dummy"}
    assert request.headers["host"] == "127.0.0.1:8765" and request.headers["origin"] == "http://127.0.0.1:8765"
    assert request.headers["cookie"] == f"{AGENT_COOKIE}=abc"


def test_refuses_unlisted_paths_and_large_bodies():
    browser = client(lambda request: pytest.fail("must not be forwarded"))
    assert browser.get("/agents/api/secrets").status_code == 422
    assert browser.get("/agents/other/.well-known/agent-card.json").status_code == 422
    assert browser.post("/agents/api/review", content=b"x" * 9000).status_code == 413


def test_reports_a_stopped_service():
    def down(request):
        raise httpx.ConnectError("refused")

    reply = client(down).get("/agents/api/state")
    assert reply.status_code == 503 and "refused" not in reply.text


@pytest.mark.parametrize("url", ["https://example.com", "http://example.com", "http://127.0.0.1:8790/path"])
def test_accepts_only_a_loopback_service(monkeypatch, url):
    monkeypatch.setenv("HYDROSHIELD_AGENTS_URL", url)
    with pytest.raises(ValueError):
        agents_url()
