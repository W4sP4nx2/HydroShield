"""The LangGraph review: filtered handoffs, one-way holds, saved steps, effort, memory, citations and traces."""

import json
import sqlite3

import httpx
import pytest

pytest.importorskip("flask")
pytest.importorskip("langgraph")
from backend.agents import flow as graph  # noqa: E402
from backend.agents.app import create_app  # noqa: E402
from backend.agents.citations import check  # noqa: E402
from backend.agents.contracts import ContractError, checked  # noqa: E402
from backend.agents.crew import Crew  # noqa: E402
from backend.agents.knowledge import Knowledge  # noqa: E402
from backend.agents.memory import BUDGETS, CaseMemory  # noqa: E402
from backend.agents.providers import Providers  # noqa: E402
from backend.agents.run_contracts import AgentNote, CasePlan, HumanChoice, LabelRequest  # noqa: E402
from backend.agents.store import Item, open_store  # noqa: E402
from tests.test_agents import CAUTIOUS, KEY, acting, make, provider, review  # noqa: E402, F401

AT = "2026-12-16T20:00:00+00:00"
HELD = {"action": "CHECK_SENSOR_FEED", "cited_fact_ids": ["R2"], "question_scope": "NO_QUESTION"}


def keyed(make, **answers):  # noqa: F811
    client = make(provider(**answers))
    client.post("/api/key", json={"key": KEY})
    return client


def trace(client, result):
    return client.get(f"/api/runs/{result['review_id']}").json


@pytest.fixture
def flow(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    down = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503)))

    def build(transport=None, **options):
        return graph.Flow(Crew(Providers(transport or provider()), vision=down), open_store(tmp_path), Knowledge(), **options)
    return build


# ---- effort and plan ----------------------------------------------------------------------------------------------

def test_effort_follows_the_case(make):  # noqa: F811
    seen = []
    client = make(provider(triage=HELD, seen=seen))
    assert review(client).json["effort"] == "RULES" and not seen
    client.post("/api/key", json={"key": KEY})
    held = review(client, "INTAKE-02").json
    assert (held["effort"], [item["agent"] for item in held["usage"]]) == ("FULL", ["triage", "challenger"])
    simple = keyed(make)
    result = review(simple).json
    assert (result["effort"], len(result["usage"]), result["concern"]) == ("TRIAGE", 1, None)
    assert "Not needed" in result["trace"][3]["detail"]


def test_effort_rises_when_the_ai_disagrees_with_the_rules(make):  # noqa: F811
    result = review(keyed(make, triage=CAUTIOUS)).json
    assert result["effort"] == "FULL" and result["concern"]["code"] == "NONE"
    assert graph.keep_highest("FULL", "RULES") == "FULL"


def test_plan_is_saved_and_must_match_its_effort(make):  # noqa: F811
    client = keyed(make)
    plan = trace(client, review(client).json)["run"]["plan"]
    assert [item["block"] for item in plan["blocks"]][-1] == "person" and plan["effort"] == "TRIAGE"
    with pytest.raises(ContractError):
        checked(CasePlan, {**plan, "effort": "FULL"})
    with pytest.raises(ContractError):
        checked(CasePlan, {**plan, "blocks": plan["blocks"][:-1]})


def test_token_cap_skips_the_second_check_and_holds_the_case(flow):
    result = flow(provider(triage=CAUTIOUS), token_cap=100).start("INTAKE-01", graph.RunContext("local", KEY))
    assert result["concern"]["code"] == "NOT_CHECKED" and "token limit" in result["concern"]["text"] and result["hold"]


def scripted(*triage, seen=None):
    """A provider whose triage agent gives these answers in order."""
    answers = list(triage)

    def handle(request):
        if request.url.path.endswith("/key"):
            return httpx.Response(200, json={"data": {}})
        body = json.loads(request.content)
        if "concern" in body["response_format"]["json_schema"]["schema"]["properties"]:
            answer = {"concern": "NONE", "cited_fact_ids": ["C1"]}
        else:
            seen.append(body) if seen is not None else None
            answer = answers.pop(0)
        return httpx.Response(200, json={"model": "test-model", "usage": {"total_tokens": 10, "cost": 0.0}, "choices": [
            {"finish_reason": "stop", "message": {"content": json.dumps(answer)}}]})
    return httpx.MockTransport(handle)


