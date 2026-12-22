"""The record log refuses edits, shows any that happen, and exports nothing from a hosted site without its token."""

import csv
import io
import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

pytest.importorskip("flask")
from backend.agents import store as records  # noqa: E402
from backend.agents.app import Sessions  # noqa: E402
from backend.agents.cache import BoundedCache  # noqa: E402
from backend.agents.contracts import ContractError, receipt_for  # noqa: E402
from backend.agents.earth_engine import EarthEngine  # noqa: E402
from backend.agents.store import Item, PostgresStore, SqliteStore, StoreUnavailable, verify  # noqa: E402
from backend.agents.tables import NAMES  # noqa: E402
from tests.test_agents import CAUTIOUS, KEY, acting, make, provider, review  # noqa: E402, F401

AT = "2026-12-{:02d}T20:00:00+00:00"
CARD = {"id": "a" * 16, "kind": "ALERT", "title": "t", "detail": "d", "case_id": None, "review_id": None,
        "hold": False, "created_at": "2026-12-16"}


def seen(number):
    return Item("acknowledgement", f"{number:016x}", {"card_id": f"{number:016x}", "case_id": None, "hold": False}, AT.format(number))


@pytest.fixture(params=["sqlite", "postgres"])
def store(request, tmp_path):
    if request.param == "sqlite":
        yield SqliteStore(tmp_path / "log.sqlite3")
        return
    url = os.getenv("HYDROSHIELD_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set HYDROSHIELD_TEST_DATABASE_URL to an empty test database.")
    found = PostgresStore(url)
    yield found
    with found._connection() as db:
        db.execute(f"DROP TABLE agent_records, agent_schema, {', '.join(f'agent_{name}' for name in NAMES)}")


def tamper(store, statement):
    """Change a row the way someone with full access to the database could."""
    postgres = isinstance(store, PostgresStore)
    with store._connection() as db:
        if postgres:
            db.execute("ALTER TABLE agent_records DISABLE TRIGGER ALL")
        else:
            db.execute("DROP TRIGGER agent_records_no_update")
            db.execute("DROP TRIGGER agent_records_no_delete")
        db.execute(statement)
        if postgres:
            db.execute("ALTER TABLE agent_records ENABLE TRIGGER ALL")


def test_chain_is_intact_and_filters_by_date_and_owner(store):
    assert verify(store)["status"] == "INTACT" and store.count() == 0
    assert store.append("one", seen(1), seen(2)) == 2 and store.append("two", seen(3)) == 1
    assert store.append("one", seen(1)) == 0  # The same thing is recorded once.
    assert [row.seq for row in store.rows()] == [1, 2, 3] and [row.seq for row in store.rows(scope="two")] == [3]
    assert [row.seq for row in store.rows(start="2026-12-02", end="2026-12-02")] == [2]
    check = verify(store)
    assert check["status"] == "INTACT" and check["head_sha256"] == store.rows()[-1].row_sha256


@pytest.mark.parametrize("statement", ["UPDATE agent_records SET scope = 'x'", "DELETE FROM agent_records"])
def test_edits_are_refused(store, statement):
    store.append("one", seen(1))
    with pytest.raises(StoreUnavailable), store._connection() as db:
        db.execute(statement)
    assert verify(store)["status"] == "INTACT" and store.count() == 1


@pytest.mark.parametrize("statement,row", [
    ("UPDATE agent_records SET body = '{}' WHERE seq = 2", 2),
    ("UPDATE agent_records SET recorded_at_utc = '2020-01-01' WHERE seq = 3", 3),
    ("UPDATE agent_records SET scope = 'other' WHERE seq = 1", 1),
    ("DELETE FROM agent_records WHERE seq = 2", 2), ("DELETE FROM agent_records WHERE seq = 1", 1)])
def test_any_changed_or_removed_row_is_found(store, statement, row):
    store.append("one", *(seen(number) for number in range(1, 5)))
    tamper(store, statement)
    check = verify(store)
    assert check["status"] == "BROKEN" and check["first_broken_row"] == row


def test_rows_removed_from_the_end_need_a_saved_hash(store):
    store.append("one", *(seen(number) for number in range(1, 5)))
    saved = verify(store)
    store.append("one", seen(5))
    assert verify(store, saved["rows"], saved["head_sha256"])["matches_saved"] is True
    tamper(store, "DELETE FROM agent_records WHERE seq >= 4")
    assert verify(store)["status"] == "INTACT"  # The chain alone cannot see this.
    assert verify(store, saved["rows"], saved["head_sha256"])["status"] == "BROKEN"


