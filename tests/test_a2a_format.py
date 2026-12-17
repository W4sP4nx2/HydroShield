"""Our agent cards, messages and tasks against the fields that the A2A 1.0 specification lists and requires."""

import json
from pathlib import Path

import pytest

pytest.importorskip("flask")
jsonschema = pytest.importorskip("jsonschema")
from backend.agents.contracts import AGENTS  # noqa: E402
from tests.test_agents import make, provider  # noqa: E402, F401
from tests.test_team import ENGINES, decide, run, talk  # noqa: E402

SCHEMA = json.loads((Path(__file__).parents[1] / "configs/a2a/v1-objects.schema.json").read_text(encoding="utf-8"))
VERSION = {"A2A-Version": "1.0"}


def fits(name, value):
    jsonschema.Draft202012Validator({"$ref": f"#/$defs/{name}", "$defs": SCHEMA["$defs"]}).validate(value)


def ask(client, agent, case="INTAKE-02", headers=VERSION, **more):
    message = {"messageId": "1", "role": "ROLE_USER", "parts": [{"data": {"case_id": case}}], **more}
    return client.post(f"/agents/{agent}/message:send", json={"message": message}, headers=headers)


@pytest.mark.parametrize("agent", AGENTS)
def test_every_agent_card_has_the_required_fields_and_no_other(make, agent):  # noqa: F811
    fits("AgentCard", make().get(f"/agents/{agent}/.well-known/agent-card.json").json)


@pytest.mark.parametrize("case", ["INTAKE-01", "INTAKE-02", "FLOOD-01"])
@pytest.mark.parametrize("engine", ENGINES)
def test_a_run_is_one_task_with_every_message_once(make, case, engine):  # noqa: F811
    client = make()
    result = run(client, case, engine)
    path = f"/api/runs/{result['review_id']}/a2a"
    task = client.get(path).json
    fits("Task", task)
    assert (task["id"], task["contextId"], task["status"]["state"]) == (result["review_id"], case, "TASK_STATE_INPUT_REQUIRED")
    assert decide(client, result).status_code == 200
    task = client.get(path).json
    fits("Task", task)
    assert task["status"]["state"] == "TASK_STATE_COMPLETED" and [item["name"] for item in task["artifacts"]] == ["ReviewResult", "HandoffRecord"]
    messages = {item["id"]: item["payload"] for item in talk(client, result)["messages"]}
    sent = {item.get("messageId") or item["artifactId"]: next(part["data"] for part in item["parts"] if "data" in part) for item in task["history"] + task["artifacts"]}
    assert sent == messages
    assert all(part["mediaType"] == "application/json" for item in task["history"] + task["artifacts"] for part in item["parts"] if "data" in part)
    assert {item["role"] for item in task["history"] if item["metadata"]["from"] == "person"} == {"ROLE_USER"}


def test_one_agent_answers_with_a_message_and_the_review_with_a_task(make):  # noqa: F811
    client = make()
    reply = ask(client, "evidence", contextId="c")
    fits("SendMessageResponse", reply.json)
    assert reply.json["message"]["contextId"] == "c" and reply.mimetype == "application/a2a+json" and reply.headers["A2A-Version"] == "1.0"
    task = ask(client, "review").json
    fits("SendMessageResponse", task)
    again = client.get(f"/agents/review/tasks/{task['task']['id']}", headers=VERSION)
    assert again.json == task["task"] and again.mimetype == "application/a2a+json"


def test_errors_have_the_form_and_reason_of_the_specification(make):  # noqa: F811
    client = make()
    mine = ask(client, "review").json["task"]["id"]
    cases = [
        (ask(client, "evidence", headers={}), 400, "VERSION_NOT_SUPPORTED"), (ask(client, "evidence", taskId="1" * 32), 404, "TASK_NOT_FOUND"),
        (ask(client, "review", taskId=mine), 400, "UNSUPPORTED_OPERATION"), (ask(client, "review", contextId="other"), 400, "INVALID_REQUEST"),
        (client.get("/agents/review/tasks", headers=VERSION), 400, "UNSUPPORTED_OPERATION"),
        (client.post("/agents/evidence/message:stream", json={}, headers=VERSION), 400, "UNSUPPORTED_OPERATION"),
        (client.get(f"/agents/evidence/tasks/{mine}", headers=VERSION), 404, "TASK_NOT_FOUND"),
        (client.post(f"/agents/review/tasks/{mine}:cancel", json={}, headers=VERSION), 400, "TASK_NOT_CANCELABLE")]
    for reply, status, reason in cases:
        error = reply.json["error"]
        assert (reply.status_code, error["code"], error["details"][0]["reason"]) == (status, status, reason) and error["message"]
    assert client.get(f"/agents/review/tasks/{mine}", headers=VERSION).json["status"]["state"] == "TASK_STATE_INPUT_REQUIRED"  # Nothing changed.


def test_another_visitor_gets_the_same_answer_as_for_an_unknown_task(make, monkeypatch):  # noqa: F811
    monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", "header")
    first, second = make(), make()
    mine = run(first)["review_id"]
    replies = [second.get(f"/agents/review/tasks/{name}", headers=VERSION) for name in (mine, "1" * 32)]
    assert [reply.status_code for reply in replies] == [404, 404] and replies[0].json == replies[1].json
    assert second.get(f"/api/runs/{mine}/a2a").status_code == 404
