"""Handoffs between agents and people: valid, broken and hostile ones, and the monitor that only tells."""

import copy
import inspect
import json
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("flask")
from pydantic import ValidationError  # noqa: E402

from backend.agents import monitor  # noqa: E402
from backend.agents.contracts import (  # noqa: E402
    EvidenceHandoff, HandoffRecord, Receipt, ReviewResult, TriageHandoff, VisionHandoff, checked, read, receipt_for, record_digest)
from backend.agents.crew import evidence_agent  # noqa: E402
from backend.agents.flow import WRITES, RunState, keep_hold  # noqa: E402
from backend.agents.monitor import HandoverFeed, HandoverNote, ReadOnly, watch  # noqa: E402
from backend.agents.run_contracts import HumanChoice  # noqa: E402
from backend.agents.store import Item, SqliteStore  # noqa: E402
from backend.signal_cases import SIGNALS, Signal  # noqa: E402
from tests.test_agents import CAUTIOUS, acting, make, provider, review  # noqa: E402, F401

AT = "2026-12-17T00:00:00+00:00"


@pytest.fixture
def result(make):  # noqa: F811
    return review(make(), "INTAKE-02").json


def handoff(result, **changes):
    receipt = receipt_for(result, "APPROVE", "Tester", AT, "supervisor", "demo")
    return {"review_id": receipt["review_id"], "case_id": "INTAKE-02", "action": receipt["action"], "handoff_to": receipt["handoff_to"], "hold": True,
            "execution_mode": "LOCAL_SIMULATION", "approved_by": "Tester", "approver_role": "supervisor", "tenant": "demo",
            "receipt_sha256": receipt["record_sha256"], **changes}


VISION = {"status": "READY", "blockers": [], "evidence_basis": "none", "fact": "Ready."}
TRIAGE = {"action": "CHECK_SENSOR_FEED", "cited_fact_ids": ["C1"], "question_scope": "NO_QUESTION"}


def test_every_valid_handoff_passes_unchanged(result):
    receipt = receipt_for(result, "APPROVE", "Tester", AT, "supervisor", "demo")
    for model, value in ((EvidenceHandoff, evidence_agent("INTAKE-02")), (VisionHandoff, VISION), (TriageHandoff, TRIAGE), (ReviewResult, result),
                         (Receipt, receipt), (HandoffRecord, handoff(result))):
        assert checked(model, value) == value


@pytest.mark.parametrize("changes", [
    {"hold": False}, {"hold": None}, {"hold": "yes"}, {"handoff_to": "Water-quality analyst"}, {"handoff_to": "Duty operator"}, {"handoff_to": None},
    {"action": "REFER_WATER_QUALITY"}, {"action": "RELEASE_HOLD"}, {"tenant": "Demo Site"}, {"tenant": "a:b"}, {"approver_role": "admin"},
    {"case_id": "INTAKE 02"}, {"receipt_sha256": "0"}, {"execution_mode": "LIVE"}, {"approved_by": ""}, {"release": True}, {"note": "extra"}])
def test_a_broken_handoff_to_a_person_is_refused(result, changes):
    with pytest.raises(ValidationError):
        read(HandoffRecord, handoff(result, **changes))


@pytest.mark.parametrize("missing", ["review_id", "case_id", "action", "handoff_to", "hold", "execution_mode", "approved_by", "receipt_sha256"])
def test_a_handoff_with_a_missing_field_is_refused(result, missing):
    with pytest.raises(ValidationError):
        read(HandoffRecord, {name: value for name, value in handoff(result).items() if name != missing})


@pytest.mark.parametrize("step", range(6))
def test_no_step_of_the_chain_can_drop_the_hold(result, step):
    changed = copy.deepcopy(result)
    if step == 5:
        changed["hold"] = False
    else:
        changed["trace"][step]["hold"] = False
    with pytest.raises(ValidationError):
        read(ReviewResult, changed)


def test_a_receipt_cannot_drop_the_hold_even_with_a_new_hash(result):
    receipt = {**receipt_for(result, "APPROVE", "Tester", AT, "supervisor", "demo"), "hold": False}
    receipt["record_sha256"] = record_digest(receipt)
    with pytest.raises(ValidationError):
        read(Receipt, receipt)


def test_the_flow_itself_gives_no_step_a_way_to_drop_a_hold():
    assert [keep_hold(*pair) for pair in ((False, False), (False, True), (True, False), (True, True))] == [False, True, True, True]
    assert "held" not in WRITES["person"] | WRITES["triage"] | WRITES["citations"] | WRITES["review"]
    assert "hold" not in HumanChoice.model_fields and set(WRITES) <= {"monitor", *WRITES} and "monitor" not in WRITES
    assert RunState.model_config["extra"] == "forbid"