def test_writers_at_the_same_time_keep_one_chain(store):
    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(lambda number: store.append("one", seen(number)), range(1, 25))) == 24
        assert sum(pool.map(lambda _: store.append("two", seen(1)), range(8))) == 1
    assert verify(store)["status"] == "INTACT" and store.count() == 25


def test_one_bad_item_stops_the_whole_change(store):
    with pytest.raises(ContractError):
        store.append("one", seen(1), Item("card", "x", {**CARD, "surprise": 1}))
    assert store.count() == 0


def test_network_database_is_always_encrypted(monkeypatch):
    psycopg = pytest.importorskip("psycopg")
    asked = []

    def connect(**settings):
        asked.append(settings)
        raise psycopg.OperationalError("password=secret")
    monkeypatch.setattr(psycopg, "connect", connect)
    for url in ("postgresql://u:secret@db.example/x", "postgresql://u:secret@db.example/x?sslmode=disable", "postgresql://u:secret@127.0.0.1/x"):
        with pytest.raises(StoreUnavailable) as caught:
            PostgresStore(url)
        assert "secret" not in str(caught.value)
    assert [item.get("sslmode") for item in asked] == ["require", "require", None]


def decide(client, case="INTAKE-02", decision="APPROVE", reviewer="Tester"):
    return client.post("/api/decision", json={
        "review_id": review(client, case).json["review_id"], "decision": decision, "reviewer": reviewer})


def test_decisions_are_exported_as_receipts_and_handoffs(make):  # noqa: F811
    client = make()
    first, second = decide(client).json, decide(client, "INTAKE-01", "REJECT", "-1 name").json
    receipts = client.get("/api/exports/receipts").json["rows"]
    assert [item["record_sha256"] for item in receipts] == [first["record_sha256"], second["record_sha256"]]
    (handoff,) = client.get("/api/exports/handoffs").json["rows"]
    assert handoff["handoff_to"] == "OT lead" and handoff["hold"] and handoff["receipt_sha256"] == first["record_sha256"]
    reply = client.get("/api/exports/receipts?format=csv")
    rows = list(csv.DictReader(io.StringIO(reply.text)))
    assert reply.mimetype == "text/csv" and "attachment" in reply.headers["Content-Disposition"]
    assert rows[1]["reviewer"] == "'-1 name" and len(rows) == 2  # A spreadsheet must not run it as a formula.
    assert client.get("/api/exports/receipts?from=2000-01-01&to=2000-01-02").json["rows"] == []
    assert client.get("/api/exports/verify").json["status"] == "INTACT"


@pytest.mark.parametrize("path,code", [
    ("receipts?from=yesterday", 400), ("receipts?from=2026-12-02&to=2026-12-01", 400), ("receipts?format=xml", 400),
    ("alerts", 404), ("verify?rows=1", 400), ("verify?rows=-1&sha256=x", 400)])
def test_bad_export_requests_are_refused(make, path, code):  # noqa: F811
    assert make().get(f"/api/exports/{path}").status_code == code


def test_hosted_site_needs_a_token_and_keeps_visitors_apart(make, monkeypatch):  # noqa: F811
    monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", "header")
    client = make()
    other = acting(client.application.test_client(), "supervisor")
    assert decide(client).status_code == 200
    assert client.get("/api/exports/receipts").status_code == 403
    monkeypatch.setenv("HYDROSHIELD_EXPORT_TOKEN", "test-token")
    assert client.get("/api/exports/receipts").status_code == 401
    allowed = client.get("/api/exports/receipts", headers={"Authorization": "Bearer test-token"})
    assert len(allowed.json["rows"]) == 1 and client.get("/api/exports/verify").status_code == 200
    open_cases = lambda who: {card["case_id"] for card in who.get("/api/cards").json["cards"]}  # noqa: E731
    assert "INTAKE-02" not in open_cases(client) and "INTAKE-02" in open_cases(other)


def test_failed_store_records_nothing_and_says_so(make, monkeypatch):  # noqa: F811
    client = make()
    sent = {"review_id": review(client).json["review_id"], "decision": "APPROVE", "reviewer": "T"}

    def broken(*_):
        raise sqlite3.OperationalError("/private/path")
    with monkeypatch.context() as patch:
        patch.setattr(SqliteStore, "_lock", broken)
        reply = client.post("/api/decision", json=sent)
    assert reply.status_code == 503 and "private" not in reply.text
    assert client.post("/api/decision", json=sent).status_code == 200


def test_old_text_ledger_is_copied_once(make, tmp_path):  # noqa: F811
    receipt = receipt_for(review(make()).json, "APPROVE", "Tester", AT.format(1), "supervisor", "demo")
    (tmp_path / "agents.sqlite3").unlink()
    text = json.dumps(receipt) + "\n{bad line}\n"
    (tmp_path / "decisions.jsonl").write_text(text)
    for _ in range(2):
        assert [item["reviewer"] for item in make().get("/api/exports/receipts").json["rows"]] == ["Tester"]
    assert (tmp_path / "decisions.jsonl").read_text() == text


