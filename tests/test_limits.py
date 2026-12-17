"""Limits on AI requests and decisions, the list of allowed sites, and the removal of old working data."""

import json
import os
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("flask")
from backend.agents import limits as module  # noqa: E402
from backend.agents.app import CORS_PATHS, allowed_origins, create_app  # noqa: E402
from backend.agents.cleanup import keep_days, sweep  # noqa: E402
from backend.agents.http_input import RequestError  # noqa: E402
from backend.agents.limits import LIMITS, Limits  # noqa: E402
from backend.agents.store import Item, SqliteStore, verify  # noqa: E402
from tests.test_agents import acting, make, provider, review  # noqa: E402, F401
from tests.test_record_tables import FakeRedis  # noqa: E402

PUBLIC, LOCAL, EVIL = "https://hydroshield-demo.vercel.app", "http://127.0.0.1:8765", "https://evil.example"


def spend(limits, kind, visitor, times):
    """How many of these requests went through."""
    done = 0
    for _ in range(times):
        try:
            limits.spend(kind, visitor)
            done += 1
        except RequestError as error:
            assert error.status == 429 and error.message in (LIMITS[kind].own, LIMITS[kind].shared) and 0 < error.retry_after <= LIMITS[kind].seconds
    return done


@pytest.mark.parametrize("kind", LIMITS)
def test_each_visitor_and_each_tenant_has_a_limit(kind):
    clock = [1_700_000_000.0]
    limits, limit = Limits("demo", now=lambda: clock[0]), LIMITS[kind]
    assert spend(limits, kind, "a", limit.visitor + 5) == limit.visitor
    assert spend(limits, kind, "b", 1) == 1  # One visitor never uses up another's share.
    assert sum(spend(limits, kind, f"v{number}", limit.visitor) for number in range(limit.tenant // limit.visitor + 2)) == limit.tenant - limit.visitor - 1
    assert spend(Limits("city-b", now=lambda: clock[0]), kind, "a", 1) == 1
    clock[0] += limit.seconds
    assert spend(limits, kind, "a", 1) == 1


def test_copies_of_the_service_share_one_count():
    redis = FakeRedis()
    copies = [Limits("demo", lambda: (redis, (ConnectionError,)), lambda: 1_700_000_000.0) for _ in range(3)]
    assert sum(spend(copy, "decision", "a", 10) for copy in copies) == LIMITS["decision"].visitor
    assert not any("a" in name.split(":")[4:5] for name in getattr(redis, "data", {}))  # Only a fingerprint of the visitor is kept.


def test_a_silent_redis_does_not_remove_the_limit():
    class Down:
        def pipeline(self, **_):
            raise ConnectionError
    assert spend(Limits("demo", lambda: (Down(), (ConnectionError,))), "decision", "a", 25) == LIMITS["decision"].visitor


def test_the_routes_use_the_limits(make, monkeypatch):  # noqa: F811
    monkeypatch.setitem(module.LIMITS, "decision", LIMITS["decision"]._replace(visitor=2))
    monkeypatch.setitem(module.LIMITS, "ai", LIMITS["ai"]._replace(visitor=2))
    client = make(provider())
    body = {"review_id": "f" * 32, "decision": "APPROVE", "reviewer": "T"}
    replies = [client.post("/api/decision", json=body) for _ in range(3)]
    assert [reply.status_code for reply in replies] == [404, 404, 429] and int(replies[2].headers["Retry-After"]) > 0
    assert review(client).status_code == 200  # Without a key, the rules cost nothing and have no AI limit.
    assert client.post("/api/key", json={"key": "sk-or-v1-" + "a" * 64}).status_code == 200
    codes = [review(client).status_code for _ in range(2)] + [client.post("/api/hydro/chat", json={"message": "Why is INTAKE-02 on hold?"}).status_code]
    assert codes == [200, 200, 429]


@pytest.mark.parametrize("text", ["*", "https://*.vercel.app", "hydroshield-demo.vercel.app", f"{PUBLIC}/", f"{PUBLIC}/page", "http://example.org",
                                  "null", "https://user@example.org", "ftp://example.org"])
def test_only_exact_addresses_can_be_allowed(text):
    with pytest.raises(ValueError, match="HYDROSHIELD_CORS_ORIGINS"):
        allowed_origins(text)


def test_the_allowed_sites_are_compared_exactly(tmp_path, monkeypatch):
    assert allowed_origins("") == set() and allowed_origins(f"{PUBLIC}, {LOCAL}") == {PUBLIC, LOCAL}
    monkeypatch.setenv("HYDROSHIELD_CORS_ORIGINS", f"{PUBLIC},{LOCAL}")
    client = create_app(state_dir=tmp_path).test_client()
    ask = lambda path, origin: client.options(path, headers={"Origin": origin, "Access-Control-Request-Method": "POST"})  # noqa: E731
    for origin in (PUBLIC, LOCAL):
        for path in CORS_PATHS:
            reply = ask(path, origin)
            assert reply.status_code == 204 and reply.headers["Access-Control-Allow-Origin"] == origin
            assert "Access-Control-Allow-Credentials" not in reply.headers and "Origin" in reply.headers["Vary"]
        for path in ("/api/decision", "/api/session", "/api/cards/ack", "/api/intake", "/api/exports/receipts", "/api/handovers", "/api/events"):
            assert "Access-Control-Allow-Origin" not in ask(path, origin).headers, path  # Decisions and records stay on our own page.
    for origin in (EVIL, "null", f"{PUBLIC}.evil.example", PUBLIC.replace("https", "http"), f"{LOCAL}0", PUBLIC.upper()):
        reply = ask("/api/review", origin)
        assert reply.status_code == 403 and "Access-Control-Allow-Origin" not in reply.headers, origin
        assert client.post("/api/review", json={"case_id": "INTAKE-01"}, headers={"Origin": origin}).status_code == 403


NOW = datetime(2026, 12, 17, tzinfo=UTC)


def old_log(folder, days, *more):
    store = SqliteStore(folder / "agents.sqlite3")
    for number, age in enumerate((days, *more)):
        at = (NOW - timedelta(days=age)).isoformat()
        store.append("local", Item("note", f"n{number}", {"agent": "challenger", "case_id": "INTAKE-02", "trace_id": "a" * 32, "text": "Note."}, at))
    return folder / "agents.sqlite3"


def test_cleanup_never_touches_records_without_the_setting(tmp_path, monkeypatch):
    monkeypatch.delenv("HYDROSHIELD_KEEP_RECORD_DAYS", raising=False)
    log = old_log(tmp_path, 4000)
    assert sweep(tmp_path, NOW) == {"leftovers": 0, "archived": 0, "removed": 0} and SqliteStore(log).count() == 1


def test_old_records_move_to_an_archive_first_and_go_later(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDROSHIELD_KEEP_RECORD_DAYS", "90")
    log = old_log(tmp_path, 100, 5)
    assert sweep(tmp_path, NOW)["archived"] == 1 and not log.exists()
    archived, = (tmp_path / "archive").iterdir()
    assert verify(SqliteStore(archived))["status"] == "INTACT" and SqliteStore(archived).count() == 2
    assert sweep(tmp_path, NOW + timedelta(days=84))["removed"] == 0  # Its newest record is younger than 90 days.
    assert sweep(tmp_path, NOW + timedelta(days=86))["removed"] == 1 and not archived.exists()


@pytest.mark.parametrize("value", ["0", "29", "-90", "ninety", "1.5"])
def test_a_wrong_number_of_days_stops_the_start(monkeypatch, tmp_path, value):
    monkeypatch.setenv("HYDROSHIELD_KEEP_RECORD_DAYS", value)
    with pytest.raises(ValueError, match="KEEP_RECORD_DAYS"):
        keep_days()
    with pytest.raises(ValueError, match="KEEP_RECORD_DAYS"):
        create_app(state_dir=tmp_path)


def test_leftover_visitor_files_go_after_a_day(tmp_path):
    (tmp_path / "visitors").mkdir()
    old, new, other = tmp_path / "visitors/a.sqlite3", tmp_path / "visitors/b.sqlite3", tmp_path / "keep.txt"
    for path, age in ((old, 2), (new, 0), (other, 400)):
        path.write_bytes(b"x")
        at = (NOW - timedelta(days=age)).timestamp()
        os.utime(path, (at, at))
    assert sweep(tmp_path, NOW)["leftovers"] == 1 and not old.exists() and new.exists() and other.exists()


def test_saved_steps_of_a_run_go_after_a_week_and_its_records_stay(make):  # noqa: F811
    client = make()
    first = review(client, "INTAKE-02").json["review_id"]
    path = client.application.config["HYDROSHIELD_RUNS"].store._path
    with sqlite3.connect(path) as db:
        db.execute("UPDATE agent_checkpoints SET saved_at = ?", ((datetime.now(UTC) - timedelta(days=8)).isoformat(),))
    second = review(client, "INTAKE-02").json["review_id"]
    with sqlite3.connect(path) as db:
        assert {row[0] for row in db.execute("SELECT DISTINCT thread_id FROM agent_checkpoints")} == {second}
    assert client.get(f"/api/runs/{first}").status_code == 200 and client.get("/api/exports/verify").json["status"] == "INTACT"
    assert json.dumps(acting(client, "supervisor").post("/api/decision", json={"review_id": first, "decision": "REJECT", "reviewer": "T"}).json)
