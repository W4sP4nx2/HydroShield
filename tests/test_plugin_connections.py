"""Exercise the signed dashboard routes and the actual MCP transport without external traffic."""

import asyncio
import json
import sqlite3
from contextlib import closing
from hashlib import sha256

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import intake_demo
from backend.plugin_mcp import LIMIT, PLUGINS, VERSION, PluginError, sample
from backend.plugin_routes import PluginHub

BASE = "http://127.0.0.1"
ROOT = "/demo/plugins"
DATA = {
    "earthdata": {"status": "success", "collections": [{"title": "untrusted"}], "total_hits": 27},
    "discharge": {"units": {"river_discharge": "m³/s"}, "days": [{"date": "2026-12-20", "river_discharge": 1.5}]},
    "samples": {"label": "EXTERNAL_CONTEXT", "characteristic": "Turbidity", "count": 2},
}
EXPECTED = {"earthdata": {"count": 27}, "discharge": {"value": 1.5, "date": "2026-12-20"}, "samples": {"count": 2}}


class Provider:
    """NASA uses an SSE session. Our own server answers the two others here without a session."""

    def __init__(self):
        self.calls = []
        self.failure = None
        self.delete_status = 200

    def __call__(self, request):
        assert "cookie" not in request.headers and "authorization" not in request.headers
        key, = [key for key, plugin in PLUGINS.items() if request.url == plugin.url]
        token = request.headers.get("mcp-session-id")
        if request.method == "DELETE":
            assert key == "earthdata" and token == "opaque-session"
            self.calls.append((key, "DELETE"))
            return httpx.Response(self.delete_status)
        assert request.method == "POST"
        body = json.loads(request.content)
        method = body["method"]
        self.calls.append((key, method))
        assert body["jsonrpc"] == "2.0"
        assert token == ("opaque-session" if key == "earthdata" and method != "initialize" else None)
        if method != "initialize":
            assert request.headers["mcp-protocol-version"] == VERSION
        if self.failure and self.failure[0] == method:
            return self.failure[1]()
        headers = {}
        if method == "initialize":
            assert body["params"]["protocolVersion"] == VERSION
            if key == "earthdata":
                headers["Mcp-Session-Id"] = "opaque-session"
            result = {"protocolVersion": VERSION, "capabilities": {"tools": {}}}
        elif method == "notifications/initialized":
            assert "id" not in body
            return httpx.Response(202)
        elif method == "tools/list":
            result = {"tools": [{"name": PLUGINS[key].tool}]}
        else:
            assert method == "tools/call"
            assert body["params"] == {"name": PLUGINS[key].tool, "arguments": PLUGINS[key].arguments}
            result = {"structuredContent": DATA[key], "content": [{"type": "text", "text": "untrusted"}]}
        payload = {"jsonrpc": "2.0", "id": body["id"], "result": result}
        if key != "earthdata":
            return httpx.Response(200, json=payload)
        headers["Content-Type"] = "text/event-stream; charset=utf-8"
        return httpx.Response(200, headers=headers, content=(
            ': ping\r\n\r\ndata: {"method":"notifications/message"}\r\n\r\ndata: ' + json.dumps(payload) + '\r\n\r\n'))


@pytest.fixture
def dashboard(tmp_path, monkeypatch):
    provider = Provider()
    hub = PluginHub(httpx.MockTransport(provider))
    monkeypatch.setattr(intake_demo, "PluginHub", lambda: hub)
    app = intake_demo.create_app(tmp_path / "local.sqlite3")
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 5100), headers={"Origin": BASE}) as client:
        yield client, provider, hub


def login(client, role="analyst"):
    reply = client.post("/demo/session", json={"account": "demo-" + role})
    assert reply.status_code == 200, reply.text


