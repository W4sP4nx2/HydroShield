"""A person can pick the model that answers in Hydro. The choice can't reach another company, host or request."""

import json

import httpx
import pytest

pytest.importorskip("flask")
from backend.agents import models  # noqa: E402
from backend.agents.app import create_app  # noqa: E402
from tests.test_hydro_chat import KEY, chat, client  # noqa: E402

ANSWER = {"answer": "INTAKE-02 is on hold because the 10:05 UTC reading is missing.", "citations": [1], "scope": "ANSWERED"}
QUESTION = "Why is INTAKE-02 on hold?"


def test_the_list_is_public_and_has_no_routing_detail(tmp_path, monkeypatch):
    listed = client(tmp_path, monkeypatch).get("/api/hydro/status").json["models"]
    assert [item["id"] for item in listed] == [item.id for item in models.CATALOG]
    assert all(item.keys() == {"id", "name", "provider", "context"} and item["context"] > 0 for item in listed)


@pytest.mark.parametrize("model", [item for item in models.CATALOG if item.provider == "OpenRouter"], ids=lambda item: item.id)
def test_the_picked_model_is_asked_with_the_same_privacy_rules(tmp_path, monkeypatch, model):
    seen = []
    reply = chat(client(tmp_path, monkeypatch, ANSWER, seen), QUESTION, model=model.id).json
    assert reply["mode"] == "AI_ASSISTED" and reply["usage"]["model"] == model.id
    assert len(seen) > 1 and {body["model"] for body in seen} == {model.id}  # Every step of the team, also the small searches.
    routing = seen[0]["provider"]
    assert routing["zdr"] and routing["data_collection"] == "deny" and not routing["allow_fallbacks"] and len(routing["only"]) == 1
    assert model.route in (None, routing["only"][0])
    assert ("temperature" in seen[0]) != model.reasons and (seen[0]["max_tokens"] >= 4096) == model.reasons


def test_the_choice_ends_with_the_request_and_is_not_reused_for_another_model(tmp_path, monkeypatch):
    seen = []
    browser = client(tmp_path, monkeypatch, ANSWER, seen)
    for name in ("anthropic/claude-haiku-5.5", "openai/gpt-6.2-sol", ""):
        assert chat(browser, QUESTION, model=name).json["mode"] == "AI_ASSISTED"
    assert list(dict.fromkeys(body["model"] for body in seen)) == ["anthropic/claude-haiku-5.5", "openai/gpt-6.2-sol", "openai/gpt-4.1-mini"]


@pytest.mark.parametrize("name", ["openai/unknown", "gemini-4-hydrogen", "openai/gpt-oss-120b"])
def test_an_unlisted_model_or_one_from_another_company_is_refused(tmp_path, monkeypatch, name):
    seen = []
    assert chat(client(tmp_path, monkeypatch, ANSWER, seen), QUESTION, model=name).status_code == 400 and not seen


def test_without_a_key_the_choice_changes_nothing(tmp_path, monkeypatch):
    reply = chat(client(tmp_path, monkeypatch), QUESTION, model="anthropic/claude-sonnet-5.6").json
    assert reply["mode"] == "SOURCES_ONLY" and reply["usage"] is None


def test_the_answer_reports_the_tokens_it_used(tmp_path, monkeypatch):
    seen = []
    reply = chat(client(tmp_path, monkeypatch, ANSWER, seen), QUESTION).json
    assert reply["usage"]["tokens"] == 10 * len(seen)  # The stand-in model reports 10 tokens for each call of the team.