def route(flow, transport, case):
    result = flow(transport).start(case, graph.RunContext("local", KEY))
    run = json.loads([row for row in open_rows(flow) if row.item_key == result["review_id"]][0].body)
    return result, [step["block"] for step in run["steps"]]


def open_rows(flow):
    return flow().store.rows("run")


REFER = {"action": "REFER_WATER_QUALITY", "cited_fact_ids": ["R1"], "question_scope": "NO_QUESTION"}


def test_two_cases_take_different_paths(flow):
    _, simple = route(flow, scripted(REFER), "INTAKE-01")
    _, held = route(flow, scripted({**HELD, "next": "SEARCH_SCENARIOS", "search_text": "stale sensor policy"}, HELD), "INTAKE-02")
    assert [name for name in simple if name not in ("evidence", "vision")] == ["plan", "brief", "triage", "citations", "review"]
    assert [name for name in held if name not in ("evidence", "vision", "scenarios")] == [
        "plan", "brief", "triage", "lookup", "triage", "challenger", "citations", "review"]


def test_triage_may_ask_for_evidence_once_and_for_a_second_check(flow):
    seen = []
    ask = {**REFER, "next": "SEARCH_SCENARIOS", "search_text": "turbidity policy limit"}
    result, path = route(flow, scripted(ask, {**REFER, "next": "SECOND_CHECK"}, seen=seen), "INTAKE-01")
    assert path.count("lookup") == 1 and "challenger" in path and result["effort"] == "FULL"
    offered = [body["response_format"]["json_schema"]["schema"]["properties"]["next"]["enum"] for body in seen]
    assert "SEARCH_SCENARIOS" in offered[0] and offered[1] == ["FINISH", "SECOND_CHECK"]
    assert "K1" in json.loads(seen[1]["messages"][1]["content"])["scenarios"]
    result, path = route(flow, scripted(ask, {**ask, "search_text": "again"}), "INTAKE-01")
    assert path.count("lookup") == 1 and result["mode"] == "RULES_FALLBACK"


def test_the_ai_cannot_skip_a_second_check_the_rules_require(flow):
    result, path = route(flow, scripted({**HELD, "next": "FINISH"}), "INTAKE-02")
    assert "challenger" in path and result["hold"]


# ---- handoffs and holds -------------------------------------------------------------------------------------------

def test_each_step_receives_only_its_own_fields(make):  # noqa: F811
    client = keyed(make, triage=HELD)
    steps = {step["block"]: step for step in trace(client, review(client, "INTAKE-02").json)["run"]["steps"]}
    assert steps["evidence"]["received"] == ["case_id"]
    assert set(steps["challenger"]["received"]) == {"trace_id", "packet", "choice", "usage"}
    assert "scope" not in {name for step in steps.values() for name in step["received"]}
    assert steps["plan"]["hands_to"] == ["evidence", "vision", "scenarios"]


def test_no_step_can_clear_a_hold(flow, monkeypatch):
    assert graph.keep_hold(True, False) is True
    assert "held" not in graph.WRITES["person"] | graph.WRITES["triage"] | graph.WRITES["review"] | graph.WRITES["citations"]
    assert "held" not in HumanChoice.model_fields and "hold" not in HumanChoice.model_fields
    # A challenger that tries to write `held: False` on a held case changes nothing.
    monkeypatch.setattr(graph.Flow, "_challenger", lambda self, state, context: (
        {"concern": {"code": "NONE", "text": "ok", "cited": []}, "held": False}, ["citations"]))
    assert flow(provider(triage=HELD)).start("INTAKE-02", graph.RunContext("local", KEY))["hold"] is True