@pytest.mark.parametrize("key", DATA)
def test_lifecycle(dashboard, key):
    client, provider, hub = dashboard
    login(client)
    url = f"{ROOT}/{key}/"
    assert client.get(ROOT).json()[key] == {"connected": False}
    assert client.post(url + "test").status_code == 409
    assert not provider.calls
    for _ in range(2):
        response = client.post(url + "connect")
        assert response.status_code == 200 and response.json()["connected"]
        assert "opaque-session" not in response.text
    assert provider.calls == [(key, m) for m in ("initialize", "notifications/initialized", "tools/list")]
    result = client.post(url + "test")
    assert result.json()["sample"] == EXPECTED[key]
    assert "untrusted" not in result.text and "opaque-session" not in result.text
    assert client.post("/demo/session/renew").is_success
    status = client.get(ROOT)
    assert status.headers["cache-control"] == "no-store" and status.json()[key]["sample"] == EXPECTED[key]
    assert len(provider.calls) == 4
    for _ in range(2):
        assert client.post(url + "disconnect").json() == {"connected": False, "closed": True}
    assert provider.calls.count((key, "DELETE")) == int(key == "earthdata")
    assert client.post(url + "test").status_code == 409 and not hub.active


def test_block_untrusted_requests(dashboard, monkeypatch):
    client, provider, _ = dashboard
    url = ROOT + "/earthdata/connect"
    assert client.get(ROOT).status_code == 401
    assert client.post(url).status_code == 401
    login(client)
    assert client.post(url, headers={"Origin": "https://elsewhere.invalid"}).status_code == 403
    assert client.post(ROOT + "/other/connect").status_code == 404
    assert client.post(ROOT + "/earthdata/call").status_code == 422
    assert client.post(url, json={"url": "https://elsewhere.invalid"}).status_code == 400
    assert client.post(url + "?case=local").status_code == 400
    monkeypatch.setenv("VERCEL", "1")
    assert client.post(url).status_code == 403
    assert not provider.calls


def test_isolation_role_switch_and_logout(dashboard):
    client, provider, hub = dashboard
    login(client)
    url = ROOT + "/earthdata/connect"
    assert client.post(url).is_success
    first = type(client.cookies)(client.cookies)
    client.cookies.clear()
    login(client)
    assert not client.get(ROOT).json()["earthdata"]["connected"]
    assert client.post(ROOT + "/earthdata/test").status_code == 409
    assert client.post(url).is_success and len(hub.active) == 2
    login(client, "operator")
    assert len(hub.active) == 1
    client.cookies = first
    assert client.get(ROOT).json()["earthdata"]["connected"]
    assert client.delete("/demo/session").is_success
    assert not hub.active and provider.calls.count(("earthdata", "DELETE")) == 2


@pytest.mark.parametrize(("status", "error"), [(429, "limit"), (403, "denied"), (307, "unavailable"), (503, "unavailable")])
def test_failed_discovery_releases_session_and_permits_retry(dashboard, status, error):
    client, provider, hub = dashboard
    login(client)
    url = ROOT + "/earthdata/connect"
    provider.failure = ("tools/list", lambda: httpx.Response(status, text="untrusted"))
    reply = client.post(url)
    assert reply.status_code == 502 and reply.json() == {"connected": False, "error": error}
    assert provider.calls[-1] == ("earthdata", "DELETE") and not hub.active
    provider.failure = None
    assert client.post(url).is_success


@pytest.mark.parametrize("broken", [
    lambda: httpx.Response(200, json={"jsonrpc": "2.0", "id": 72, "result": {}}),
    lambda: httpx.Response(200, json={"jsonrpc": "2.0", "id": 2, "error": {"message": "untrusted"}}),
    lambda: httpx.Response(200, headers={"content-type": "text/event-stream"}, content=b"data: " + b"a" * LIMIT),
    lambda: httpx.Response(200, text="unexpected"),
])
def test_invalid_responses_never_connect(dashboard, broken):
    client, provider, hub = dashboard
    login(client)
    provider.failure = ("tools/list", broken)
    assert client.post(ROOT + "/earthdata/connect").json() == {"connected": False, "error": "invalid"}
    assert not hub.active


def test_timeout_clears_previous_result_then_provider_expires(dashboard):
    client, provider, hub = dashboard
    login(client)
    url = ROOT + "/earthdata/"
    assert client.post(url + "connect").is_success
    assert client.post(url + "test").is_success

    def timeout():
        raise httpx.ReadTimeout("untrusted")

    provider.failure = ("tools/call", timeout)
    result = client.post(url + "test").json()
    assert result["connected"] and not result["sample"] and result["error"] == "timeout"
    provider.failure = ("tools/call", lambda: httpx.Response(404))
    assert client.post(url + "test").json() == {"connected": False, "error": "expired"}
    assert not hub.active


