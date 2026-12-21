"""Stop and start real isolated PostgreSQL and Redis containers with fresh app instances."""
from contextlib import contextmanager
from uuid import uuid4

import httpx
import pytest

from tests.test_cluster import dashboard, isolated


@isolated
def test_local_restart(tmp_path, monkeypatch):
    from backend.cluster import jobs, local
    from backend.cluster.plugins import SharedHub
    from hydroshield import cluster
    from tests.test_plugin_connections import EXPECTED, Provider, login

    provider = Provider()
    monkeypatch.setattr("backend.cluster.plugins.SharedHub", lambda: SharedHub(httpx.MockTransport(provider)))
    folder = tmp_path / ("hs-restart-" + uuid4().hex[:12])

    @contextmanager
    def boot(phase):
        with local.stores(folder, tests=True) as env, monkeypatch.context() as patch:
            for key, value in env.items():
                patch.setenv(key, value)
            try:
                with dashboard(tmp_path / phase) as app:
                    yield app
            finally:
                cluster.cache().close()
                cluster._redis.cache_clear()

    try:
        root = "/demo/plugins"
        with boot("first") as first:
            login(first)
            for name, sample in EXPECTED.items():
                assert first.post(f"{root}/{name}/connect").json()["connected"]
                assert first.post(f"{root}/{name}/test").json()["sample"] == sample
            response = first.post("/demo/cluster/jobs", json={"kind": "rust"})
            assert response.status_code == 202
            job = response.json()
            cookies = first.cookies

        provider.calls.clear()
        with boot("second") as second, dashboard(tmp_path / "other") as other:
            second.cookies = cookies
            assert second.post("/demo/session/renew").status_code == 200
            assert second.get(job["url"]).json()["state"] == "queued"
            assert jobs.claim("rust")["id"] == job["id"]
            login(other)
            assert other.get(job["url"]).status_code == 404
            assert not any(row["connected"] for row in other.get(root).json().values())
            state = second.get(root).json()
            assert not provider.calls
            for name, expected in EXPECTED.items():
                assert state[name]["connected"] and state[name]["sample"] == expected
                assert second.post(f"{root}/{name}/test").json()["sample"] == expected
                assert state[name]["reconnect"] and 0 < state[name]["seconds"] <= 300
                assert other.post(f"{root}/{name}/reconnect").status_code == 409
            assert not any(method == "initialize" for _, method in provider.calls)
            # Let the connections expire while the apps are offline. The preferences must survive.
            index = cluster.prefix() + "mcp:active"
            db = cluster.cache()
            members = db.zrange(index, 0, -1)
            assert len(members) == 3
            db.zadd(index, {member: db.time()[0] - 1 for member in members})
            cookies = second.cookies
            assert other.post(f"{root}/earthdata/connect").is_success
            revoked = type(other.cookies)(other.cookies)
            assert other.delete("/demo/session").is_success

        provider.calls.clear()
        with boot("reopened") as reopened, dashboard(tmp_path / "replica") as replica:
            reopened.cookies = cookies
            replica.cookies = cookies
            state = reopened.get(root).json()
            assert all(state[name] == {"connected": False, "reconnect": True} for name in EXPECTED)
            assert not provider.calls
            for name in EXPECTED:
                url = f"{root}/{name}/"
                assert reopened.post(url + "reconnect").json()["connected"]
                assert replica.post(url + "reconnect").json()["connected"]
                assert provider.calls.count((name, "initialize")) == 1
                assert (name, "tools/call") not in provider.calls
                assert not replica.post(url + "disconnect").json()["connected"]
                assert reopened.post(url + "reconnect").status_code == 409

        with boot("third") as third:
            third.cookies = cookies
            assert not any(row["connected"] for row in third.get(root).json().values())
            for name in EXPECTED:
                assert third.post(f"{root}/{name}/test").status_code == 409
                assert third.post(f"{root}/{name}/reconnect").status_code == 409
            third.cookies = revoked
            assert third.get(root).status_code == 401
    finally:
        local.remove(folder)  # Leave no containers or volumes behind.
