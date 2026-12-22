"""The overview counts and the event log. Keys, names, prompts and file paths never reach a log."""

import json
import logging

import pytest

pytest.importorskip("flask")
pytest.importorskip("langgraph")
from fastapi.testclient import TestClient  # noqa: E402

from backend.agents.overview import SystemOverview  # noqa: E402
from backend.intake_demo import create_app as create_dashboard  # noqa: E402
from hydroshield.events import Event, EventLog, EventQuery, JsonLines, Redact, install, scrub  # noqa: E402
from hydroshield.roles import RoleId  # noqa: E402
from tests.test_agents import KEY, acting, make, provider, review  # noqa: E402, F401

FAKE_KEYS = [KEY, "AQ." + "b" * 30, "AIza" + "c" * 35, "hf_" + "d" * 30, "gsk_" + "e" * 52]
PATHS = ["/Users/someone/Desktop/data/raw.csv", "~/secret/notes.txt", "C:\\Users\\someone\\raw.csv", "/private/tmp/state.sqlite3"]


@pytest.mark.parametrize("secret", [
    *FAKE_KEYS, *PATHS, "someone@example.org", "https://host.example/path?token=1", "Bearer abc123", "postgres://user:pass@db/x"])
def test_the_filter_removes_secrets_and_paths(secret):
    line = scrub(f"Could not read {secret} at 09:05 UTC")
    assert secret not in line and "[removed]" in line and line.startswith("Could not read") and "09:05 UTC" in line


@pytest.mark.parametrize("text", ['reviewer="Zoltan Kis"', "approver_id: Zoltan", '{"question": "Zoltan asks"}', "prompt='Zoltan'"])
def test_the_filter_removes_names_and_prompts(text):
    assert "Zoltan" not in scrub(text)


def test_ordinary_text_is_kept():
    for text in ("Turbidity was 38 NTU at 09:05 UTC.", "status 429, 2 of 6 parts down", "INTAKE-02 stays on hold"):
        assert scrub(text) == text


def test_other_programs_lines_go_through_the_filter():
    try:
        raise FileNotFoundError(PATHS[0])
    except FileNotFoundError as error:
        record = logging.LogRecord("library", logging.ERROR, __file__, 1, "Failed with %s", (KEY,), (type(error), error, error.__traceback__))
    Redact().filter(record)
    line = json.loads(JsonLines().format(record))
    assert line["message"] == "Failed with [removed] (FileNotFoundError)" and "Users" not in json.dumps(line)


def test_install_puts_the_filter_on_the_only_handler(monkeypatch):
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    try:
        install()
        (handler,) = root.handlers
        assert isinstance(handler.filters[0], Redact) and isinstance(handler.formatter, JsonLines)
    finally:
        root.handlers[:] = before
        root.setLevel(level)


@pytest.mark.parametrize("fields", [{"reason": KEY}, {"route": f"GET {PATHS[0]}?x=1"}, {"trace_id": "Zoltan"}, {"note": "free text"}, {"role": "admin"}])
def test_an_event_with_anything_else_in_it_is_refused(fields):
    log = EventLog("agents", "demo")
    log.add("triage", "DONE", **fields)
    (event,) = log.feed(EventQuery()).events
    assert (event.block, event.outcome) == ("log", "EVENT_REFUSED") and str(next(iter(fields.values()))) not in event.model_dump_json()


def test_the_event_list_is_bounded_filtered_and_private():
    log = EventLog("agents", "demo", size=5)
    for number in range(9):
        log.add("triage" if number % 2 else "plan", "DONE", latency_ms=number, level="WARNING" if number == 8 else "INFO", trace_id=f"{number:032x}")
    assert [event.latency_ms for event in log.feed(EventQuery()).events] == [8, 7, 6, 5, 4]
    assert [event.latency_ms for event in log.feed(EventQuery(block="triage")).events] == [7, 5]
    assert [event.latency_ms for event in log.feed(EventQuery(level="WARNING")).events] == [8]
    assert len(log.feed(EventQuery(trace_id=f"{6:032x}")).events) == 1
    log.add("plan", "DONE", scope="visitor-a")
    assert len(log.feed(EventQuery(), "visitor-a").events) == 5 and len(log.feed(EventQuery(), "visitor-b").events) == 4


