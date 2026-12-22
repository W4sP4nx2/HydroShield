"""The plain tables hold every result of a run, never a key or a question, and survive a move between service copies."""

import json
import re
import sqlite3

import httpx
import pytest

pytest.importorskip("flask")
from backend import signal_cases  # noqa: E402
from backend.agents.app import create_app  # noqa: E402
from backend.agents.store import SqliteStore, StoreUnavailable  # noqa: E402
from backend.agents.tables import NAMES  # noqa: E402
from tests.test_agents import KEY, acting, make, provider, review  # noqa: E402, F401

KEY_SHAPES = re.compile(r"sk-or-v1-|sk-(proj|ant)-|AIza[\w-]{20}|gsk_\w{20}|hf_\w{20}|BEGIN [A-Z ]*PRIVATE KEY")
QUESTION = "Does the zebra valve matter?"


def test_a_run_with_ai_fills_every_table_and_leaks_nothing(make, tmp_path):  # noqa: F811
    choice = {"action": "CHECK_SENSOR_FEED", "cited_fact_ids": ["R2"], "question_scope": "NOT_IN_EVIDENCE"}
    client = make(provider(triage=choice, challenge={"concern": "MISSING_OR_STALE_DATA", "cited_fact_ids": ["R2"]}))
    client.post("/api/key", json={"key": KEY})
    result = review(client, "INTAKE-02", QUESTION).json
    trace = result["review_id"]
    assert result["mode"] == "AI_ASSISTED"
    assert client.post("/api/decision", json={"review_id": trace, "decision": "APPROVE", "reviewer": "Tester"}).status_code == 200
    assert client.post(f"/api/runs/{trace}/label", json={"label": "GOOD", "note": ""}).status_code == 200
    store = client.application.config["HYDROSHIELD_RUNS"].store
    rows = {name: store.read(f"SELECT * FROM agent_{name}") for name in NAMES}  # noqa: S608
    assert all(rows.values()), [name for name, found in rows.items() if not found]
    assert all(row["tenant_id"] == "demo" and row["created_at"] and row["record_seq"] for found in rows.values() for row in found)
    run, calls = rows["runs"][0], rows["model_calls"]
    assert run["role"] == "supervisor" and run["tokens"] == sum(call["tokens"] for call in calls) and run["provider"] == "OpenRouter"
    assert {call["agent"] for call in calls} == {"research", "triage", "challenger"} and len(calls) > 2  # One row for each call.
    assert [hold["state"] for hold in rows["holds"]] == ["SET", "KEPT"] and rows["holds"][0]["set_by"] == "evidence"
    assert rows["decisions"][0]["reviewer_role"] == "supervisor" and rows["handoffs"][-1]["to_step"] == "OT lead"
    assert all(step["payload_sha256"] for step in rows["handoffs"])
    written = json.dumps(rows)
    assert KEY not in written and "zebra" not in written and not KEY_SHAPES.search(written)


def test_a_failed_call_keeps_its_reason_and_status(make):  # noqa: F811
    client = make(httpx.MockTransport(lambda request: httpx.Response(
        200 if request.method == "GET" else 429, json={"data": {}} if request.method == "GET" else {"error": {"message": "secret text"}})))
    client.post("/api/key", json={"key": KEY})
    assert review(client, "INTAKE-02").json["mode"] == "RULES_FALLBACK"
    calls = client.application.config["HYDROSHIELD_RUNS"].store.read("SELECT * FROM agent_model_calls")
    assert calls and calls[0]["error_category"] == "RATE_LIMIT" and calls[0]["provider_status"] == 429
    assert "secret text" not in json.dumps(calls)


def test_tables_refuse_changes_and_fill_from_an_older_log(make, tmp_path):  # noqa: F811
    client = make()
    trace = review(client, "INTAKE-02").json["review_id"]
    client.post("/api/decision", json={"review_id": trace, "decision": "REJECT", "reviewer": "T"})
    store = client.application.config["HYDROSHIELD_RUNS"].store
    for statement in ("UPDATE agent_decisions SET decision = 'APPROVE'", "DELETE FROM agent_holds", "DELETE FROM agent_runs",
                      "UPDATE agent_case_events SET kind = 'decided'", "DELETE FROM agent_case_events"):
        with pytest.raises(StoreUnavailable), store._connection() as db:
            db.execute(statement)
    before = {name: store.read(f"SELECT * FROM agent_{name}") for name in NAMES}  # noqa: S608
    with sqlite3.connect(tmp_path / "agents.sqlite3") as db:  # As it was before these tables existed.
        for name in (*NAMES, "case_events", "schema"):
            db.execute(f"DROP TABLE agent_{name}")
    again = SqliteStore(tmp_path / "agents.sqlite3")
    assert again.version == 2 and before == {name: again.read(f"SELECT * FROM agent_{name}") for name in NAMES}  # noqa: S608
    assert before["decisions"] and SqliteStore(tmp_path / "agents.sqlite3").read("SELECT COUNT(*) AS n FROM agent_runs") == [{"n": 1}]