def test_reviewed_card_closes_but_the_case_stays_on_hold(make):  # noqa: F811
    client = make(role="energy")
    feed = client.get("/api/cards").json
    card = next(item for item in feed["cards"] if item["case_id"] == "INTAKE-02")
    after = client.post("/api/cards/ack", json={"card_id": card["id"]}).json
    assert after["unread"] == feed["unread"] - 1 and card["id"] not in {item["id"] for item in after["cards"]}
    assert client.post("/api/cards/ack", json={"card_id": card["id"]}).status_code == 404
    alert = next(item for item in client.get("/api/alerts").json["alerts"] if item["source"] == "INTAKE-02")
    assert alert["kind"] == "CASE_HELD" and review(client, "INTAKE-02").json["hold"]
    assert client.post("/api/cards/ack", json={"card_id": card["id"], "hold": False}).status_code == 400


def test_challenger_concern_is_a_card_until_a_person_decides(make):  # noqa: F811
    client = make(provider(triage=CAUTIOUS, challenge={"concern": "SOURCES_DISAGREE", "cited_fact_ids": ["L1"]}))
    client.post("/api/key", json={"key": KEY})
    result = review(client).json
    concerns = lambda: [card for card in client.get("/api/cards").json["cards"] if card["kind"] == "CHALLENGER_CONCERN"]  # noqa: E731
    assert [card["review_id"] for card in concerns()] == [result["review_id"]]
    client.post("/api/decision", json={"review_id": result["review_id"], "decision": "REJECT", "reviewer": "T"})
    assert concerns() == []


def test_cache_limits_items_bytes_and_age():
    now = [0.0]
    cache = BoundedCache(items=2, max_bytes=10, seconds=5, clock=lambda: now[0])
    cache.put("a", 1, 4)
    cache.put("b", 2, 4)
    assert cache.get("a") == 1
    cache.put("c", 3, 4)  # Too many items: the least recently used one leaves.
    assert cache.get("b") is None and cache.get("a") == 1 and len(cache) == 2
    cache.put("d", 4, 10)
    assert len(cache) == 1 and cache.get("d") == 4
    cache.put("e", 5, 11)
    assert cache.get("e") is None
    now[0] = 5
    assert cache.get("d") is None and len(cache) == 0


def test_same_question_reuses_the_answer_until_the_key_is_removed(make):  # noqa: F811
    seen_requests = []
    client = make(provider(seen=seen_requests))
    client.post("/api/key", json={"key": KEY})
    review(client)
    calls = len(seen_requests)
    again = review(client).json
    assert len(seen_requests) == calls and all(item["cached"] and item["tokens"] == 0 for item in again["usage"])
    client.delete("/api/key")
    assert review(client).json["mode"] == "RULES_ONLY"
    client.post("/api/key", json={"key": KEY})
    review(client)
    assert len(seen_requests) == calls * 2


def test_refused_answer_is_not_reused(make):  # noqa: F811
    seen_requests = []
    client = make(provider(triage={"action": "OPEN_VALVE", "cited_fact_ids": ["R1"], "question_scope": "NO_QUESTION"}, seen=seen_requests))
    client.post("/api/key", json={"key": KEY})
    review(client)
    review(client)
    assert len(seen_requests) == 9  # One key check, then a planner, a specialist and two triage calls for each question.


def test_key_is_removed_when_nobody_comes_back(monkeypatch):
    now, forgotten = [0.0], []
    monkeypatch.setattr("backend.agents.app.monotonic", lambda: now[0])
    sessions = Sessions(forgotten.append)
    name, session = sessions.get(None)
    sessions.keep_key(session, KEY)
    assert sessions._timer.daemon
    sessions._timer.cancel()
    now[0] = 3601
    sessions._tick()
    assert forgotten == [KEY] and sessions.peek(name) is None and sessions._timer is None


def test_earth_engine_keeps_only_a_few_files(tmp_path):
    import numpy as np

    earth = EarthEngine(tmp_path, project="test-project")
    scene = {name: np.zeros(4, "uint16") for name in ("rgb", "green", "swir", "clear")} | {"provenance": {}}
    for number in range(12):
        path = tmp_path / f"SAT-{number:02d}.npz"
        earth._save(path, scene)
        os.utime(path, (number, number))
    assert len(list(tmp_path.glob("*.npz"))) == 8 and earth._load(tmp_path / "SAT-11.npz") is None  # It is too old.