def test_a_review_is_logged_by_step_without_private_text(make, caplog):  # noqa: F811
    held = {"action": "CHECK_SENSOR_FEED", "cited_fact_ids": ["R2"], "question_scope": "NOT_IN_EVIDENCE"}
    client = make(provider(triage=held))
    with caplog.at_level("INFO"):
        client.post("/api/key", json={"key": KEY})
        result = review(client, "INTAKE-02", "Does the zebra valve matter?").json
        client.post("/api/decision", json={"review_id": result["review_id"], "decision": "REJECT", "reviewer": "Zoltan"})
    feed = client.get(f"/api/events?trace_id={result['review_id']}").json["events"]
    assert {event["block"] for event in feed} == {"plan", "evidence", "vision", "brief", "research", "triage", "challenger", "citations", "guardrail", "review", "person"}
    assert {(event["tenant"], event["role"]) for event in feed} == {("demo", "supervisor")} and all(event["latency_ms"] >= 0 for event in feed)
    assert [event["outcome"] for event in feed if event["block"] == "person"] == ["DONE", "WAITING"]
    written = caplog.text + json.dumps([record.__dict__.get("hydroshield_event") for record in caplog.records]) + client.get("/api/events").text
    assert not any(word in written for word in (KEY, "zebra", "Zoltan", "/Users/", "INTAKE-02 on hold"))


def test_overview_counts_calls_failures_and_cache(make):  # noqa: F811
    client = make(provider())
    empty = client.get("/api/overview").json
    assert (empty["runs_today"], empty["cards_waiting"] > 0, empty["holds_open"]) == (0, True, 5)
    assert empty["decisions_waiting"] == 0
    client.post("/api/key", json={"key": KEY})
    review(client)
    review(client)
    client.post("/api/hydro/chat", json={"message": "Is the water safe to drink?"})
    found = client.get("/api/overview").json
    assert found["ai"][0] == {"provider": "OpenRouter", "calls": 4, "tokens": 40} and found["cache"]["hits"] >= 2
    assert (found["runs_today"], found["effort_today"], found["hydro"]["refused"]) == (2, {"TRIAGE": 2}, 1)
    assert found["peak_memory_mb"] > 0 and SystemOverview.model_validate_json(json.dumps(found))
    assert found["decisions_waiting"] == 1  # Two reviews of one case ask for one decision.
    with pytest.raises(ValueError):
        SystemOverview.model_validate_json(json.dumps({**found, "note": "x"}))


@pytest.mark.parametrize("status, reason", [(401, "INVALID_KEY"), (402, "QUOTA"), (429, "RATE_LIMIT"), (503, "OVERLOADED")])
def test_failures_are_counted_by_reason(make, status, reason):  # noqa: F811
    client = make(provider(status=status))
    client.post("/api/hydro/chat", json={"message": "Why is INTAKE-02 on hold?"}, headers={"X-AI-Key": KEY})
    assert client.get("/api/overview").json["failures"] == {reason: 1}
    event = client.get("/api/events?block=ai_call").json["events"][0]
    assert (event["level"], event["reason"], event["status"]) == ("WARNING", reason, status)


def test_a_discarded_answer_counts_as_a_failure(make):  # noqa: F811
    client = make(provider(triage={"action": "OPEN_VALVE", "cited_fact_ids": ["R1"], "question_scope": "NO_QUESTION"}))
    client.post("/api/key", json={"key": KEY})
    review(client)
    assert client.get("/api/overview").json["failures"] == {"BAD_ANSWER": 1}


@pytest.mark.parametrize("role", list(RoleId))
def test_everyone_sees_the_status_but_only_two_roles_see_the_events(make, tmp_path, role):  # noqa: F811
    client = make(role=role.value)
    dashboard = TestClient(create_dashboard(tmp_path / "intake.sqlite3"), base_url="http://127.0.0.1:8765")
    dashboard.get("/")
    dashboard.post("/demo/session", json={"account": f"demo-{role.value}"}, headers={"Origin": "http://127.0.0.1:8765"})
    expected = 200 if role in (RoleId.SUPERVISOR, RoleId.ENERGY) else 401 if role is RoleId.EVERYONE else 403
    assert client.get("/api/overview").status_code == 200
    assert client.get("/api/events").status_code == dashboard.get("/demo/events").status_code == expected


def test_a_wrong_filter_is_refused_and_the_dashboard_logs_patterns_only(make, tmp_path):  # noqa: F811
    assert make().get("/api/events?sql=1").status_code == 400
    dashboard = TestClient(create_dashboard(tmp_path / "intake.sqlite3"), base_url="http://127.0.0.1:8765")
    dashboard.get("/")
    dashboard.post("/demo/session", json={"account": "demo-supervisor"}, headers={"Origin": "http://127.0.0.1:8765"})
    dashboard.post("/demo/intake/cases/ZOLTAN/acknowledge", json={}, headers={"Origin": "http://127.0.0.1:8765"})
    dashboard.get("/no/such/zoltan/page")
    assert dashboard.get("/demo/events?level=LOUD").status_code == 400
    reply = dashboard.get("/demo/events")
    routes = [event.get("route") for event in reply.json()["events"]]
    assert "POST /demo/intake/cases/{case_id}/acknowledge" in routes and "zoltan" not in reply.text.lower()
    assert Event.model_validate_json(json.dumps(reply.json()["events"][0]))
