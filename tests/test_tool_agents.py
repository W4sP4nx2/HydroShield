"""Triage and challenger call typed tools. No tool can release a hold, approve or reject."""

import json

import httpx
import pytest
from pydantic import SecretStr

pytest.importorskip("flask")
pytest.importorskip("langchain")
from pydantic import ValidationError  # noqa: E402

from backend.agents import flow as graph  # noqa: E402
from backend.agents import citations, tool_agents  # noqa: E402
from backend.agents.cache import ToolCache  # noqa: E402
from backend.agents.crew import Crew, evidence_agent  # noqa: E402
from backend.agents.knowledge import Knowledge  # noqa: E402
from backend.agents.memory import CaseMemory  # noqa: E402
from backend.agents.openrouter import ProviderError  # noqa: E402
from backend.agents.providers import Providers  # noqa: E402
from backend.agents.run_contracts import ConcernArgs, NoArgs, ProposeArgs, SearchArgs  # noqa: E402
from backend.agents.store import open_store  # noqa: E402
from backend.agents.tool_agents import Budget, Desk, ToolAgents, final_tool, read_tools  # noqa: E402
from hydroshield.roles import RoleId  # noqa: E402
from tests.agent_mocks import openrouter_tools, tool_results  # noqa: E402
from tests.test_agents import CAUTIOUS, KEY, provider  # noqa: E402

GOOD = {"action": "CHECK_SENSOR_FEED", "cited_fact_ids": ["R2"], "question_scope": "NO_QUESTION"}
SCENE = {"case_id": "SAT-01", "state": "HELD", "facts": {"M1": "m", "S1": "s", "C1": "c", "V1": "v"},
         "default_action": "SEND_TO_SATELLITE_ANALYST", "allowed_actions": ["SEND_TO_SATELLITE_ANALYST"],
         "evidence_sha256": "a" * 64, "data_class": "PUBLIC_RESEARCH"}


def desk(tmp_path, role="operator", packet=None, **options):
    packet = packet or evidence_agent("INTAKE-02")
    packet["facts"]["V1"] = "The camera model reports UNREACHABLE."
    return Desk(packet, role=RoleId(role), memory=CaseMemory(open_store(tmp_path), Knowledge(), "local"), **options)