# ---- the monitor ------------------------------------------------------------------------------------------------------

def test_the_monitor_can_only_read():
    reader = ReadOnly(object(), "local")
    assert [name for name in dir(reader) if not name.startswith("_")] == ["rows"]
    assert not {"action", "decision", "release", "approve", "reject", "refer"} & {*HandoverNote.model_fields, *HandoverFeed.model_fields}
    code = inspect.getsource(monitor)
    assert not any(word in code for word in (".append(scope", "store.append", ".decide(", ".change(", "Flow", "Item", "methods="))
    assert code.count("@app.") == 1 and '@app.get("/api/handovers")' in code


def kinds(client):
    return [note["kind"] for note in client.get("/api/handovers").json["notes"]]


def test_watching_changes_nothing(make):  # noqa: F811
    client = make()
    review(client, "INTAKE-02")
    store = client.application.config["HYDROSHIELD_RUNS"].store
    before, state = store.count(), client.get("/api/state").json["cases"]
    for _ in range(3):
        client.get("/api/handovers")
    assert store.count() == before and client.get("/api/state").json["cases"] == state
    for method in ("post", "put", "delete", "patch"):
        assert getattr(client, method)("/api/handovers").status_code == 405


def test_a_run_in_order_needs_no_note(make):  # noqa: F811
    client = make()
    trace = review(client, "INTAKE-02").json["review_id"]
    assert kinds(client) == []
    client.post("/api/decision", json={"review_id": trace, "decision": "APPROVE", "reviewer": "T"})
    feed = client.get("/api/handovers").json
    assert feed == {"notes": [], "runs": 1, "decisions": 1, "older": 0, "agreed": 1}


def test_a_rejected_step_is_a_note_until_the_run_is_labelled(make):  # noqa: F811
    client = make()
    trace = review(client, "INTAKE-02").json["review_id"]
    client.post("/api/decision", json={"review_id": trace, "decision": "REJECT", "reviewer": "T"})
    note, = client.get("/api/handovers").json["notes"]
    assert note["kind"] == "PERSON_DISAGREED" and note["hold"] is True and "stands" in note["text"]
    assert all(item["case_id"] != "INTAKE-02" for item in client.get("/api/cards").json["cards"])  # The supervisor is done.
    acting(client, "analyst")
    card = next(item for item in client.get("/api/cards").json["cards"] if item["kind"] == "HANDOVER_CHECK")
    assert card["id"] == note["id"] and card["hold"] is True and (card["roles"], card["group"]) == (["analyst"], "REVIEW")
    assert client.post("/api/cards/ack", json={"card_id": card["id"]}).status_code == 200
    assert "HANDOVER_CHECK" not in {item["kind"] for item in client.get("/api/cards").json["cards"]}
    assert client.get(f"/api/runs/{trace}").json["decision"] == "REJECT"  # The person's decision stands.
    client.post(f"/api/runs/{trace}/label", json={"label": "BAD", "reason": "WRONG_STEP", "note": ""})
    assert kinds(client) == []


def test_approving_over_a_concern_is_a_note(make):  # noqa: F811
    client = make(provider(CAUTIOUS, {"concern": "SOURCES_DISAGREE", "cited_fact_ids": ["C1"]}))
    client.post("/api/key", json={"key": "sk-or-v1-" + "a" * 64})
    result = review(client, "INTAKE-02").json
    assert result["concern"]["code"] == "SOURCES_DISAGREE", result["notice"]
    client.post("/api/decision", json={"review_id": result["review_id"], "decision": "APPROVE", "reviewer": "T"})
    feed = client.get("/api/handovers").json
    assert [note["kind"] for note in feed["notes"]] == ["PERSON_DISAGREED"] and (feed["decisions"], feed["agreed"]) == (1, 0)


def test_the_same_evidence_three_times_may_be_a_false_alarm(make):  # noqa: F811
    client = make()
    traces = [review(client, "WATER-01").json["review_id"] for _ in range(2)]
    assert kinds(client) == []
    traces.append(review(client, "WATER-01").json["review_id"])
    note, = client.get("/api/handovers").json["notes"]
    assert note["kind"] == "LIKELY_FALSE_ALARM" and note["review_id"] == traces[-1] and note["hold"] is True


def rows(client):
    return client.application.config["HYDROSHIELD_RUNS"].store


def test_a_single_spike_may_be_a_false_alarm_and_keeps_its_hold(make):  # noqa: F811
    client = make()
    review(client, "FLOOD-01")
    real = SIGNALS["FLOOD-01"]
    spike = Signal("FLOOD-01", real.at, (("02:10", 2.18), ("02:15", 2.20), ("02:20", 2.62)), real.second)  # Only the last one is over the band.
    records, now = ReadOnly(rows(client), "local"), datetime.now(UTC)
    assert watch(records, now)["notes"] == []
    note, = watch(records, now, {"FLOOD-01": spike})["notes"]
    assert note["kind"] == "LIKELY_FALSE_ALARM" and note["hold"] is True and "stays on hold" in note["text"]


