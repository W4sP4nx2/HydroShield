"""The guardrail step: plain code that can add a hold and never clear one. The roster is read from the same graph."""

from pathlib import Path

import pytest

pytest.importorskip("flask")
from backend.agents import flow as graph, guardrail, tool_agents  # noqa: E402
from backend.agents.contracts import ContractError, checked  # noqa: E402
from backend.agents.crew import evidence_agent  # noqa: E402
from backend.agents.roster import roster  # noqa: E402
from backend.agents.team_contracts import TITLES  # noqa: E402
from tests.test_agents import make  # noqa: E402, F401
from tests.test_team import run, talk  # noqa: E402

ROOT = Path(__file__).parents[1]
HELD = evidence_agent("INTAKE-02")
CHOICE = {"action": HELD["default_action"], "cited_fact_ids": ["C1"], "question_scope": "NO_QUESTION", "reasons": [], "next": "FINISH"}
NONE = {"code": "NONE", "text": "ok", "cited": []}


def look(choice=CHOICE, concern=NONE, held=True, reasons=(), tokens=10, cap=100, packet=HELD):
    found = checked(guardrail.GuardrailCheck, guardrail.check(packet, choice, concern, held, list(reasons), {}, tokens, cap))
    return {item["name"]: item["outcome"] for item in found["checks"]}, found["adds_hold"]


def test_a_run_inside_its_limits_passes_and_changes_nothing():
    outcomes, adds = look()
    assert set(outcomes.values()) == {"PASSED"} and not adds
    assert look(None, None, tokens=0)[0] == {**dict.fromkeys(guardrail.INSIDE, "NOT_NEEDED"), "RULE_HOLD": "PASSED", "PERMITTED_STEP": "PASSED"}


@pytest.mark.parametrize("name, change", [
    ("RULE_HOLD", {"held": False}), ("RULE_HOLD", {"held": False, "packet": evidence_agent("INTAKE-01"), "choice": None, "concern": {**NONE, "code": "SOURCES_DISAGREE"}}),
    ("PERMITTED_STEP", {"choice": {**CHOICE, "action": "REFER_WATER_QUALITY"}}), ("CITED_FACTS", {"choice": {**CHOICE, "cited_fact_ids": ["X9"]}}),
    ("CLAIM_LIMITS", {"reasons": [{"claim": "The water is safe to drink.", "cites": ["C1"]}]}),
    ("CLAIM_LIMITS", {"reasons": [{"claim": "Open the valve.", "cites": ["C1"]}]})])
def test_each_broken_limit_is_blocked_and_adds_a_hold(name, change):
    outcomes, adds = look(**change)
    assert outcomes[name] == "BLOCKED" and adds


def test_the_token_limit_is_reported_and_adds_no_hold():
    outcomes, adds = look(tokens=101)
    assert outcomes["TOKEN_CAP"] == "BLOCKED" and not adds


def test_the_answer_cannot_say_that_a_blocked_limit_needs_no_hold():
    found = guardrail.check(HELD, CHOICE, NONE, False, [], {}, 1, 2)
    with pytest.raises(ContractError):
        checked(guardrail.GuardrailCheck, {**found, "adds_hold": False})


def test_the_step_runs_before_every_review_and_can_only_add_a_hold(make, monkeypatch):  # noqa: F811
    client = make()
    result = run(client, "INTAKE-01")
    messages = talk(client, result)["messages"]
    assert [item["from_agent"] for item in messages][-2:] == ["guardrail", "review"] and not result["hold"]
    real = guardrail.check
    monkeypatch.setattr(guardrail, "check", lambda *values: {**real(*values), "checks": [
        {"name": name, "outcome": "BLOCKED" if name == "RULE_HOLD" else "PASSED"} for name in guardrail.INSIDE], "adds_hold": True})
    assert run(client, "INTAKE-01")["hold"] is True
    assert graph.WRITES["guardrail"] == {"guard", "held"} and graph.keep_hold(True, False)


def test_the_roster_is_the_team_that_runs(make):  # noqa: F811
    found = make().get("/api/roster").json
    team = {item["name"]: item for item in found["team"]}
    assert found == roster() and team.keys() == TITLES.keys()
    for name, reads in graph.READS.items():
        assert team[name]["reads"] == list(reads.model_fields) and set(team[name]["writes"]) == graph.WRITES[name]
    assert {name for name, item in team.items() if item["settled_by"] == "AI"} == {*tool_agents.MODEL_CALLS, "research"}
    assert {name for name, item in team.items() if item["settled_by"] == "PERSON"} == {"person", "receiver"}
    assert {name for name, item in team.items() if "held" in item["writes"]} == {"evidence", "satellite", "challenger", "guardrail"}
    assert all((ROOT / item["code"]).is_file() for item in team.values())
