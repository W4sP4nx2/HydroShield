"""The live check passes against a simulated provider and never reports the key."""

import json
import runpy
from pathlib import Path

import httpx
import pytest

pytest.importorskip("flask")
from backend.agents.app import create_app  # noqa: E402
from tests.agent_mocks import openrouter_tools  # noqa: E402
from tests.test_agents import acting  # noqa: E402

KEY = "sk-or-v1-" + "a" * 32
Site = runpy.run_path(str(Path(__file__).parents[1] / "scripts/live_check.py"))["Site"]


def provider(request):
    if request.url.path.endswith("/key"):
        return httpx.Response(200 if KEY in request.headers["Authorization"] else 401, json={})
    body = json.loads(request.content)
    if "tools" in body:
        return httpx.Response(200, json=openrouter_tools(body, lambda final: {"cited_fact_ids": ["C1"], **(
            {"concern": "NONE"} if final["name"] == "raise_concern" else
            {"action": final["parameters"]["properties"]["action"]["enum"][0], "question_scope": "NO_QUESTION"})}))
    answer = {"answer": "A reading is missing.", "citations": [1], "scope": "ANSWERED"}
    return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}]})


@pytest.mark.parametrize("mode", ["session", "header"])
def test_live_check_covers_the_ai_path(tmp_path, monkeypatch, mode, capsys):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", mode)
    browser = create_app(transport=httpx.MockTransport(provider), state_dir=tmp_path).test_client()

    def forward(request):
        assert request.url.path != "/agents/api/session", "The page owns the role. The proxy refuses this address."
        if request.url.path == "/demo/session":  # The dashboard's part. The agents only check the token.
            acting(browser, json.loads(request.content)["account"].removeprefix("demo-"))
            return httpx.Response(200, json={})
        reply = browser.open(request.url.path.removeprefix("/agents"), method=request.method, data=request.content,
                             headers={name: value for name, value in request.headers.items() if name != "host"})
        return httpx.Response(reply.status_code, content=reply.data)

    site = Site("test", "http://localhost", httpx.MockTransport(forward))
    site.run(KEY)
    results = {row["check"]: row["passed"] for row in site.rows}
    # The simulated provider does not cover the separate route test, and scenes need the local data folder.
    skipped = {"Model and provider", "Camera model service answers", "SAT-01 stays on hold", "SAT-02 stays on hold",
               "Satellite image check"}
    assert [name for name, passed in results.items() if not passed and name not in skipped] == []
    # Without the local model files, the two satellite reviews stop before their "AI steps answered" rows.
    satellite = browser.get("/api/state").json["satellite"]["status"] != "UNAVAILABLE"
    assert len(results) == (28 if satellite else 26) and KEY not in json.dumps(site.rows) + capsys.readouterr().out


def test_rejected_key_stops_the_paid_checks(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    refuse = httpx.MockTransport(lambda request: httpx.Response(401, json={}))
    browser = create_app(transport=refuse, state_dir=tmp_path).test_client()
    site = Site("test", "http://localhost", httpx.MockTransport(lambda request: httpx.Response(
        (reply := browser.open(request.url.path.removeprefix("/agents"), method=request.method, data=request.content,
                               content_type="application/json")).status_code, content=reply.data)))
    site.run(KEY)
    assert [(row["check"], row["passed"]) for row in site.rows][3:] == [("Key check", False), ("Key removed", True)]