@pytest.mark.parametrize("field", ["held", "receipt", "scope"])
def test_a_step_cannot_write_outside_its_fields(flow, monkeypatch, field):
    monkeypatch.setattr(graph.Flow, "_citations", lambda self, state, context: ({field: None}, ["review"]))
    with pytest.raises(PermissionError):
        flow().start("INTAKE-01", graph.RunContext("local", KEY))


def test_only_a_person_ends_a_run_and_only_once(flow):
    runs = flow()
    result = runs.start("INTAKE-02", graph.RunContext("local"))
    saved = runs._saved(result["review_id"], "local")
    assert saved.next == ("person",) and saved.values["receipt"] is None
    choice = {"decision": "APPROVE", "reviewer": "T", "at": AT, "role": "supervisor"}
    assert runs.decide(result["review_id"], choice, "local")["hold"] is True
    with pytest.raises(graph.AlreadyDecided):
        runs.decide(result["review_id"], {**choice, "decision": "REJECT"}, "local")
    with pytest.raises(ContractError):
        checked(HumanChoice, {**choice, "hold": False})


# ---- resume -------------------------------------------------------------------------------------------------------

def test_a_stopped_run_continues_from_the_last_finished_step(flow, monkeypatch):
    runs, reads = flow(), []
    real_camera, real_evidence = Crew.vision_agent, Crew.evidence_agent
    monkeypatch.setattr(Crew, "evidence_agent", lambda self, case: (_ for _ in ()).throw(graph.StepTimeout()) if reads else real_evidence(self, case))
    monkeypatch.setattr(Crew, "vision_agent", lambda self: reads.append("camera") or real_camera(self))
    monkeypatch.setattr(graph.Flow, "_effort", lambda self, case, key: ("RULES", "Test."))
    reads.append("started")
    with pytest.raises(graph.RunStopped) as stopped:
        runs.start("INTAKE-02", graph.RunContext("local"))
    monkeypatch.setattr(Crew, "evidence_agent", real_evidence)
    later = flow()  # A new process with the same database.
    with pytest.raises(graph.RunNotFound):
        later.resume(stopped.value.trace_id, graph.RunContext("someone-else"))
    result = later.resume(stopped.value.trace_id, graph.RunContext("local"))
    assert result["review_id"] == stopped.value.trace_id and result["hold"]
    assert reads.count("camera") == 1  # The finished camera step did not run again.


def test_a_waiting_run_survives_a_restart(make, tmp_path):  # noqa: F811
    trace_id = review(make(), "INTAKE-02").json["review_id"]
    later = acting(create_app(transport=provider(), state_dir=tmp_path).test_client(), "supervisor")
    body = {"review_id": trace_id, "decision": "APPROVE", "reviewer": "T"}
    assert later.post("/api/decision", json=body).status_code == 404
    assert later.post(f"/api/runs/{trace_id}/resume", json={}).json["hold"] is True
    assert later.post("/api/decision", json=body).json["hold"] is True


def test_checkpoints_and_traces_hold_no_key_or_question(make, tmp_path):  # noqa: F811
    client = keyed(make, triage={**HELD, "question_scope": "NOT_IN_EVIDENCE"})
    result = review(client, "INTAKE-02", "Does the zebra valve matter?").json
    everything = json.dumps(trace(client, result))
    with sqlite3.connect(tmp_path / "agents.sqlite3") as db:
        for table in ("agent_records", "agent_checkpoints", "agent_checkpoint_writes"):
            for row in db.execute(f"SELECT * FROM {table}"):
                everything += " ".join(map(str, row))
                for cell in row:
                    if isinstance(cell, str) and cell.startswith('["msgpack"'):
                        import base64
                        everything += base64.b64decode(json.loads(cell)[1]).decode("latin-1")
    assert "INTAKE-02" in everything and KEY not in everything and "zebra" not in everything


# ---- citations ----------------------------------------------------------------------------------------------------

FACTS = {"R1": "Scheduled turbidity at 09:00 UTC was 34 NTU (READ-0900).", "C1": "The intake rule is met."}
PASSAGES = {"K1": {"source": "docs/SCENARIOS.md", "heading": "Sensor policy", "text": "An older reading makes the sensor stale."}}


