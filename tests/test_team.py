"""The agents' conversation: the same messages from both engines, valid senders, one pop-up, recorded refusals and no way to clear a hold."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("flask")
from backend.agents import team, tool_agents  # noqa: E402
from backend.agents.contracts import ContractError, checked  # noqa: E402
from backend.agents.team_contracts import ASKS, EDGES, GROUPS, TITLES, CaseEvent, TeamMessage  # noqa: E402
from hydroshield.roles import ROLES  # noqa: E402
from tests.test_agent_flow import HELD, keyed  # noqa: E402
from tests.test_agents import KEY, acting, make, provider, review  # noqa: E402, F401

ROOT = Path(__file__).parents[1]
CASES = ["INTAKE-01", "INTAKE-02", "FLOOD-01", "WATER-01", "SAT-01", "SAT-02"]
ENGINES = ["langgraph", pytest.param("adk", marks=pytest.mark.filterwarnings("ignore"))]


def run(client, case="FLOOD-01", engine="langgraph"):
    if engine == "adk":
        pytest.importorskip("google.adk")
    reply = client.post("/api/review", json={"case_id": case, "question": "", "engine": engine})
    if reply.status_code == 400 and case.startswith("SAT-"):
        pytest.skip("The satellite model files are not on this computer.")
    assert reply.status_code == 200, reply.json
    return reply.json


def talk(client, result):
    return client.get(f"/api/runs/{result['review_id']}/conversation").json


def events(client, case="FLOOD-01", since=0):
    return client.get(f"/api/case-events?case_id={case}&since={since}").json


def kinds(client, case="FLOOD-01"):
    return [event["kind"] for event in events(client, case)["events"]]


def cards(client, case="FLOOD-01"):
    return [card for card in client.get("/api/cards").json["cards"] if card["case_id"] == case]


def decide(client, result, role="supervisor", decision="APPROVE", **more):
    return acting(client, role).post("/api/decision", json={"review_id": result["review_id"], "decision": decision, "reviewer": "T", **more})


def plain(found):
    """The conversation without its run number, times and everything that follows from them."""
    ids = {message["id"]: number for number, message in enumerate(found["messages"])}
    messages = []
    for message in found["messages"]:
        payload = {name: value for name, value in message["payload"].items() if name not in ("trace_id", "review_id")}
        messages.append([message["from_agent"], message["to_agents"], message["kind"], message["summary"], message["steps"], message["hold"],
                         message["asks"], [ids[name] for name in message["in_reply_to"]], payload])
    return found["chips"], messages


# ---- two engines, one conversation ----------------------------------------------------------------------------------

@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("case", CASES)
def test_both_engines_give_the_same_events_messages_and_holds(make, tmp_path, case):  # noqa: F811
    client, seen = make(), []
    for engine in ("langgraph", "adk"):
        since = events(client, case)["cursor"]
        result = run(client, case, engine)
        assert talk(client, result)["engine"] == engine
        found = [(event["kind"], event["from_step"], event["to_role"], event["hold"], event["group"])
                 for event in events(client, case, since)["events"] if event["kind"] != "monitor_note"]
        seen.append((found, plain(talk(client, result)), result["hold"], result["action"]))
    assert seen[0] == seen[1]


@pytest.mark.parametrize("engine", ENGINES)
def test_an_adk_run_waits_like_any_other_and_keeps_its_hold(make, engine):  # noqa: F811
    client = make()
    result = run(client, engine=engine)
    assert result["hold"] and decide(client, result).json["hold"] is True
    assert talk(client, result)["chips"][0] == "HOLD" and decide(client, result).status_code == 409


def test_langgraph_never_loads_the_second_engine():
    code = ("import sys, tempfile, pathlib\nfrom backend.agents.app import create_app\n"
            "client = create_app(state_dir=pathlib.Path(tempfile.mkdtemp())).test_client()\n"
            "assert client.post('/api/review', json={'case_id': 'FLOOD-01'}, headers={'Origin': 'http://localhost'}).status_code == 200\n"
            "assert client.get('/api/state').status_code == 200\nassert 'google.adk' not in sys.modules and 'google.genai' not in sys.modules\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, env={"PYTHONPATH": "src:.", "PATH": "/usr/bin:/bin"})  # noqa: S603
    assert done.returncode == 0, done.stderr[-600:]


def test_a_missing_second_engine_says_so(make, monkeypatch):  # noqa: F811
    monkeypatch.setattr("backend.agents.app.adk_ready", lambda: False)
    client = make()
    reply = client.post("/api/review", json={"case_id": "FLOOD-01", "engine": "adk"})
    assert reply.status_code == 503 and "not installed" in reply.json["error"]
    assert client.get("/api/state").json["engines"] == {"langgraph": True, "adk": False}
    assert client.post("/api/review", json={"case_id": "FLOOD-01", "engine": "other"}).status_code == 400


# ---- who speaks to whom ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("case", ["INTAKE-01", "INTAKE-02", "FLOOD-01"])
@pytest.mark.parametrize("ai", [False, True])
def test_every_message_follows_the_graph_and_answers_its_request(make, case, ai):  # noqa: F811
    triage = {"INTAKE-02": HELD, "FLOOD-01": {"action": "REQUEST_FIELD_CHECK", "cited_fact_ids": ["R2"], "question_scope": "NO_QUESTION"}}.get(case)
    client = keyed(make, triage=triage) if ai else make()
    result = run(client, case)
    messages = talk(client, result)["messages"]
    steps = client.get(f"/api/runs/{result['review_id']}").json["run"]["steps"]
    sent = {message["from_agent"]: message["to_agents"] for message in messages if message["from_agent"] != "monitor"}
    assert sent == {step["block"]: step["hands_to"] for step in steps}  # What the engine really did.
    known = {}
    for message in messages:
        assert set(message["to_agents"]) <= set(EDGES[message["from_agent"]]) and message["summary"]
        assert [ask["to_agent"] for ask in message["asks"]] == message["to_agents"] and all(ask["intent"] for ask in message["asks"])
        if message["from_agent"] == "plan":
            assert message["in_reply_to"] == []
        else:
            assert message["in_reply_to"] and all(message["from_agent"] in known[name]["to_agents"] or message["from_agent"] == "monitor"
                                                  for name in message["in_reply_to"])
        known[message["id"]] = message
    assert [message["from_agent"] for message in messages if message["ai"]] == ([] if not ai else [name for name in ("research", "triage", "challenger") if name in sent])


def test_a_message_outside_the_graph_or_with_a_changed_payload_is_refused(make):  # noqa: F811
    client = make()
    message = talk(client, run(client))["messages"][1]
    checked(TeamMessage, message)
    for change in ({"to_agents": ["person"]}, {"payload": {**message["payload"], "state": "QUALIFIED"}}, {"extra": 1}, {"kind": "ReviewResult"}):
        with pytest.raises(ContractError):
            checked(TeamMessage, {**message, **change})


def test_names_groups_and_requests_cover_every_member():
    script = (ROOT / "frontend/demo/team-view.js").read_text(encoding="utf-8")
    shown = dict(re.findall(r"(\w+): '([^']+)'", script[script.index("const NAMES"):script.index("const PEOPLE")]))
    assert shown == TITLES and EDGES.keys() == TITLES.keys() and ASKS.keys() == TITLES.keys() - {"plan"}
    marks = script[script.index("const MARKS"):script.index("const CHIPS")]
    drawn = dict(re.findall(r"(\w+): '(M[^']+)'", marks))
    assert drawn.keys() == TITLES.keys() - {"person", "receiver"} and len(set(drawn.values())) == len(drawn)  # One mark each.
    assert GROUPS.keys() == set(CaseEvent.model_fields["kind"].annotation.__args__)
    assert set(team.RECEIVERS.values()) <= ROLES.keys()


# ---- what each agent did --------------------------------------------------------------------------------------------

def test_the_steps_show_real_numbers_tools_and_citations(make):  # noqa: F811
    client = make()
    steps = {message["from_agent"]: message["steps"] for message in talk(client, run(client))["messages"]}
    assert steps["evidence"][:3] == ["R1: 2.18 m is below the 2.40 m limit.", "R2: 2.45 m is above the 2.40 m limit.", "R3: 2.62 m is above the 2.40 m limit."]
    assert steps["evidence"][-1] == "Hold set."
    used = keyed(make, triage=HELD)
    messages = {message["from_agent"]: message for message in talk(used, run(used, "INTAKE-02"))["messages"]}
    assert any(line.startswith("get_case_facts: facts returned: ") for line in messages["triage"]["steps"])
    assert "Cites: R2" in messages["triage"]["steps"] and messages["triage"]["ai"]["provider"] == "OpenRouter" and messages["triage"]["ai"]["source"] == "AI"


def test_keys_questions_and_raw_model_text_stay_out(make):  # noqa: F811
    client = keyed(make, triage=HELD)
    result = client.post("/api/review", json={"case_id": "INTAKE-02", "question": "Is the private valve open?"}).json
    text = json.dumps([talk(client, result), events(client, "INTAKE-02")])
    assert KEY not in text and "private valve" not in text and "tool_calls" not in text


def test_a_failed_ai_is_shown_and_the_hold_stays(make):  # noqa: F811
    client = keyed(make, triage={**HELD, "action": "OPEN_VALVE"})
    result = run(client, "INTAKE-02")
    message = next(message for message in talk(client, result)["messages"] if message["from_agent"] == "triage")
    assert (message["kind"], message["ai"]["source"], result["hold"]) == ("StepFailure", "FAILED_AI", True)
    assert "NOT_CHECKED" in talk(client, result)["chips"] and "not_checked" in kinds(client, "INTAKE-02")


# ---- refusals, the bell and the pop-up ------------------------------------------------------------------------------

def test_refused_attempts_are_shown_and_change_nothing(make):  # noqa: F811
    client = make()
    result = run(client)
    assert decide(client, result, "analyst").status_code == 403
    assert decide(client, result, hold=False).status_code == 400
    assert kinds(client).count("refused") == 2 and "decided" not in kinds(client)
    assert decide(client, result).json["hold"] is True
    assert decide(client, result, decision="REJECT").status_code == 409
    found = talk(client, result)
    refusals = [message for message in found["messages"] if message["kind"] == "Refusal"]
    assert [item["payload"]["reason"] for item in refusals] == ["WRONG_ROLE", "HOLD_RELEASE", "ALREADY_DECIDED"]
    assert all(item["hold"] for item in refusals) and found["chips"][0] == "HOLD" and "APPROVED" in found["chips"]
    for _ in range(team.MAX_REFUSED + 3):
        decide(client, result)
    assert kinds(client).count("refused") == team.MAX_REFUSED


def test_one_popup_for_each_case_and_only_for_the_role_that_decides(make):  # noqa: F811
    client = make()
    run(client)
    for role in ROLES:
        popups = [card for card in cards(acting(client, role)) if card.get("popup")]
        assert len(popups) == (role == "supervisor"), role
    second = run(client)
    assert not [card for card in cards(acting(client, "supervisor")) if card.get("popup")]  # The case already had its one pop-up.
    waiting = [card for card in cards(client) if card["group"] == "DECIDE"]
    assert len(waiting) == 1 and waiting[0]["hold"]
    decide(client, second)
    assert not [card for card in cards(client) if card["kind"] == "DECISION_WAITING"]


def test_the_receiving_role_marks_the_handoff_as_received(make):  # noqa: F811
    client = make()
    result = run(client)
    decide(client, result)
    assert talk(client, result)["chips"][-1] == "HANDED_OFF" and not [card for card in cards(client) if card["kind"] == "HANDED_OFF"]
    card = next(card for card in cards(acting(client, "analyst")) if card["kind"] == "HANDED_OFF")
    assert client.post("/api/cards/ack", json={"card_id": card["id"]}).status_code == 200
    found = talk(client, result)
    assert found["chips"][-1] == "ACKNOWLEDGED" and found["chips"][0] == "HOLD" and found["messages"][-1]["from_agent"] == "receiver"


def test_an_event_has_no_field_that_decides_or_releases(make):  # noqa: F811
    client = make()
    run(client)
    event = events(client)["events"][-1]
    assert not {"decision", "release", "action"} & CaseEvent.model_fields.keys()
    for change in ({"release": True}, {"kind": "released"}, {"group": "DECIDE"}, {"to_role": "analyst", "kind": "waiting_for_decision", "group": "DECIDE"}):
        with pytest.raises(ContractError):
            checked(CaseEvent, {**event, "kind": "started", "group": None, "to_role": None, **change})


def test_only_new_events_are_sent_and_bad_queries_are_refused(make):  # noqa: F811
    client = make()
    run(client)
    cursor = events(client)["cursor"]
    assert cursor and events(client, since=cursor)["events"] == [] and events(client, since=cursor)["cursor"] == cursor
    for query in ("since=-1", "since=x", "case_id=drop table", "other=1"):
        assert client.get(f"/api/case-events?{query}").status_code == 400
    assert client.get(f"/api/runs/{'a' * 32}/conversation").status_code == 404


def test_another_visitor_sees_nothing(make, monkeypatch):  # noqa: F811
    monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", "header")
    first, second = make(), make()
    result = run(first)
    assert kinds(first) and kinds(second) == []
    assert second.get(f"/api/runs/{result['review_id']}/conversation").status_code == 404
    decide(second, result)
    assert "refused" not in kinds(first)


# ---- one view for the person on duty --------------------------------------------------------------------------------

def duty(client, result, role, action, gap=None):
    return acting(client, role).post("/api/duty", json={"review_id": result["review_id"], "action": action, "reviewer": "T", **({"gap": gap} if gap else {})})


def opened(client, result):
    return {item["action"]: item["open"] for item in talk(client, result)["view"]["choices"]}


@pytest.mark.parametrize("case, rule, qualities", [
    ("FLOOD-01", "Hold set: R2, R3 above the 2.40 m limit.", ["VALID"] * 3), ("WATER-01", "Hold set: R2, R3 below the 0.40 mg/L limit.", ["VALID"] * 3),
    ("INTAKE-01", "Rule met, no hold: R1, R2 above the 30 NTU limit.", ["VALID"] * 2), ("INTAKE-02", "Hold set: no usable reading for R2.", ["VALID", "MISSING"])])
def test_each_case_shows_its_readings_its_rule_and_a_procedure(make, case, rule, qualities):  # noqa: F811
    client = make()
    view = talk(client, run(client, case))["view"]
    assert view["rule"] == rule and [row["quality"] for row in view["readings"]] == qualities and view["person"] == "Waiting for a person."
    assert all(row["place"] and row["at"] and row["unit"] for row in view["readings"])
    assert view["passages"][0]["cited_by"] == "RULE" and view["passages"][0]["text"]


def test_a_case_page_reads_the_case_without_starting_a_review(make):  # noqa: F811
    client = make()
    now = client.get("/api/duty/FLOOD-01").json
    assert now["run_id"] is None and now["view"]["person"] == "No review yet." and now["view"]["rule"] == "Hold set: R2, R3 above the 2.40 m limit."
    assert not any(item["open"] for item in now["view"]["choices"]) and client.get("/api/runs").json["runs"] == []
    result = run(client)
    after = client.get("/api/duty/FLOOD-01").json
    assert after["run_id"] == result["review_id"] and after["view"] == talk(client, result)["view"]
    assert duty(client, result, "operator", "ACKNOWLEDGE").status_code == 200
    assert client.get("/api/duty/FLOOD-01").json["view"]["person"].startswith("Acknowledged at ")
    assert client.get("/api/duty/NONE-01").status_code == 404 and make().get("/api/duty/WATER-01").json["run_id"] is None


def test_the_operator_acknowledges_and_only_the_supervisor_forwards(make):  # noqa: F811
    client = make()
    result = run(client)
    assert opened(client, result) == {"ACKNOWLEDGE": True, "FORWARD": True, "FLAG_GAP": True}
    for role in ("everyone", "energy", "analyst", "supervisor"):
        assert duty(client, result, role, "ACKNOWLEDGE").status_code in (401, 403)
    reply = duty(client, result, "operator", "ACKNOWLEDGE")
    assert reply.status_code == 200 and reply.json["receipt"] is None and reply.json["note"]["at"]
    assert duty(client, result, "operator", "ACKNOWLEDGE").status_code == 409 and decide(client, result, "operator").status_code == 403
    found = talk(client, result)
    assert {"HOLD", "SEEN", "WAITING"} <= set(found["chips"]) and found["view"]["person"].startswith("Acknowledged at ")
    assert decide(client, result).json["hold"] is True
    view = talk(client, result)["view"]
    assert view["person"].startswith("Forwarded to Field verification lead at ") and not any(item["open"] for item in view["choices"])


def test_a_case_that_does_not_meet_its_rule_cannot_be_acknowledged(make):  # noqa: F811
    client = make()
    result = run(client, "INTAKE-02")
    assert duty(client, result, "operator", "ACKNOWLEDGE").status_code == 409 and not opened(client, result)["ACKNOWLEDGE"]
    assert duty(client, result, "operator", "FLAG_GAP").status_code == 400 and duty(client, result, "operator", "ACKNOWLEDGE", "RULE").status_code == 400
    assert duty(client, result, "operator", "FLAG_GAP", "READING").status_code == 200
    found = talk(client, result)
    assert found["waiting"] and "GAP" in found["chips"] and found["chips"][0] == "HOLD"
    card = next(card for card in cards(acting(client, "supervisor"), "INTAKE-02") if card["group"] == "DECIDE")
    assert card["hold"] and [message["kind"] for message in found["messages"]].count("DutyNote") == 1


def test_a_gap_from_the_supervisor_rejects_the_step_and_keeps_the_hold(make):  # noqa: F811
    client = make()
    result = run(client)
    receipt = duty(client, result, "supervisor", "FLAG_GAP", "PROCEDURE").json["receipt"]
    assert (receipt["decision"], receipt["hold"], receipt["handoff_to"]) == ("REJECT", True, None)
    found = talk(client, result)
    assert found["view"]["person"].endswith("Not forwarded.") and {"HOLD", "GAP", "REJECTED"} <= set(found["chips"])
    assert decide(client, result).status_code == 409 and duty(client, result, "operator", "ACKNOWLEDGE").status_code == 409


def test_another_visitor_cannot_act_on_a_run(make, monkeypatch):  # noqa: F811
    monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", "header")
    first, second = make(), make()
    result = run(first)
    assert duty(second, result, "operator", "ACKNOWLEDGE").status_code == 404 and "SEEN" not in talk(first, result)["chips"]


# ---- instructions ---------------------------------------------------------------------------------------------------

def test_instructions_show_the_prompt_that_the_model_really_gets(make):  # noqa: F811
    seen = []
    client = make(provider(triage=HELD, seen=seen))
    client.post("/api/key", json={"key": KEY})
    run(client, "INTAKE-02")
    sent = " ".join(json.dumps(json.loads(request.content), ensure_ascii=False) for request in seen if request.method == "POST")
    for name in TITLES.keys() - {"person", "receiver"}:
        found = client.get(f"/agents/{name}/instructions").json
        assert found["title"] == TITLES[name] and {"Decide for a person", "Clear a hold"} <= set(found["never"])
        assert bool(found["prompt"]) == found["uses_ai"] == (name in ("research", "triage", "challenger"))
        if name == "research":  # The prompts of the planner and of each specialist, one after the other.
            assert not found["tools"] and json.dumps(found["prompt"].split("\n\n")[0], ensure_ascii=False)[1:-1] in sent
        elif found["prompt"]:
            assert json.dumps(found["prompt"], ensure_ascii=False)[1:-1] in sent
            offered = {work.__name__ for group in tool_agents.READS.values() for work in group
                       if name != "triage" or not work.__name__.startswith("search_")}
            assert offered < {tool["name"] for tool in found["tools"]} and found["must_cite"]
        else:
            assert not found["tools"]
        if found["agent_card"]:
            assert client.get(found["agent_card"]).status_code == 200
    assert client.get("/agents/person/instructions").status_code == 404


def test_the_endpoint_examples_are_the_real_answers():
    done = subprocess.run([sys.executable, "scripts/endpoint_examples.py", "--check"], cwd=ROOT, capture_output=True, text=True,  # noqa: S603
                          env={"PYTHONPATH": "src:.", "PATH": "/usr/bin:/bin"})
    assert done.returncode == 0, done.stdout[-400:] + done.stderr[-400:]
