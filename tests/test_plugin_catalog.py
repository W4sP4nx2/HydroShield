"""Only reviewed metadata can enter the bundled directory. No network access in tests."""

import json
from pathlib import Path
from urllib.parse import quote

import httpx
import pytest

from backend.plugin_mcp import PLUGINS
from scripts.refresh_plugin_catalog import OFFICIAL, OWN, REGISTRY, SOURCES, snapshot

ROOT = Path(__file__).resolve().parents[1]


def registry(changes=None):
    paths = {}

    for name, repo, url in SOURCES.values():
        listing = {
            "server": {"name": name, "version": "1.2.3", "description": "</script>",
                       "remotes": [{"type": "streamable-http", "url": url}]},
            "_meta": {OFFICIAL: {"status": "active", "isLatest": True, "publishedAt": "2026-03-02T01:00:00Z"}},
        }
        repository = {"full_name": repo, "stargazers_count": 7, "archived": False}
        if changes:
            changes(listing["server"], listing["_meta"][OFFICIAL], repository)
        paths[REGISTRY + quote(name, safe="") + "/versions/latest"] = listing
        paths["https://api.github.com/repos/" + repo] = repository

    def respond(request):
        assert request.method == "GET"
        return httpx.Response(200, json=paths.pop(str(request.url)))

    return httpx.Client(transport=httpx.MockTransport(respond))


def parse(script):
    return json.loads(script.split("window.HydroShieldRegistry = ", 1)[1].strip().removesuffix(";"))


def test_snapshot_matches_reviewed_names_sources_and_endpoints():
    with registry() as client:
        script = snapshot(client)
    assert "</script>" not in script
    saved = (ROOT / "frontend/demo/plugin-registry.js").read_text()
    for data in (parse(script), parse(saved)):
        assert set(data["entries"]) == set(SOURCES) | set(OWN) == set(PLUGINS)
        for key, entry in data["entries"].items():
            if key in OWN:  # HydroShield's own server, on this computer.
                assert entry == OWN[key] and entry["endpoint"] == PLUGINS[key].url
                continue
            assert (entry["id"], entry["repo"], entry["endpoint"]) == SOURCES[key] and entry["endpoint"] == PLUGINS[key].url
            assert entry["published"] <= data["checked"]


@pytest.mark.parametrize("change", [
    lambda server, meta, repo: server.update(name="other/server"),
    lambda server, meta, repo: server.update(version="1.0.0</script>"),
    lambda server, meta, repo: server["remotes"][0].update(url="https://other.invalid/mcp"),
    lambda server, meta, repo: server.update(repository={"url": "https://other.invalid/repo"}),
    lambda server, meta, repo: meta.update(status="deleted"),
    lambda server, meta, repo: meta.update(isLatest=False),
    lambda server, meta, repo: meta.update(publishedAt="2026-01-01"),
    lambda server, meta, repo: repo.update(archived=True),
    lambda server, meta, repo: repo.update(stargazers_count=-1),
])
def test_refresh_rejects_unreviewed_changes(change):
    with registry(change) as client, pytest.raises(ValueError):
        snapshot(client)


def test_refresh_does_not_follow_a_redirect():
    redirect = httpx.MockTransport(lambda request: httpx.Response(302, headers={"location": "https://other.invalid"}))
    with httpx.Client(transport=redirect) as client, pytest.raises(httpx.HTTPStatusError):
        snapshot(client)