@pytest.mark.parametrize(("claim", "cites", "kept"), [
    ("Turbidity was 34 NTU at 09:00 UTC.", ["R1"], True),
    ("An older reading makes the sensor stale.", ["K1"], True),
    ("Turbidity was 44 NTU at 09:00 UTC.", ["R1"], False),
    ("Turbidity was 34 NTU at 09:00 UTC.", ["C1"], False),
    ("Turbidity was 34 NTU at 09:00 UTC.", ["R9"], False),
    ("The turbidity of 34 NTU is safe.", ["R1"], False),
    ("The intake rule is met, so release the hold.", ["C1"], False),
    ("Turbidity at 09:00 UTC was 34 NTU, which is double.", ["R1"], False),
    ("Average turbidity was 34 NTU.", ["R1"], False),
    ("The reservoir pipeline failed yesterday.", ["R1"], False)])
def test_unsupported_claims_are_dropped(claim, cites, kept):
    found, dropped = check([{"claim": claim, "cites": cites}], FACTS, PASSAGES)
    assert (len(found), dropped) == ((1, 0) if kept else (0, 1))


def test_claims_reach_the_result_only_when_supported(make):  # noqa: F811
    reasons = [{"claim": "The scheduled 10:05 UTC turbidity reading is missing.", "cites": ["R2"]},
               {"claim": "The pump failed at 11:59.", "cites": ["R2"]}]
    client = keyed(make, triage={**HELD, "reasons": reasons})
    result = review(client, "INTAKE-02").json
    assert result["reasons"] == reasons[:1] and result["claims_dropped"] == 1
    run = trace(client, result)["run"]
    assert (run["claims_kept"], run["claims_dropped"]) == (1, 1) and {"id", "kind", "source"} == run["sources"][0].keys()


# ---- memory -------------------------------------------------------------------------------------------------------

def test_memory_has_budgets_and_no_way_to_write_a_hold(tmp_path):
    store = open_store(tmp_path)
    memory = CaseMemory(store, Knowledge(), "local")
    for number in range(6):
        memory.note({"agent": "challenger", "case_id": "INTAKE-01", "trace_id": f"{number:032x}", "text": "x" * 200})
    lines, use = memory.recall({"case_id": "INTAKE-01", "limit": 5})
    assert use["chars"] <= BUDGETS["recall"] and use["left_out"] > 0 and len(lines) == use["items"]
    assert memory.recall({"case_id": "INTAKE-02"})[0] == []
    assert memory.core("INTAKE-01", {"C1": "x" * 7000}, {"effort": "FULL"}, True) is None
    passages, archival = memory.archive({"text": "Why is INTAKE-02 on hold?"})
    assert list(passages)[0] == "K1" and archival["chars"] <= BUDGETS["archival"]
    assert {name for name in dir(CaseMemory) if not name.startswith("_")} == {"core", "recall", "archive", "note"}
    assert not {"hold", "action", "decision"} & set(AgentNote.model_fields)
    for bad in ({"case_id": "INTAKE-01", "limit": 50}, {"case_id": "INTAKE-01", "hold": False}):
        with pytest.raises(ContractError):
            memory.recall(bad)


def test_earlier_decisions_reach_the_ai_without_names(make):  # noqa: F811
    seen = []
    client = make(provider(triage=HELD, seen=seen))
    first = review(client, "INTAKE-02").json
    client.post("/api/decision", json={"review_id": first["review_id"], "decision": "REJECT", "reviewer": "Zoltan"})
    client.post("/api/key", json={"key": KEY})
    result = review(client, "INTAKE-02").json
    packet = json.loads(json.loads(seen[1].content)["messages"][1]["content"])
    assert packet["memory"]["on_hold"] is True and "chose REJECT" in packet["memory"]["earlier"][0]
    assert "Zoltan" not in json.dumps(packet)
    assert {tier["tier"] for tier in trace(client, result)["run"]["memory"]} == {"core", "recall", "archival"}