def test_a_handover_goes_stale_after_half_an_hour(make):  # noqa: F811
    client = make()
    first = review(client, "INTAKE-01").json["review_id"]
    second = review(client, "INTAKE-01").json["review_id"]
    records, now = ReadOnly(rows(client), "local"), datetime.now(UTC)
    assert watch(records, now + timedelta(minutes=29))["notes"] == []
    note, = watch(records, now + timedelta(minutes=31))["notes"]
    assert note["kind"] == "STALE_HANDOVER" and note["review_id"] == second != first and note["hold"] is False
    client.post("/api/decision", json={"review_id": second, "decision": "APPROVE", "reviewer": "T"})
    assert watch(ReadOnly(rows(client), "local"), now + timedelta(hours=9))["notes"] == []


def test_a_missing_record_is_found_on_both_sides(tmp_path, result):
    receipt = receipt_for(result, "APPROVE", "Tester", AT, "supervisor", "demo")
    now = datetime.now(UTC)
    for name, item in (("a", Item("receipt", receipt["review_id"], receipt)), ("b", Item("handoff", receipt["review_id"], handoff(result)))):
        store = SqliteStore(tmp_path / f"{name}.sqlite3")
        store.append("local", item)
        assert [note["kind"] for note in watch(ReadOnly(store, "local"), now)["notes"]] == ["MISSING_RECORD"]
    store.append("local", Item("receipt", receipt["review_id"], receipt))
    assert watch(ReadOnly(store, "local"), now)["notes"] == []


def test_the_same_problem_is_one_note_and_watching_again_adds_nothing(make):  # noqa: F811
    client = make()
    traces = []
    for _ in range(4):
        traces.append(review(client, "INTAKE-02").json["review_id"])
        client.post("/api/decision", json={"review_id": traces[-1], "decision": "REJECT", "reviewer": "T"})
    first, again = (client.get("/api/handovers").json for _ in range(2))
    note, = first["notes"]
    assert first == again and (note["kind"], note["seen"], note["review_id"]) == ("PERSON_DISAGREED", 4, traces[-1])
    client.post(f"/api/runs/{traces[-1]}/label", json={"label": "BAD", "reason": "WRONG_STEP", "note": ""})
    assert kinds(client) == []  # One label answers all four.
    other = review(client, "FLOOD-01").json["review_id"]
    client.post("/api/decision", json={"review_id": other, "decision": "REJECT", "reviewer": "T"})
    assert [(note["case_id"], note["seen"]) for note in client.get("/api/handovers").json["notes"]] == [("FLOOD-01", 1)]


@pytest.mark.parametrize("case", ["INTAKE-01", "INTAKE-02", "FLOOD-01", "WATER-01"])
def test_a_forward_always_writes_its_handoff(make, case):  # noqa: F811
    client = make()
    trace = review(client, case).json["review_id"]
    receipt = client.post("/api/decision", json={"review_id": trace, "decision": "APPROVE", "reviewer": "T"}).json
    handoff_row, = [json.loads(row.body) for row in rows(client).rows("handoff", "local")]
    assert handoff_row["review_id"] == trace and handoff_row["receipt_sha256"] == receipt["record_sha256"] and receipt["tenant"]
    assert kinds(client) == []


def test_decisions_imported_from_before_handoffs_were_kept_make_no_note(tmp_path, result):
    """They have no run to open, so nobody could ever close such a note."""
    store = SqliteStore(tmp_path / "old.sqlite3")
    for number, decision in enumerate(("APPROVE", "REJECT")):
        receipt = receipt_for({**result, "review_id": str(number) * 32}, decision, "Tester", AT, "supervisor", "demo")
        old = {name: value for name, value in receipt.items() if name not in ("tenant", "reviewer_role")}
        store.append("local", Item("receipt", old["review_id"], {**old, "record_sha256": record_digest(old)}))
    assert watch(ReadOnly(store, "local"), datetime.now(UTC)) == {"notes": [], "runs": 0, "decisions": 2, "older": 2, "agreed": 1}


def test_the_monitor_sees_one_visitor_only(make):  # noqa: F811
    client = make()
    review(client, "INTAKE-02")
    for scope in ("someone-else", "city-b:local"):
        assert watch(ReadOnly(rows(client), scope), datetime.now(UTC) + timedelta(days=1)) == {"notes": [], "runs": 0, "decisions": 0, "older": 0, "agreed": 0}
    assert json.dumps(acting(client, "everyone").get("/api/handovers").json)
