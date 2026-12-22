"""The planner, the specialists, the tool router, the writer and the critic. No agent sees more than its part, and code has the last word."""

import json
from time import monotonic

import httpx
import pytest
from pydantic import SecretStr

pytest.importorskip("flask")
pytest.importorskip("langgraph")
from backend.agents import answer_team, research, sources  # noqa: E402
from backend.agents.app import create_app  # noqa: E402
from backend.agents.knowledge import INDEX, Knowledge  # noqa: E402
from backend.agents.openrouter import ProviderError  # noqa: E402
from backend.agents.providers import Providers  # noqa: E402
from backend.agents.research import FILES, SPECIALISTS, Brief, Ledger, Research, TeamStopped  # noqa: E402
from backend.agents.store import Item, open_store  # noqa: E402
from hydroshield.roles import RoleId  # noqa: E402

KEY = "sk-or-v1-" + "a" * 32
SAYS = {"answer": "INTAKE-02 is on hold.", "citations": [1], "scope": "ANSWERED"}


def model(seen, plan=(), judge=None, write=(SAYS,), verdicts=("SUPPORTED",), tokens=10):
    """A stand-in model. `judge` gets the packet of a specialist. Writers and critics answer in the given order."""
    drafts, checks = list(write), list(verdicts)

    def handle(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": {}})
        body = json.loads(request.content)
        packet, fields = json.loads(body["messages"][1]["content"]), body["response_format"]["json_schema"]["schema"]["properties"]
        name = next(name for name, field in (("planner", "tasks"), ("specialist", "next_query"), ("critic", "verdict"), ("writer", "scope")) if field in fields)
        seen.append((name, body["model"], packet))
        answer = ({"tasks": [{"specialist": who, "query": query} for who, query in plan]} if name == "planner"
                  else (judge or (lambda packet: {"keep": [item["number"] for item in packet["sections"]], "next_query": ""}))(packet) if name == "specialist"
                  else {"verdict": checks.pop(0)} if name == "critic" else drafts.pop(0))
        return httpx.Response(200, json={"model": body["model"], "usage": {"total_tokens": tokens}, "choices": [
            {"finish_reason": "stop", "message": {"content": json.dumps(answer)}}]})
    return httpx.MockTransport(handle)


def study(transport, question="Why is INTAKE-02 on hold, and who can approve it?", team=FILES, cap=9000, seconds=30, **more):
    ledger = Ledger(Providers(transport), SecretStr(KEY), cap, monotonic() + seconds)
    return Research(Knowledge()).run(Brief(ledger, question, tuple(team), **more)), ledger


def headings(found):
    return [item["heading"].split(" > ")[-1] for item in found.passages]


# ---- the planner and the specialists --------------------------------------------------------------------------------

def test_every_scenario_section_belongs_to_exactly_one_specialist():
    for item in json.loads(INDEX.read_text(encoding="utf-8"))["passages"]:
        owners = [name for name in FILES if SPECIALISTS[name].kind == item["kind"] and research._in_part(SPECIALISTS[name], item["heading"])]
        assert len(owners) == 1, item["heading"]


def test_a_question_with_two_parts_goes_to_two_specialists():
    seen = []
    found, _ = study(model(seen, plan=[("cases", "INTAKE-02 hold"), ("rules", "approval policy acknowledge refer")]))
    assert any(name.startswith("INTAKE-02") for name in headings(found)) and any(name.startswith("Approval policy") for name in headings(found))
    assert [line["specialist"] for line in found.lines] == ["rules", "cases"] and [name for name, *_ in seen].count("specialist") == 2


def test_a_specialist_searches_again_with_better_words_and_then_stops():
    seen = []
    replies = iter([{"keep": [], "next_query": "stale sensor reading too old"}, {"keep": [1], "next_query": "one more"}])
    found, _ = study(model(seen, plan=[("rules", "gauge went quiet")], judge=lambda packet: next(replies)), "Why did the gauge go quiet?")
    assert headings(found) == ["Sensor policy: when is a reading too old?"]
    assert found.lines == [{"specialist": "rules", "searches": research.ROUNDS, "kept": 1}]


def test_a_specialist_stays_in_its_own_sources():
    found, _ = study(model([], plan=[("rules", "INTAKE-02 hold missing reading")]), "Which policy covers a missing reading?")
    assert not any(name.startswith("INTAKE") for name in headings(found))
    barred, _ = study(model([], plan=[("operations", "two plant alarms together")]), barred=("ALARM-01",))
    assert not any(name.startswith("ALARM-01") for name in headings(barred))


def test_a_named_case_is_looked_up_even_when_the_planner_forgets_it():
    """A small local model sent this question to the rules specialist only."""
    found, _ = study(model([], plan=[("rules", "hold reason")]), "Why is INTAKE-02 on hold?")
    assert any(name.startswith("INTAKE-02") for name in headings(found))
    elsewhere, _ = study(model([], plan=[("rules", "turbidity policy")]), "Is COVID-19 in the turbidity policy?")
    assert [line["specialist"] for line in elsewhere.lines] == ["rules"]


def test_an_unknown_specialist_a_wrong_number_and_too_many_tasks_are_dropped():
    found, _ = study(model([], plan=[("shell", "rm"), ("cases", "INTAKE-02"), ("cases", "again"), ("rules", "policy"), ("operations", "roles")],
                           judge=lambda packet: {"keep": [99, 1], "next_query": ""}), tasks=2)
    assert [(line["specialist"], line["kept"]) for line in found.lines] == [("rules", 1), ("cases", 1)]


def test_the_limits_stop_the_team_before_a_call():
    for limits in ({"cap": 10}, {"seconds": -1}):
        seen = []
        found, _ = study(model(seen), **limits)
        assert isinstance(found.failure, TeamStopped) and not seen and not found.passages


def test_specialists_side_by_side_cannot_pass_the_cap_together():
    seen = []
    plan = [("rules", "turbidity policy"), ("cases", "INTAKE-02"), ("operations", "alert escalation")]
    _, ledger = study(model(seen, plan=plan, tokens=600), cap=2600)
    assert sum(call["tokens"] or 0 for call in ledger.calls) <= 2600 and len(seen) < 4


def test_the_small_calls_can_use_a_faster_model(monkeypatch):
    monkeypatch.setenv("OPENROUTER_FAST_MODEL", "small-model")
    seen = []
    study(model(seen, plan=[("cases", "INTAKE-02")]))
    assert {name for _, name, _ in seen} == {"small-model"}


# ---- the chat -------------------------------------------------------------------------------------------------------

@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(sources.UsgsGauge, "latest", classmethod(lambda cls: {
        "status": "available", "value_fnu": 12.5, "observed_at_utc": "2026-12-22T03:00:00+00:00", "approval_status": "Provisional"}))
    monkeypatch.setattr(sources.PublicReadings, "_discharge", lambda self: None)

    def build(transport):
        app = create_app(transport=transport, state_dir=tmp_path)
        browser = app.test_client()
        browser.environ_base["HTTP_ORIGIN"] = "http://localhost"
        browser.post("/api/session", json={"account": "demo-supervisor"})
        browser.post("/api/key", json={"key": KEY})
        return browser
    return build


def ask(browser, message, **more):
    return browser.post("/api/hydro/chat", json={"message": message, **more}).json


def test_each_agent_does_one_job_and_the_page_is_told_who_worked(site):
    seen = []
    reply = ask(site(model(seen, plan=[("cases", "INTAKE-02 hold")])), "Why is INTAKE-02 on hold?")
    assert reply["mode"] == "AI_ASSISTED" and [name for name, *_ in seen] == ["planner", "specialist", "writer", "critic"]
    assert [step["agent"] for step in reply["team"]] == ["cases", "writer", "critic"]
    planner, writer = seen[0][2], seen[2][2]
    assert "sections" not in planner and "passages" not in planner and set(writer) == {"question", "history", "passages"}


def test_the_critic_sends_a_draft_back_once(site):
    seen = []
    fixed = {**SAYS, "answer": "INTAKE-02 is on hold. A reading is missing."}
    reply = ask(site(model(seen, plan=[("cases", "INTAKE-02")], write=(SAYS, fixed), verdicts=("MISSING_PART", "SUPPORTED"))), "Why is INTAKE-02 on hold?")
    assert reply["answer"] == fixed["answer"] and seen[4][2]["problem"] == answer_team.PROBLEMS["MISSING_PART"]


def test_an_answer_that_the_critic_never_accepts_is_not_shown(site):
    reply = ask(site(model([], plan=[("cases", "INTAKE-02")], write=(SAYS, SAYS), verdicts=("NOT_SUPPORTED", "NOT_SUPPORTED"))), "Why is INTAKE-02 on hold?")
    assert reply["mode"] == "SOURCES_ONLY" and "did not accept" in reply["notice"] and not reply["team"]


def test_code_overrules_a_critic_that_accepts_an_invented_number(site):
    seen = []
    reply = ask(site(model(seen, plan=[("cases", "INTAKE-02")], write=({**SAYS, "answer": "The reading was 99 NTU."},))), "Why is INTAKE-02 on hold?")
    assert reply["mode"] == "SOURCES_ONLY" and "99" not in reply["answer"] and "critic" not in [name for name, *_ in seen]


def test_a_refusal_uses_our_words(site):
    reply = ask(site(model([], plan=[("cases", "INTAKE-02")], write=({"answer": "Drink it.", "citations": [], "scope": "SAFETY_OR_CONTROL"},))), "Why is INTAKE-02 on hold?")
    assert reply["scope"] == "SAFETY_OR_CONTROL" and "Drink" not in reply["answer"] and not reply["sources"]


def test_the_planner_gets_the_short_term_memory(site):
    seen = []
    history = [{"role": "user", "text": "Why is INTAKE-02 on hold?"}, {"role": "hydro", "text": "A reading is missing."}]
    ask(site(model(seen, plan=[("cases", "INTAKE-02")])), "What is the turbidity policy?", history=history)
    assert seen[0][2]["history"] == history


# ---- the tool router ------------------------------------------------------------------------------------------------

def test_long_term_memory_is_the_visitors_own_records_and_needs_the_right(tmp_path):
    store = open_store(tmp_path)
    store.append("demo:a", Item("note", "1", {"agent": "challenger", "case_id": "INTAKE-02", "trace_id": "1" * 32, "text": "The feed was old."}))
    router = sources.Tools(store, Knowledge())
    question = "What was the earlier decision on INTAKE-02?"
    assert "The feed was old." in router.offered(question, "demo:a", RoleId.SUPERVISOR)["records"](question)[0]["text"]
    assert router.offered(question, "demo:b", RoleId.SUPERVISOR)["records"](question) == []
    assert "records" not in router.offered(question, "demo:a", RoleId.EVERYONE)


def test_a_scenario_question_is_offered_no_outside_tool(tmp_path):
    router = sources.Tools(open_store(tmp_path), Knowledge())
    for question in ("Why is INTAKE-02 on hold?", "What is the turbidity policy?", "Who can approve a referral?"):
        assert router.offered(question, "demo:a", RoleId.SUPERVISOR) == {}


def test_a_public_reading_is_labelled_as_outside(site):
    seen = []
    write = {"answer": "The USGS gauge read 12.5 FNU at 03:00 UTC.", "citations": [1], "scope": "ANSWERED"}
    reply = ask(site(model(seen, plan=[("gauges", "latest turbidity")], write=(write,))), "What is the latest USGS reading at Hackberry?")
    assert reply["mode"] == "AI_ASSISTED" and reply["sources"][0]["source"] == "USGS Water Data"
    assert reply["label"] == "Outside reading, not evidence about any case" and [step["agent"] for step in reply["team"]] == ["gauges", "writer", "critic"]


def test_an_outside_question_without_a_key_calls_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(sources.PublicReadings, "__call__", lambda self, query: pytest.fail("No planner, so no tool."))
    reply = ask(create_app(transport=model([]), state_dir=tmp_path).test_client(), "What is the latest Blumenau river discharge?")
    assert reply["mode"] == "SOURCES_ONLY"


def test_a_provider_that_refuses_is_not_asked_again():
    seen = []

    def refuse(request):
        seen.append(request)
        return httpx.Response(429, json={})
    found, _ = study(httpx.MockTransport(refuse))
    assert isinstance(found.failure, ProviderError) and not isinstance(found.failure, TeamStopped) and len(seen) == 1