def calls(*turns):
    """A model that makes exactly these tool calls, turn by turn. Returns the agents and what the model was sent."""
    turns, seen = list(turns), []

    def handle(request):
        seen.append(json.loads(request.content))
        asked = [{"id": f"c{len(seen)}{number}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
                 for number, (name, args) in enumerate(turns.pop(0))]
        return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": asked}}]})
    return ToolAgents(Providers(httpx.MockTransport(handle)), lambda event: None), seen


def names(tools):
    return [tool.name for tool in tools]


def test_the_case_and_the_role_set_the_tools(tmp_path):
    reads = ["get_case_facts", "get_camera_status", "search_scenarios", "search_background", "get_recall_memory"]
    assert names(read_tools(desk(tmp_path))) == reads
    assert names(read_tools(desk(tmp_path), "triage")) == [name for name in reads if not name.startswith("search_")]  # The research team searches for it.
    assert names(read_tools(desk(tmp_path, "everyone"))) == reads[:4]  # Looking around does not open the case history.
    assert names(read_tools(desk(tmp_path, packet=dict(SCENE)))) == ["get_case_facts", "get_satellite_result", "get_recall_memory"]
    assert names(read_tools(Desk(evidence_agent("INTAKE-02")))) == reads[:2]


def test_no_tool_can_release_approve_or_reject(tmp_path):
    for packet in (None, dict(SCENE)):
        for agent in ("triage", "challenger"):
            table = desk(tmp_path, "supervisor", packet)
            tools = [*read_tools(table), final_tool(table, agent, "")]
            assert not any(word in tool.name for tool in tools for word in ("release", "approve", "reject", "decide", "clear"))
            for tool in tools:
                assert tool.args_schema.model_config["extra"] == "forbid"
                assert not {"hold", "held", "decision", "case_id", "tenant", "role"} & set(tool.args_schema.model_fields)
    assert "raise_concern" not in names([final_tool(desk(tmp_path), "triage", "")])


@pytest.mark.parametrize("model, value", [
    (NoArgs, {"case_id": "INTAKE-01"}), (SearchArgs, {"query": "x", "tenant": "other"}), (SearchArgs, {"query": ""}),
    (ProposeArgs, {**GOOD, "hold": False}), (ProposeArgs, {**GOOD, "action": "RELEASE_HOLD"}),
    (ConcernArgs, {"concern": "NONE", "cited_fact_ids": ["C1"], "release": True})])
def test_tool_arguments_refuse_anything_extra(model, value):
    with pytest.raises(ValidationError):
        model.model_validate(value)


def test_triage_reads_then_proposes(tmp_path):
    agents, seen = calls([("get_case_facts", {}), ("get_recall_memory", {})],
                         [("propose_action", GOOD)])
    table = desk(tmp_path)
    table.passages = {"K1": {"source": "docs/SCENARIOS.md", "heading": "Sensor policy", "text": "At most two minutes."}}  # From the research team.
    assert agents.triage(SecretStr(KEY), table, "").action == "CHECK_SENSOR_FEED"
    offered = [{tool["function"]["name"] for tool in body["tools"]} for body in seen]
    assert "propose_action" not in offered[0] and "propose_action" in offered[1]  # Reading comes first.
    assert all(body["tool_choice"] == "required" for body in seen)
    assert sorted(table.called) == ["get_case_facts", "get_recall_memory", "propose_action"]
    assert json.loads(seen[0]["messages"][1]["content"])["research"]["sections"]["K1"]["heading"] == "Sensor policy"
    assert {item["tier"] for item in table.memory_use} == {"recall"}
    assert "V1" not in table.facts  # The camera tool was not called, so its fact cannot be cited.
    assert {"facts", "earlier"} == {name for result in tool_results(seen[1]) for name in result}


@pytest.mark.parametrize("answer", [
    {**GOOD, "cited_fact_ids": ["V1"]}, {**GOOD, "action": "REFER_WATER_QUALITY"}, {**GOOD, "action": "RELEASE_HOLD"},
    {**GOOD, "hold": False}, {**GOOD, "question_scope": "ANSWERED_BY_EVIDENCE"}, {}])
def test_a_bad_proposal_is_discarded(tmp_path, answer):
    agents, _ = calls([("get_case_facts", {})], [("propose_action", answer)])
    with pytest.raises(ProviderError, match="broke a rule"):
        agents.triage(SecretStr(KEY), desk(tmp_path), "")


@pytest.mark.parametrize("turns", [
    [[("propose_action", GOOD)]],  # Nothing was read, so nothing can be cited.
    [[("release_hold", {})]] * 5, [[("get_case_facts", {})]] * 5, [[("get_case_facts", {})] * 7], [[]]])
def test_an_agent_that_does_not_finish_is_stopped(tmp_path, turns):
    agents, seen = calls(*turns)
    with pytest.raises(ProviderError) as error:
        agents.triage(SecretStr(KEY), desk(tmp_path), "")
    assert error.value.code == "BAD_ANSWER" and len(seen) <= tool_agents.MODEL_CALLS["triage"]


def test_the_last_call_may_only_finish(tmp_path):
    agents, seen = calls(*[[("get_case_facts", {})]] * 2, [("propose_action", GOOD)])
    agents.triage(SecretStr(KEY), desk(tmp_path), "")
    assert [tool["function"]["name"] for tool in seen[2]["tools"]] == ["propose_action"]


def test_a_raised_concern_cannot_be_taken_back(tmp_path):
    raised = {"concern": "SOURCES_DISAGREE", "cited_fact_ids": ["C1"]}
    agents, _ = calls([("get_case_facts", {})], [("raise_concern", raised), ("get_camera_status", {})],
                      [("raise_concern", {**raised, "concern": "NONE"})])
    assert agents.challenge(SecretStr(KEY), desk(tmp_path), "CHECK_SENSOR_FEED").concern == "SOURCES_DISAGREE"


def test_limits_stop_before_the_next_call(tmp_path):
    for budget, code in ((Budget(used=11900), "TOKEN_LIMIT"), (Budget(deadline=0), "TIMEOUT")):
        agents, seen = calls([("get_case_facts", {})])
        with pytest.raises(ProviderError) as error:
            agents.challenge(SecretStr(KEY), desk(tmp_path, budget=budget), "CHECK_SENSOR_FEED")
        assert error.value.code == code and not seen


# ---- config, context, cache and tenants ----------------------------------------------------------------------------

def build(tmp_path, transport, **options):
    down = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    return graph.Flow(Crew(Providers(transport), vision=down), open_store(tmp_path), Knowledge(), **options)


def test_config_and_context_reach_the_tools_but_the_key_is_not_in_the_config(tmp_path, monkeypatch):
    found, real = [], tool_agents.get_case_facts
    from langgraph.config import get_config

    def spy():
        """Read the facts."""
        table = tool_agents.get_runtime(Desk).context
        found.append((table.tenant, str(table.role), dict(get_config()["configurable"])))
        return real()
    spy.__name__ = "get_case_facts"
    monkeypatch.setitem(tool_agents.READS, "INTAKE", (spy, tool_agents.get_camera_status))
    flow = build(tmp_path, provider(triage=GOOD))
    result = flow.start("INTAKE-02", graph.RunContext("alpha:local", SecretStr(KEY), role=RoleId.ANALYST))
    assert result["mode"] == "AI_ASSISTED" and len(found) == 2
    for tenant, role, config in found:
        assert (tenant, role, config["tenant"], config["role"], config["token_cap"]) == ("alpha", "analyst", "alpha", "analyst", 12000)
        assert (config["provider"], config["effort"], config["trace_id"]) == ("OpenRouter", "FULL", result["review_id"])
        assert KEY not in str(config)
    assert {config["agent"] for _, _, config in found} == {"triage", "challenger"}
    run = json.loads(flow.store.rows("run")[0].body)
    tools = {step["block"]: step.get("tools", []) for step in run["steps"]}
    assert tools["triage"][-1] == "propose_action" and tools["challenger"][-1] == "raise_concern"


def test_scenario_search_is_cached_and_bounded(tmp_path, monkeypatch):
    searches, real = [], Knowledge.search
    monkeypatch.setattr(Knowledge, "search", lambda self, *args, **more: searches.append(args) or real(self, *args, **more))
    flow = build(tmp_path, provider(triage=GOOD))
    flow.start("INTAKE-02", graph.RunContext("local", SecretStr(KEY)))
    assert len(searches) == 3  # One by the specialist, then scenarios and background by the challenger.
    cache = ToolCache(items=2, seconds=60)
    for number in range(5):
        assert cache.remember("n", str(number), lambda number=number: {"value": number}) == {"value": number}
    assert len(cache.kept) == 2
    cache.remember("n", "odd", lambda: "x", keep=lambda value: False)
    assert cache.get([(("n",), "odd")]) == {}
    cache.clear([("n",)])
    assert len(cache.kept) == 0


def test_a_second_tenant_sees_nothing_from_the_first(tmp_path):
    flow = build(tmp_path, provider(triage=GOOD, challenge={"concern": "SOURCES_DISAGREE", "cited_fact_ids": ["C1"]}))
    first = flow.start("INTAKE-02", graph.RunContext("alpha:local", SecretStr(KEY), role=RoleId.SUPERVISOR))
    flow.decide(first["review_id"], {"decision": "REJECT", "reviewer": "T", "role": "supervisor", "at": "2026-12-16T20:00:00+00:00"}, "alpha:local")
    recall = lambda scope: CaseMemory(flow.store, flow.knowledge, scope).recall({"case_id": "INTAKE-02"})[0]  # noqa: E731
    assert "chose REJECT" in recall("alpha:local")[0] and recall("beta:local") == []
    with pytest.raises(graph.RunNotFound):
        flow.saved_result(first["review_id"], "beta:local")
    assert not flow.store.rows("run", "beta:local") and flow.store.rows("run", "alpha:local")


def test_tokens_of_a_failed_agent_are_still_counted(tmp_path):
    def handle(request):
        return httpx.Response(200, json=openrouter_tools(json.loads(request.content), {**CAUTIOUS, "hold": False}, 70))
    flow = build(tmp_path, httpx.MockTransport(handle))
    result = flow.start("INTAKE-02", graph.RunContext("local", SecretStr(KEY)))
    assert (result["mode"], result["hold"]) == ("RULES_FALLBACK", True)
    assert json.loads(flow.store.rows("run")[0].body)["tokens"] == 280  # Two calls of the research team and two of triage.


def test_background_is_read_for_context_and_can_never_be_cited(tmp_path):
    """The tool gives no ID, so a claim, a step or a concern that leans on background is refused."""
    table = desk(tmp_path)
    agents, seen = calls([("get_case_facts", {}), ("search_background", {"query": "water governance"}),
                          ("search_scenarios", {"query": "water governance shared by governments"})], [("raise_concern", {"concern": "NONE", "cited_fact_ids": ["C1"]})])
    agents.challenge(SecretStr(KEY), table, "CHECK_SENSOR_FEED")
    results = tool_results(seen[-1])
    found = next(item for item in results if "background" in item)
    assert found["may_be_cited"] is False and found["background"] and not any("id" in item for item in found["background"])
    assert all("docs/sources/" in item["source"] for item in table.background) and not table.passages
    assert "WWDR" not in json.dumps([item for item in results if "background" not in item])
    claim = "Water governance is shared by governments at every level."
    assert citations.check([{"claim": claim, "cites": ["G1"]}, {"claim": claim, "cites": ["K9"]}, {"claim": claim, "cites": ["R1"]}],
                           table.packet["facts"], table.passages) == ([], 3)


@pytest.mark.parametrize("agent", ["triage", "challenger"])
def test_an_agent_that_cites_background_is_stopped(tmp_path, agent):
    final = ("propose_action", {**GOOD, "cited_fact_ids": ["G1"]}) if agent == "triage" else (
        "raise_concern", {"concern": "SOURCES_DISAGREE", "cited_fact_ids": ["G1"]})
    agents, _ = calls(*[[("get_case_facts", {}), ("search_background", {"query": "water governance"})], *[[final]] * 4])
    with pytest.raises(ProviderError):
        if agent == "triage":
            agents.triage(SecretStr(KEY), desk(tmp_path), "", {})
        else:
            agents.challenge(SecretStr(KEY), desk(tmp_path), "CHECK_SENSOR_FEED")


def test_a_run_lists_background_apart_from_its_sources(tmp_path):
    def answer(request):
        body = json.loads(request.content)
        turn = sum(message["role"] == "assistant" for message in body["messages"])
        asked = [("get_case_facts", {}), ("search_background", {"query": "water governance"})] if not turn else [
            next((name, {"propose_action": GOOD, "raise_concern": {"concern": "NONE", "cited_fact_ids": ["C1"]}}[name]) for name in (
                tool["function"]["name"] for tool in body["tools"]) if name in ("propose_action", "raise_concern"))]
        return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": [
            {"id": f"c{turn}{number}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}} for number, (name, args) in enumerate(asked)]}}]})
    store = open_store(tmp_path)
    flow = graph.Flow(Crew(Providers(httpx.MockTransport(answer))), store, Knowledge())
    result = flow.start("INTAKE-02", graph.RunContext("local", SecretStr(KEY)))
    run = json.loads(store.rows("run")[0].body)
    kinds = {item["id"]: item["kind"] for item in run["sources"]}
    assert result["mode"] == "AI_ASSISTED" and result["hold"] and kinds["G1"] == "background" and "G1" not in result["cited"]
    assert not any("UN " in text or "UN-" in text for text in result["facts"].values())
