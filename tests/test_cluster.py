"""Run the isolated integration suite with python -m backend.cluster.local --test-only."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import os
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from hydroshield.evaluation import replay_worker as replay
from hydroshield.evaluation.replay_contract import Frame, rust_source

isolated = pytest.mark.skipif(os.getenv("HYDROSHIELD_CLUSTER_TEST") != "1", reason="Isolated cluster required")


@pytest.fixture(scope="module", autouse=True)
def isolated_stores(tmp_path_factory):
    if os.getenv("HYDROSHIELD_CLUSTER_TEST") != "1":
        yield
        return
    from backend.cluster.local import remove, stores
    folder = tmp_path_factory.mktemp("cluster") / ("hs-test-" + uuid4().hex[:12])
    try:
        with stores(folder, tests=True) as env, pytest.MonkeyPatch.context() as patch:
            for key, value in env.items():
                patch.setenv(key, value)
            yield
    finally:
        remove(folder)  # Leave no containers or volumes behind.


def test_worker_does_not_receive_human_or_ingress_keys():
    from backend.cluster.local import child_env
    names = ["HYDROSHIELD_" + name for name in
             ("MCP_KEY", "JWT_SECRET", "APPROVAL_HMAC_KEY", "ROUTING_KEY", "PROXY_KEY")]
    env = dict.fromkeys(names, "unused")
    for name in ("rust", "ml", "alerts", "storage"):
        assert not set(names).intersection(child_env(name, env, {}))


def test_contract_matches_worker(tmp_path):
    from scripts.build_replay import write_contract

    write_contract(tmp_path)
    assert rust_source() == (tmp_path / "contract.rs").read_text()
    built = replay.CRATE / "src/contract.rs"
    if replay.WORKER.exists() or built.exists():
        assert rust_source() == built.read_text()
    with pytest.raises(ValueError):
        replay.windows(b"\x02", True)
    for width in (0, 2**31, 1.0, "2", True):
        with pytest.raises(ValueError):
            Frame(operation="W", length=2, width=width)


@contextmanager
def dashboard(folder):
    from backend.intake_demo import create_app
    base = "http://localhost:8870"
    app = create_app(folder / "state.sqlite3")
    headers = {"Origin": base, "X-HS-Proxy": os.environ["HYDROSHIELD_PROXY_KEY"], "X-Request-ID": uuid4().hex}
    with TestClient(app, base_url=base, client=("127.0.0.1", 9000), headers=headers) as client:
        client.cookies.set("hydroshield_agents", "x" + uuid4().hex + "1234567890")
        yield client


@isolated
def test_rehearse_exact_import(tmp_path, monkeypatch):
    from backend.agents.checkpoints import CheckpointStore
    from backend.agents.store import PostgresStore, SqliteStore, Item, verify
    from backend.cluster.migrate import rehearse
    from backend.intake_demo import DemoLedger
    from backend.intake_rehearsal import evaluated_cases, acknowledgement_for
    from backend.app.audit import AuditLedger
    from backend.app.auth import Principal
    from hydroshield.roles import tenant

    paths = {key: tmp_path / (key + ".sqlite3") for key in ("intake", "routing", "audit", "agents")}
    with monkeypatch.context() as patch:
        patch.delenv("HYDROSHIELD_CLUSTER")
        ledger = DemoLedger(paths["intake"])
        ack = acknowledgement_for(evaluated_cases()["INTAKE-01"], "Trial")
        ledger.write_acknowledgement("trial", ack)
        src = SqliteStore(paths["agents"])
        CheckpointStore(src)
        src.append("trial", Item("intake", "a", {"case_id": "INTAKE-01", "step": "ACKNOWLEDGED",
                                                 "role": "operator", "tenant": tenant()}))
        for name in ("routing", "audit"):
            audit = AuditLedger(paths[name], os.urandom(32))
            actor = Principal("trial", frozenset())
            audit.create_review(review_id=name, principal=actor, release_id="demo", jurisdiction="demo",
                                basin_id="demo", summary="Trial", proposed_record={"hold": True})
            token = audit.approve(name, Principal("supervisor", frozenset()), expires_in_seconds=60)
            audit.commit(review_id=name, principal=actor, approval_receipt=token["approval_receipt"], record={"hold": True})
    result = rehearse(paths)
    assert result["intake.intake_acknowledgement_receipts"] == result["agents.agent_records"] == 1
    assert result["routing.audit_records"] == result["audit.audit_records"] == 1
    assert verify(src)["head_sha256"] == verify(PostgresStore(os.environ["DATABASE_URL"]))["head_sha256"]
    assert ledger.read_acknowledgements("trial")[(ack.case_id, ack.evidence_sha256)] == ack
    with pytest.raises(ValueError, match="empty"):
        rehearse(paths)


@isolated
def test_mcp_across_replicas(tmp_path, monkeypatch):
    from backend.cluster.plugins import SharedHub
    from tests.test_plugin_connections import Provider, EXPECTED, login
    provider = Provider()
    monkeypatch.setattr("backend.cluster.plugins.SharedHub", lambda: SharedHub(httpx.MockTransport(provider)))
    with dashboard(tmp_path / "one") as first, dashboard(tmp_path / "other") as other:
        login(first)
        login(other)
        for name in EXPECTED:
            assert first.post(f"/demo/plugins/{name}/connect").json()["connected"]
        assert not any(row["connected"] for row in other.get("/demo/plugins").json().values())
        cookies = dict(first.cookies)
    with dashboard(tmp_path / "two") as second, dashboard(tmp_path / "three") as third:
        second.cookies = cookies
        third.cookies = cookies
        for name, expected in EXPECTED.items():
            url = f"/demo/plugins/{name}/"
            result = second.post(url + "test")
            assert result.json()["sample"] == expected and "opaque-session" not in result.text
            assert not third.post(url + "disconnect").json()["connected"]
            assert second.post(url + "test").status_code == 409
        assert third.post("/demo/plugins/earthdata/connect").status_code == 200
        assert third.delete("/demo/session").status_code == 200
        assert second.get("/demo/plugins").status_code == 401


@isolated
def test_fence_late_test_and_expiry():
    from backend.cluster.plugins import SharedHub
    from tests.test_plugin_connections import Provider
    async def exercise():
        provider = Provider()
        started, finish = asyncio.Event(), asyncio.Event()

        async def provider_call(request):
            if b"tools/call" in request.content:
                started.set()
                await finish.wait()
            return provider(request)
        a, b = (SharedHub(httpx.MockTransport(provider_call)) for _ in range(2))
        key = uuid4().hex, "earthdata"
        assert (await a.perform(key, "connect"))[1] == 200
        task = asyncio.create_task(a.perform(key, "test"))
        await asyncio.wait_for(started.wait(), 5)
        assert (await b.perform(key, "test"))[1] == 409
        assert (await b.perform(key, "disconnect"))[1] == 200
        finish.set()
        assert (await task)[1] == 409 and not a.state(key)["connected"]
        await a.perform(key, "connect")
        a.db.zadd(a.index, {a.keys(key)[1]: 1})
        assert not b.state(key)["connected"]
        await b.release(expired_only=True)
        assert a.read(key) is None
    asyncio.run(exercise())


@isolated
def test_recovery_and_cross_owner(tmp_path):
    from backend.cluster import jobs
    from backend.cluster.db import transaction
    from tests.test_plugin_connections import login
    with dashboard(tmp_path) as a, dashboard(tmp_path) as b:
        login(a)
        login(b)
        key = {"Idempotency-Key": uuid4().hex}
        response = a.post("/demo/cluster/jobs", json={"kind": "rust"}, headers=key)
        duplicate = a.post("/demo/cluster/jobs", json={"kind": "rust"}, headers=key)
        assert duplicate.json()["id"] == response.json()["id"]
        conflict = a.post("/demo/cluster/jobs", json={"kind": "ml", "scene": "SAT-01"}, headers=key)
        assert conflict.status_code == 409
        assert response.status_code == 202
        url = response.json()["url"]
        assert b.get(url).status_code == 404
        job = jobs.claim("rust")
        assert jobs.renew(job)
        with transaction() as db:
            db.execute("UPDATE hs_jobs SET lease_until=now()-interval '1 second' WHERE id=%s", (job["id"],))
        fresh = jobs.claim("rust")
        assert fresh["attempt"] == 2 and fresh["id"] == job["id"]
        assert not jobs.complete(job, {"windows": -1})
        assert jobs.complete(fresh, {"windows": 1})
        assert not jobs.complete(fresh, {"windows": 2})
        assert a.get(url).json()["result"] == {"windows": 1}


@isolated
def test_direct_upload(tmp_path):
    from backend.cluster import objects
    from tests.test_plugin_connections import login
    with dashboard(tmp_path) as a, dashboard(tmp_path) as b, TestClient(objects.service(), base_url="http://localhost") as storage:
        login(a)
        login(b)
        grant = a.post("/demo/cluster/uploads").json()
        submit = {"kind": "rust", "upload": grant["id"]}
        assert a.post("/demo/cluster/jobs", json=submit).status_code == 409
        data = bytes([2]) * objects.SIZE
        headers = {"Content-Type": objects.MIME}
        assert storage.put(grant["path"], content=b"bad", headers=headers).status_code == 422
        assert storage.put(grant["path"], content=data, headers=headers).status_code == 204
        assert storage.put(grant["path"], content=data, headers=headers).status_code == 409
        assert b.post("/demo/cluster/jobs", json=submit).status_code == 409
        assert a.post("/demo/cluster/jobs", json=submit).status_code == 202
        assert a.post("/demo/cluster/jobs", json=submit).status_code == 409


@isolated
def test_post_commit_recovery_and_limits(tmp_path):
    from backend.cluster.outbox import deliver
    from backend.agents.store import PostgresStore
    from backend.cluster.db import transaction
    from tests.test_plugin_connections import login
    with dashboard(tmp_path) as a, dashboard(tmp_path) as b:
        login(a, "operator")
        rows = a.get("/demo/intake/state").json()["cases"]
        evidence = next(row for row in rows if row["case_id"] == "INTAKE-01")["evidence_sha256"]
        b.cookies = a.cookies
        url = "/demo/intake/cases/INTAKE-01/acknowledge"
        data = {"reviewer": "Operator", "evidence_sha256": evidence, "confirmed": True}
        with ThreadPoolExecutor(2) as pool:
            requests = list(pool.map(lambda c: c.post(url, json=data), [a, b]))
        assert requests[0].status_code == 200 and requests[0].json() == requests[1].json()
        assert b.post(url, json={**data, "reviewer": "Another"}).status_code == 409
        for i in range(5):
            assert (a if i % 2 else b).post("/demo/cluster/uploads").status_code == 200
        limited = a.post("/demo/cluster/uploads")
        assert limited.status_code == 429 and int(limited.headers["retry-after"]) > 0
    store = PostgresStore(os.environ["DATABASE_URL"])
    assert deliver(store) == 1 and deliver(store) == 0
    with transaction() as db:
        assert db.execute("SELECT count(*) AS n FROM hs_alerts WHERE delivered").fetchone()["n"] == 1
    assert len([r for r in store.rows("intake") if r.item_key.startswith("intake:")]) == 1


@isolated
@pytest.mark.parametrize("engine", ["langgraph", "adk"])
def test_human_checkpoint_changes_replica(tmp_path, monkeypatch, engine):
    from backend.agents.app import create_app
    from tests.test_plugin_connections import login
    from hydroshield.sessions import ACCESS
    from backend.agents.store import PostgresStore, verify
    from backend.cluster.db import transaction
    with dashboard(tmp_path) as c:
        login(c, "supervisor")
        token = c.cookies.get(ACCESS)
    visitor = uuid4().hex + "12345678901"
    monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", "header")
    monkeypatch.setenv("HYDROSHIELD_A2A_URL", "http://127.0.0.1:1")
    one, two = [create_app(state_dir=tmp_path / engine / name).test_client() for name in ("one", "two")]
    for client in (one, two):
        client.set_cookie("hydroshield_agents", visitor)
        client.set_cookie(ACCESS, token)
    trace = uuid4().hex
    headers = {"X-HS-Proxy": os.environ["HYDROSHIELD_PROXY_KEY"], "X-Request-ID": trace, "Origin": "http://localhost"}
    result = one.post("/api/review", json={"case_id": "INTAKE-02", "engine": engine, "question": ""}, headers=headers)
    assert result.status_code == 200 and result.json["review_id"] == trace
    data = {"review_id": trace, "reviewer": "Supervisor", "decision": "APPROVE"}
    with ThreadPoolExecutor(2) as pool:
        approvals = list(pool.map(lambda c: c.post("/api/decision", json=data, headers=headers), (two, one)))
    assert approvals[0].status_code == approvals[1].status_code == 200
    assert approvals[0].json == approvals[1].json and approvals[1].json["hold"] is True
    assert one.post("/api/decision", json={**data, "decision": "REJECT"}, headers=headers).status_code == 409
    assert two.post("/api/decision", json={**data, "hold": False}, headers=headers).status_code == 400
    with transaction() as db:
        assert db.execute("SELECT count(*) AS n FROM agent_records WHERE kind='receipt' AND item_key=%s",
                          (trace,)).fetchone()["n"] == 1
    assert verify(PostgresStore(os.environ["DATABASE_URL"]))["status"] == "INTACT"


@isolated
def test_unavailable_coordinator_never_resets_limits():
    from redis import RedisError
    from backend.agents.limits import Limits
    from backend.agents.http_input import RequestError

    class Unavailable:
        def pipeline(self, **kwargs):
            raise RedisError()

    limit = Limits("trial", lambda: (Unavailable(), (RedisError,)))
    with pytest.raises(RequestError) as info:
        limit.spend("decision", "visitor")
    assert info.value.status == 503


@isolated
def test_staging_requires_both_ingress_and_admission(tmp_path, monkeypatch):
    import secrets
    from backend.intake_demo import create_app

    site, admission = "https://staging.example.test", secrets.token_urlsafe(48)
    monkeypatch.setenv("HYDROSHIELD_STAGING_ORIGIN", site)
    monkeypatch.setenv("HYDROSHIELD_STAGING_KEY", admission)
    monkeypatch.setenv("RAILWAY_ENVIRONMENT", "trial")
    with TestClient(create_app(tmp_path / "unused"), base_url=site, headers={"Origin": site}) as client:
        assert client.get("/").status_code == 403
        client.headers["X-HS-Proxy"] = os.environ["HYDROSHIELD_PROXY_KEY"]
        assert client.get("/demo/plugins").status_code == 403
        client.headers["X-HS-Admission"] = admission
        assert 'name="hs-cluster" content="staging"' in client.get("/").text
        assert client.get("/demo/plugins").status_code == 401
        assert client.post("/demo/session", json={"account": "demo-analyst"}).status_code == 200
        assert client.get("/demo/plugins").status_code == 200
        del client.headers["X-HS-Admission"]
        assert client.get("/demo/plugins").status_code == 403


@isolated
def test_shared_sanitized_events_and_alert_scope():
    from hydroshield.events import EventLog, EventQuery
    from hydroshield.roles import tenant
    trace = uuid4().hex
    a, b = [EventLog("agents", tenant()) for _ in range(2)]
    a.add("request", "DONE", scope="first", trace_id=trace, route="POST /api/review")
    assert len(b.feed(EventQuery(trace_id=trace), "first").events) == 1
    assert not b.feed(EventQuery(trace_id=trace), "second").events


@isolated
def test_postgres_approval_across_instances(tmp_path):
    from backend.app.audit import AuditLedger, ApprovalInvalid, AuditConflict
    from backend.app.auth import Principal
    key = os.urandom(32)
    first, second = (AuditLedger(tmp_path / (name + ".routing.sqlite3"), key) for name in ("one", "two"))
    actor, supervisor = Principal("intake", frozenset()), Principal("supervisor", frozenset())
    case = uuid4().hex
    first.create_review(review_id=case, principal=actor, release_id="test", jurisdiction="test",
                        basin_id="trial", summary="Synthetic case", proposed_record={"hold": True})
    with pytest.raises(AuditConflict):
        second.approve(case, actor, expires_in_seconds=60)
    token = second.approve(case, supervisor, expires_in_seconds=60)["approval_receipt"]
    args = dict(review_id=case, principal=actor, approval_receipt=token, record={"hold": True})
    assert first.commit(**args)["record"]["hold"]
    with pytest.raises(ApprovalInvalid):
        second.commit(**args)


@isolated
def test_refuse_untrusted_object_data_and_stale_version(tmp_path):
    from backend.cluster import objects, jobs
    from backend.cluster.worker import run
    from backend.cluster.db import transaction
    from tests.test_plugin_connections import login

    with dashboard(tmp_path) as a, TestClient(objects.service(), base_url="http://localhost") as storage:
        login(a)
        grant = a.post("/demo/cluster/uploads").json()
        assert storage.put(grant["path"], content=bytes(objects.SIZE),
                           headers={"Content-Type": objects.MIME}).status_code == 422
        assert a.post("/demo/cluster/jobs", json={"kind": "rust", "upload": grant["id"]}).status_code == 409
    with transaction() as db:
        item = jobs.enqueue(db, "test", uuid4().hex, "ml", {"scene": "SAT-01"})
        db.execute("UPDATE hs_jobs SET version=2 WHERE id=%s", (item["id"],))
    job = jobs.claim("ml")
    run(job, None)
    with transaction() as db:
        row = db.execute("SELECT state,result FROM hs_jobs WHERE id=%s", (item["id"],)).fetchone()
        assert row == {"state": "failed", "result": None}


@isolated
def test_manual_disconnect_during_reconnect_on_another_replica(tmp_path, monkeypatch):
    from threading import Event
    from backend.cluster.plugins import SharedHub
    from hydroshield.sessions import ACCESS
    from tests.test_plugin_connections import Provider, login

    provider = Provider()
    started, finish = Event(), Event()

    async def slow_reopen(request):
        if b'"initialize"' in request.content and ("earthdata", "initialize") in provider.calls:
            started.set()
            assert await asyncio.to_thread(finish.wait, 10)
        return provider(request)

    monkeypatch.setattr("backend.cluster.plugins.SharedHub", lambda: SharedHub(httpx.MockTransport(slow_reopen)))
    with dashboard(tmp_path / "returning") as returning, dashboard(tmp_path / "other-tab") as other:
        login(returning)
        path = "/demo/plugins/earthdata/"
        assert returning.post(path + "connect").is_success
        other.cookies = returning.cookies
        sid = returning.app.state.sessions.signer.read(returning.cookies[ACCESS]).sid
        hub = SharedHub(httpx.MockTransport(provider))
        key = sid, "earthdata"
        hub.db.zadd(hub.index, {hub.keys(key)[1]: 1})
        with ThreadPoolExecutor(max_workers=1) as pool:
            late = pool.submit(returning.post, path + "reconnect")
            try:
                assert started.wait(5)
                assert other.post(path + "disconnect").is_success
            finally:
                finish.set()
            assert late.result(timeout=5).status_code == 409
        assert returning.get("/demo/plugins").json()["earthdata"] == {"connected": False}
        assert returning.post(path + "reconnect").status_code == 409
        assert provider.calls.count(("earthdata", "DELETE")) == 2