def test_disconnect_even_when_remote_fails(dashboard):
    client, provider, hub = dashboard
    login(client)
    assert client.post(ROOT + "/earthdata/connect").is_success
    provider.delete_status = 503
    assert client.post(ROOT + "/earthdata/disconnect").json() == {"connected": False, "closed": False}
    assert not hub.active


def test_idle_cleanup_and_concurrent_actions():
    async def check():
        provider = Provider()
        hub = PluginHub(httpx.MockTransport(provider))
        key = ("one", "earthdata")
        async with hub.locks.setdefault(key, asyncio.Lock()):
            assert await hub.perform(key, "connect") == ({"connected": False, "error": "busy"}, 409)
        assert not provider.calls
        assert (await hub.perform(key, "connect"))[1] == 200
        await hub.release(expired_only=True)
        assert key in hub.active
        hub.active[key].expires = 0
        assert not hub.state(key)["connected"]
        await hub.release(expired_only=True)
        assert not hub.active and provider.calls[-1] == ("earthdata", "DELETE")

    asyncio.run(check())


@pytest.mark.parametrize(("key", "data"), [
    ("samples", {"characteristic": "another", "count": 2}),
    ("samples", {"characteristic": "Turbidity", "count": True}),
    ("earthdata", {**DATA["earthdata"], "total_hits": True}),
    ("earthdata", {**DATA["earthdata"], "collections": []}),
    ("discharge", {**DATA["discharge"], "units": {"river_discharge": "ft/s"}}),
    ("discharge", {**DATA["discharge"], "days": [{"date": "2026-12-20", "river_discharge": float("nan")}]}),
])
def test_invalid_sample(key, data):
    with pytest.raises(PluginError):
        sample(key, {"structuredContent": data})
    with pytest.raises(PluginError):
        sample(key, {"isError": True, "structuredContent": DATA[key]})


@pytest.mark.parametrize("name", DATA)
def test_five_minute_idle_and_explicit_disconnect(dashboard, monkeypatch, name):
    client, provider, hub = dashboard
    clock = [1000.0]
    monkeypatch.setattr("backend.plugin_routes.monotonic", lambda: clock[0])
    login(client)
    path = f"{ROOT}/{name}/"
    assert client.post(path + "reconnect").status_code == 409
    assert not provider.calls
    result = client.post(path + "connect")
    assert result.json()["seconds"] == 300
    for flag in ("HttpOnly", "SameSite=strict", "Path=/demo/plugins"):
        assert flag in result.headers["set-cookie"]
    assert client.post(path + "test").json()["sample"] == EXPECTED[name]
    provider.calls.clear()
    clock[0] += 299
    assert client.get(ROOT).json()[name]["seconds"] == 1
    assert client.post(path + "reconnect").json()["seconds"] == 1
    clock[0] += 1
    assert client.get(ROOT).json()[name] == {"connected": False, "reconnect": True}
    assert not provider.calls  # Neither status nor a live connection opened another session.
    assert client.post(path + "reconnect", headers={"Origin": "https://elsewhere.invalid"}).status_code == 403
    assert client.post(path + "reconnect", json={"url": "custom"}).status_code == 400
    assert not provider.calls
    resumed = client.post(path + "reconnect").json()
    assert resumed == {"connected": True, "sample": None, "seconds": 300}
    assert provider.calls.count((name, "initialize")) == 1 and (name, "tools/call") not in provider.calls
    assert client.post(path + "test").json()["sample"] == EXPECTED[name]

    stale = type(client.cookies)(client.cookies)
    provider.delete_status = 503
    assert not client.post(path + "disconnect").json()["connected"]
    client.cookies = stale
    assert client.get(ROOT).json()[name] == {"connected": False}
    assert client.post(path + "reconnect").status_code == 409
    assert not hub.active and provider.calls.count((name, "initialize")) == 1


