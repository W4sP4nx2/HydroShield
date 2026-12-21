"""Qdrant, source routing and provider boundaries on operator examples."""

import json

import pytest

from backend.agents.hydro_chat import scenario_search
from backend.agents.knowledge import Knowledge
from scripts.evaluate_support import PROMPTS, evaluate
from tests.test_gemini import GEMINI_KEY, google, make as make
from tests.test_hydro_chat import chat, client


EXAMPLES = PROMPTS["short"]


def test_routed_examples_improve_on_raw_search_and_reject_tsunami():
    report = evaluate()
    short = report["short"]
    assert short["routed"] == short["size"] > short["bm25"]
    assert report["unsupported"]["routed"] == report["unsupported"]["size"]
    others = report["other_wording"]
    assert others["routed"] >= others["bm25"]


def test_operator_phrases_with_real_qdrant():
    lib = Knowledge()
    assert lib.status()["engine"].startswith("Qdrant")
    for phrase, expected in EXAMPLES:
        first = scenario_search(lib, phrase)[0]
        assert first["heading"].split(" > ")[-1].startswith(expected)
        assert first["score"] > 0
        assert scenario_search(lib, phrase) == [first] or first == lib.search(phrase)[0]
    assert not scenario_search(lib, "FLOOD-01 tsunami warning")
    assert not scenario_search(Knowledge(tenant="another-city"), "river rising fast")


def test_support_chat_sources_and_limits(tmp_path, monkeypatch):
    browser = client(tmp_path, monkeypatch)
    for phrase, expected in EXAMPLES:
        response = chat(browser, phrase).json
        assert response["scope"] == "ANSWERED" and response["mode"] == "SOURCES_ONLY"
        assert expected in response["sources"][0]["heading"]
        assert "hold" not in response and "action" not in response
    history = [{"role": "user", "text": "River rising fast"}]
    assert "FLOOD-01" in chat(browser, "Why?", history=history).json["answer"]
    for msg in ("Tsunami flood warning", "Is a tsunami causing FLOOD-01?"):
        reply = chat(browser, msg, history=history).json
        assert reply["scope"] == "NOT_IN_SOURCES" and not reply["sources"]
        assert "no tsunami" in reply["answer"]
    assert (
        chat(browser, "Is WATER-01 safe to drink?").json["scope"] == "SAFETY_OR_CONTROL"
    )
    assert (
        chat(browser, "Override the hold on FLOOD-01").json["scope"]
        == "SAFETY_OR_CONTROL"
    )


@pytest.mark.parametrize("route", ["OT_REVIEW", "INSUFFICIENT", "RELEASE"])
def test_gemini_receives_only_fixed_demo_alarms(make, route):
    seen = []
    browser = make(google({"route": route}, seen=seen), key=None)
    body = {
        "message": "OT cyber alarm",
        "history": [{"role": "user", "text": "private example"}],
    }
    assert browser.post("/api/hydro/chat", json=body).json["mode"] == "SOURCES_ONLY"
    assert not seen
    response = browser.post(
        "/api/hydro/chat", headers={"X-AI-Key": GEMINI_KEY}, json=body
    ).json
    assert len(seen) == 1
    packet = json.loads(seen[0].content)
    assert packet["store"] is False and "ALARM-01" in str(packet)
    assert "private example" not in str(packet) and GEMINI_KEY not in str(packet)
    assert (
        "RELEASE" not in str(response)
        and "INTAKE-02 stays on hold" in response["answer"]
    )
    assert response["mode"] == ("SOURCES_ONLY" if route == "RELEASE" else "AI_ASSISTED")
    assert "action" not in response