# ---- traces and labels --------------------------------------------------------------------------------------------

def test_labels_are_grouped_by_reason_and_the_latest_counts(make):  # noqa: F811
    client = make()
    first, second = (review(client, case).json["review_id"] for case in ("INTAKE-01", "INTAKE-02"))
    mark = lambda trace_id, **body: client.post(f"/api/runs/{trace_id}/label", json=body)  # noqa: E731
    assert mark(first, label="BAD").status_code == 400
    assert mark(first, label="GOOD", reason="UNCLEAR").status_code == 400
    assert mark("f" * 32, label="GOOD").status_code == 404
    mark(first, label="GOOD")
    assert mark(first, label="BAD", reason="WRONG_STEP", note="No").json["label"]["reason"] == "WRONG_STEP"
    mark(second, label="BAD", reason="WRONG_STEP")
    feed = client.get("/api/runs").json
    assert feed["labelled"] == 2 and feed["failures"] == [{"reason": "WRONG_STEP", "runs": 2, "cases": ["INTAKE-01", "INTAKE-02"]}]
    assert feed["runs"][0]["trace_id"] == second and client.get("/api/exports/verify").json["status"] == "INTACT"
    assert "hold" not in LabelRequest.model_fields


def test_tracing_to_langsmith_stays_off(flow, monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    from langsmith.utils import tracing_is_enabled
    states = []
    monkeypatch.setattr(graph.Flow, "_evidence", (lambda real: lambda self, state, context: states.append(tracing_is_enabled()) or real(self, state, context))(graph.Flow._evidence))
    flow().start("INTAKE-01", graph.RunContext("local"))
    assert states == [False]


def test_old_checkpoints_are_removed_but_records_stay(flow, monkeypatch):
    runs = flow()
    trace_id = runs.start("INTAKE-01", graph.RunContext("local"))["review_id"]
    monkeypatch.setattr("backend.agents.checkpoints.KEEP_DAYS", -1)
    runs._saver.prune()
    with pytest.raises(graph.RunNotFound):
        runs.resume(trace_id, graph.RunContext("local"))
    assert len(runs.store.rows("run")) == 1


def test_store_refuses_an_unknown_kind_of_message(tmp_path):
    with pytest.raises(ContractError):
        open_store(tmp_path).append("local", Item("note", "1", {"agent": "triage", "hold": False}))


@pytest.mark.parametrize("status,category", [(402, "QUOTA"), (429, "RATE_LIMIT"), (503, "OVERLOADED"), (401, "INVALID_KEY"), (500, "OTHER")])
def test_a_failed_second_check_leaves_its_reason_and_the_hold(make, status, category):  # noqa: F811
    """The run record says why. It keeps no key, no prompt and none of the provider's words."""
    good, asked = provider(triage=HELD), []

    def answer(request):
        asked.append(request)
        if b"challenger" in request.content.lower() or len(asked) > 2:
            return httpx.Response(status, json={"error": {"message": "secret words from the provider"}})
        return good.handler(request)
    client = make(httpx.MockTransport(answer))
    client.post("/api/key", json={"key": KEY})
    result = review(client, "INTAKE-02").json
    body = trace(client, result)
    failed = [step for step in body["run"]["steps"] if step["outcome"] == "FAILED"]
    assert result["hold"] and [step["failure"] for step in failed] == [{"category": category, "provider_status": status}]
    assert "secret words" not in json.dumps(body) and KEY not in json.dumps(body)


def test_a_timeout_is_recorded_without_a_status(make):  # noqa: F811
    def slow(request):
        if request.url.path.endswith("/key"):
            return httpx.Response(200, json={"data": {}})
        raise httpx.ReadTimeout("slow")
    client = make(httpx.MockTransport(slow))
    client.post("/api/key", json={"key": KEY})
    steps = trace(client, review(client, "INTAKE-02").json)["run"]["steps"]
    assert [step["failure"] for step in steps if step.get("failure")] == [{"category": "TIMEOUT", "provider_status": None}]