def test_reconnect_requires_same_browser_account_and_live_session(dashboard):
    client, provider, _ = dashboard
    path = ROOT + "/earthdata/"
    login(client)
    assert client.post(path + "connect").is_success
    saved = type(client.cookies)(client.cookies)
    assert client.delete("/demo/session").is_success
    assert client.post(path + "reconnect").status_code == 401
    login(client, "operator")
    assert client.post(path + "reconnect").status_code == 409
    client.cookies.clear()
    login(client)
    assert client.post(path + "reconnect").status_code == 409
    client.cookies = saved
    assert client.post(path + "reconnect").status_code == 401
    login(client)
    assert client.post(path + "reconnect").json()["connected"]
    assert provider.calls.count(("earthdata", "initialize")) == 2


def test_reconnect_failure_keeps_choice_until_disconnect(dashboard):
    client, provider, hub = dashboard
    login(client)
    path = ROOT + "/samples/"
    provider.failure = ("initialize", lambda: httpx.Response(503))
    assert client.post(path + "connect").status_code == 502
    assert client.post(path + "reconnect").status_code == 409
    provider.failure = None
    assert client.post(path + "connect").is_success
    next(iter(hub.active.values())).expires = 0
    asyncio.run(hub.release(expired_only=True))
    provider.failure = ("initialize", lambda: httpx.Response(429))
    assert client.post(path + "reconnect").json()["error"] == "limit"
    assert client.get(ROOT).json()["samples"] == {"connected": False, "reconnect": True}
    assert client.post(path + "disconnect").is_success
    assert client.post(path + "reconnect").status_code == 409


def test_a_failed_reconnect_pauses_further_tries(dashboard):
    client, provider, hub = dashboard
    login(client)
    url = f"{ROOT}/samples/"
    assert client.post(url + "connect").json()["connected"]
    hub.active.clear()  # As after five idle minutes.
    provider.failure = ("initialize", lambda: httpx.Response(503))
    before = len(provider.calls)
    assert client.post(url + "reconnect").json()["error"] == "unavailable"
    assert len(provider.calls) == before + 1
    for _ in range(3):  # Tab switches during the pause reach no provider.
        paused = client.post(url + "reconnect")
        assert paused.status_code == 429 and paused.json() == {"connected": False, "reconnect": True, "error": "wait"}
    assert len(provider.calls) == before + 1
    provider.failure = None
    assert client.post(url + "connect").json()["connected"]  # A click still works.


def test_remembered_plugins_survive_a_restart(tmp_path, monkeypatch):
    """Outside cluster mode the choice is kept in a small local file, never the session or a token."""
    provider = Provider()
    monkeypatch.setattr(intake_demo, "PluginHub", lambda: PluginHub(httpx.MockTransport(provider)))
    state = tmp_path / "local.sqlite3"

    def start():
        return TestClient(intake_demo.create_app(state), base_url=BASE, client=("127.0.0.1", 5100), headers={"Origin": BASE})

    with start() as client:
        login(client)
        assert client.post(ROOT + "/samples/connect").json()["connected"]
        saved = type(client.cookies)(client.cookies)
    # Inspect the live row. SQLite builds differ in how they erase deleted pages.
    choice_db = state.with_suffix(".plugins.sqlite3")
    token = saved.get("mcp_analyst_samples", path="/demo/plugins")
    with closing(sqlite3.connect(choice_db)) as db:
        assert db.execute("SELECT name FROM plugin_choices").fetchall() == [
            (f"mcp-choice:demo-analyst:samples:{sha256(token.encode()).hexdigest()}",)
        ]
    assert token.encode() not in choice_db.read_bytes()
    with start() as client:  # A new process, as after a restart.
        client.cookies = saved
        login(client)
        assert client.get(ROOT).json()["samples"] == {"connected": False, "reconnect": True}
        assert client.post(ROOT + "/samples/reconnect").json()["connected"]
        assert client.post(ROOT + "/samples/disconnect").is_success
    with start() as client:
        client.cookies = saved
        login(client)
        assert client.get(ROOT).json()["samples"] == {"connected": False}
    with closing(sqlite3.connect(choice_db)) as db:
        assert db.execute("SELECT COUNT(*) FROM plugin_choices").fetchone() == (0,)
    assert token.encode() not in choice_db.read_bytes()