def test_another_copy_of_a_hosted_service_takes_the_decision(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", "header")
    first, second, third = (acting(create_app(transport=provider(), state_dir=tmp_path).test_client(), "supervisor") for _ in range(3))
    trace = review(first, "INTAKE-02").json["review_id"]
    visitor = first.get_cookie("hydroshield_agents").value
    body = {"review_id": trace, "decision": "APPROVE", "reviewer": "T"}
    assert third.post("/api/decision", json=body).status_code == 404  # Another visitor.
    second.set_cookie("hydroshield_agents", visitor)
    assert second.post("/api/decision", json=body).json["hold"] is True
    assert second.get("/api/runs").json["runs"][0]["decision"] == "APPROVE" and third.get("/api/runs").json["runs"] == []
    third.set_cookie("hydroshield_agents", "made-up")
    third.get("/api/state")
    assert third.get_cookie("hydroshield_agents").value != "made-up"


@pytest.mark.parametrize("case_id,action,role", [
    ("FLOOD-01", "REQUEST_FIELD_CHECK", "Field verification lead"), ("WATER-01", "REQUEST_LAB_SAMPLE", "Qualified laboratory")])
def test_a_signal_stays_on_hold_and_claims_nothing(make, case_id, action, role):  # noqa: F811
    client = make()
    result = review(client, case_id).json
    assert result["hold"] and result["action"] == action and "placeholder" in result["facts"]["B1"]
    text = " ".join(result["facts"].values()).lower()
    assert not any(word in text for word in ("contaminated", "unsafe", "illness", "violation", "potable"))
    receipt = client.post("/api/decision", json={"review_id": result["review_id"], "decision": "APPROVE", "reviewer": "T"}).json
    assert receipt["hold"] and receipt["handoff_to"] == role
    alert = next(item for item in client.get("/api/alerts").json["alerts"] if item["source"] == case_id)
    assert alert["kind"] == "CASE_HELD" and not alert["needs_person"]  # Decided, and still on hold.


def test_one_source_alone_does_not_meet_a_signal_rule():
    flood, water = signal_cases.SIGNALS["FLOOD-01"], signal_cases.SIGNALS["WATER-01"]
    assert signal_cases.is_met(flood) and signal_cases.is_met(water)
    for signal, second in ((flood, (1.2, 1.2)), (water, (1, 2))):
        weaker = signal_cases.Signal(signal.case_id, signal.at, signal.readings, second)
        packet = signal_cases.packet(signal.case_id, weaker)
        assert packet["default_action"] == "REQUEST_MORE_EVIDENCE" and packet["state"] == "HELD"


class FakeRedis:
    """As much of Redis as the visitor store uses. `down` makes every call fail, and `full` every save."""

    def __init__(self):
        self.kept, self.lists, self.down, self.full, self.calls = {}, {}, False, False, 0

    def _work(self):
        self.calls += 1
        if self.down:
            raise ConnectionError

    def lock(self, name, **options):
        return self

    def acquire(self):
        self._work()
        return True

    release = _work

    def pipeline(self, transaction):
        return Batch(self)

    def get(self, key):
        self._work()
        return self.kept.get(key)

    def set(self, key, value, ex):
        self._work()
        assert 0 < ex <= 6 * 3600
        if self.full:
            raise OSError("OOM command not allowed when used memory > 'maxmemory'.")
        self.kept[key] = value

    def incr(self, key):
        self._work()
        self.kept[key] = self.kept.get(key, 0) + 1
        return self.kept[key]

    def expire(self, key, seconds):
        self._work()

    def hset(self, key, field, value):
        self._work()
        self.lists.setdefault(key, {})[field.encode()] = value.encode()

    def hgetall(self, key):
        self._work()
        return dict(self.lists.get(key, {}))

    def hdel(self, key, *fields):
        self._work()
        for field in fields:
            self.lists[key].pop(field.encode(), None)

    def delete(self, *keys):
        self._work()
        for key in keys:
            self.kept.pop(key, None)

    def info(self, part):
        self._work()
        return {"memory": {"used_memory": 2048}, "stats": {"instantaneous_ops_per_sec": 3}, "clients": {"connected_clients": 2}}[part]


class Batch:
    def __init__(self, redis):
        self.redis, self.work = redis, []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def __getattr__(self, name):
        return lambda *values, **named: self.work.append((name, values, named))

    def execute(self):
        return [getattr(self.redis, name)(*values, **named) for name, values, named in self.work]


def hosted(tmp_path, monkeypatch, redis, name, visitor=None):
    monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", "header")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = create_app(transport=provider(), state_dir=tmp_path / name)
    app.config["HYDROSHIELD_RUNS"].store._redis = redis
    client = acting(app.test_client(), "supervisor")
    if visitor:
        client.set_cookie("hydroshield_agents", visitor)
    return client


def files(redis):
    return {name: value for name, value in redis.kept.items() if isinstance(value, bytes)}


def test_copies_share_a_visitors_records_through_redis(tmp_path, monkeypatch):
    pytest.importorskip("redis")
    redis = FakeRedis()
    first = hosted(tmp_path, monkeypatch, redis, "one")
    trace = review(first, "WATER-01").json["review_id"]
    visitor = first.get_cookie("hydroshield_agents").value
    second = hosted(tmp_path, monkeypatch, redis, "two", visitor)
    body = {"review_id": trace, "decision": "APPROVE", "reviewer": "T"}
    stranger = hosted(tmp_path, monkeypatch, redis, "three")
    assert stranger.post("/api/decision", json=body).status_code == 404
    assert second.post("/api/decision", json=body).json["hold"] is True
    assert first.post("/api/decision", json=body).status_code == 409  # The first copy sees it too.
    assert first.get("/api/runs").json["runs"][0]["decision"] == "APPROVE" and stranger.get("/api/runs").json["runs"] == []
    assert first.get("/api/exports/verify").json["status"] == "INTACT"
    assert "temporary" in first.get("/api/state").json["records_note"]
    assert visitor not in str(redis.kept) and max(map(len, files(redis).values())) < 64 * 1024
    assert not list((tmp_path / "one/visitors").iterdir())  # No file stays behind.
    key = max(files(redis), key=lambda name: len(redis.kept[name]))
    redis.kept[key] = redis.kept[key][:-1] + b"x"  # A changed record is not loaded.
    assert first.get("/api/runs").json["runs"] == []


def test_the_service_keeps_working_without_redis_and_says_so(tmp_path, monkeypatch):
    pytest.importorskip("redis")
    redis = FakeRedis()
    client = hosted(tmp_path, monkeypatch, redis, "one")
    redis.down = True
    trace = review(client, "INTAKE-02").json["review_id"]
    assert client.post("/api/decision", json={"review_id": trace, "decision": "REJECT", "reviewer": "T"}).status_code == 200
    detail = next(item["detail"] for item in client.get("/ready").json["checks"] if item["name"] == "record_store")
    assert "does not answer" in detail and "redis://" not in detail


def test_an_unencrypted_redis_needs_the_owners_permission(tmp_path, monkeypatch):
    from backend.agents.shared import problem

    monkeypatch.delenv("HYDROSHIELD_ALLOW_PLAIN_REDIS", raising=False)
    assert "not encrypted" in problem("redis://user:secret@redis.example.com:1") and "secret" not in problem("redis://user:secret@redis.example.com:1")
    assert problem("rediss://redis.example.com:1") is None and problem("redis://127.0.0.1:1") is None
    assert problem("http://redis.example.com")
    monkeypatch.setenv("HYDROSHIELD_ALLOW_PLAIN_REDIS", "1")
    assert problem("redis://redis.example.com:1") is None


def test_the_shared_store_keeps_to_its_limit_and_drops_the_oldest_visitor(tmp_path, monkeypatch):
    pytest.importorskip("redis")
    from backend.agents import shared

    monkeypatch.setattr(shared, "LOOK_EVERY", 1)
    redis, clock = FakeRedis(), [1_000_000]
    monkeypatch.setattr(shared, "time", lambda: clock[0])
    people = []
    for number in range(4):
        people.append(hosted(tmp_path, monkeypatch, redis, f"copy-{number}"))
        assert review(people[-1], "WATER-01").status_code == 200
        clock[0] += 10
        if number == 1:
            monkeypatch.setattr(shared, "MAX_TOTAL", int(sum(map(len, files(redis).values())) * 1.6))  # Room for three.
    assert len(files(redis)) == 3 and people[0].get("/api/runs").json["runs"] == []
    assert all(person.get("/api/runs").json["runs"] for person in people[1:])
    used = people[-1].get("/api/overview").json["records"]
    assert used["visitors"] == 3 and used["kept_kb"] <= used["limit_kb"] and used["removed_early"] == 1
    clock[0] += 7 * 3600
    assert review(people[3], "FLOOD-01").status_code == 200 and people[3].get("/api/overview").json["records"]["visitors"] == 1


def test_one_visitor_cannot_flood_the_shared_store(tmp_path, monkeypatch):
    pytest.importorskip("redis")
    from backend.agents import shared

    redis = FakeRedis()
    monkeypatch.setattr(shared, "time", lambda: 1_000_000)
    monkeypatch.setattr(shared, "MAX_CHANGES", 2)
    client = hosted(tmp_path, monkeypatch, redis, "one")
    client.get("/api/state")
    redis.calls = 0
    assert review(client, "INTAKE-02").status_code == 200 and redis.calls <= 12
    codes = [review(client, "INTAKE-02").status_code for _ in range(3)]
    assert codes[-1] == 429 and client.get("/api/runs").status_code == 200


def test_a_full_redis_is_reported_and_the_visitor_can_go_on(tmp_path, monkeypatch):
    pytest.importorskip("redis")
    redis = FakeRedis()
    client = hosted(tmp_path, monkeypatch, redis, "one")
    redis.full = True
    trace = review(client, "INTAKE-02").json["review_id"]
    detail = next(item["detail"] for item in client.get("/ready").json["checks"] if item["name"] == "record_store")
    assert "Redis is full" in detail
    assert client.post("/api/decision", json={"review_id": trace, "decision": "REJECT", "reviewer": "T"}).status_code == 200
