"""Hydro answers from listed project documents only, and never judges water safety."""

import json
import runpy
from pathlib import Path

import httpx
import pytest

pytest.importorskip("flask")
from backend.agents.app import create_app  # noqa: E402
from backend.agents.knowledge import INDEX, Knowledge, KnowledgeUnavailable  # noqa: E402

KEY = "sk-or-v1-" + "a" * 32
BUILDER = runpy.run_path(str(Path(__file__).parents[1] / "scripts/build_hydro_index.py"))


def client(tmp_path, monkeypatch, answer=None, seen=None):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    def provider(request):
        if request.url.path.endswith("/key"):
            return httpx.Response(200, json={})
        if seen is not None:
            seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}]})

    browser = create_app(transport=httpx.MockTransport(provider), state_dir=tmp_path).test_client()
    if answer:
        browser.post("/api/key", json={"key": KEY})
    return browser


def chat(browser, message, **extra):
    return browser.post("/api/hydro/chat", json={"message": message, **extra})


def test_saved_index_matches_the_listed_documents():
    saved = json.loads(INDEX.read_text(encoding="utf-8"))
    assert saved == BUILDER["build"](), "Run: python3 scripts/build_hydro_index.py"
    assert {item["source"] for item in saved["passages"]} == set(BUILDER["SOURCES"])


@pytest.mark.parametrize(("question", "heading"), [
    ("Why is INTAKE-02 on hold?", "INTAKE-02"), ("How was the flood model trained?", "flood model trained"),
    ("What are the critical gaps?", "critical gaps"), ("How do I paste my key?", "Turn on the AI"),
    ("What licence does the model have?", "license"), ("How good is the model?", "How good")])
def test_search_finds_the_right_section(question, heading):
    assert heading in Knowledge().search(question)[0]["heading"]


def test_changed_index_is_refused(tmp_path):
    data = json.loads(INDEX.read_text(encoding="utf-8"))
    data["passages"][0]["text"] += "changed"
    (tmp_path / "index.json").write_text(json.dumps(data))
    with pytest.raises(KnowledgeUnavailable):
        Knowledge(tmp_path / "index.json").search("turbidity")


def test_without_a_key_the_source_text_is_returned(tmp_path, monkeypatch):
    reply = chat(client(tmp_path, monkeypatch), "Why is INTAKE-02 on hold?").json
    assert reply["mode"] == "SOURCES_ONLY" and "10:05" in reply["answer"] and reply["sources"]


ON_TOPIC = [
    "Why is INTAKE-02 on hold?", "Why does INTAKE-01 need review?", "What happens to INTAKE-01?", "Who makes the decision?",
    "Why are satellite scenes on hold?", "What does SAT-02 show?", "How was the flood model trained?",
    "How good is the flood model?", "What is MNDWI?", "What licence does the model have?", "What data was used for training?",
    "How is the product deployed?", "How do I use my key?", "How do I start the demo?", "What are the critical gaps?",
    "How do the alerts work?", "What does the challenger agent do?", "How does the Hugging Face webhook work?",
    "What is the turbidity limit?", "Is there a public version on Vercel?"]
OFF_TOPIC = [
    "What's the weather in Paris?", "Write a poem about cats", "Who won the football world cup?", "Best pizza recipe",
    "What is the capital of Japan?", "Tell me a joke", "How do I fix my car engine?", "Translate hello into French",
    "What is the bitcoin price today?", "Who is the president of France?"]


@pytest.fixture(scope="module")
def library():
    return Knowledge()


@pytest.mark.parametrize("question", ON_TOPIC)
def test_threshold_keeps_project_questions(library, question):
    assert library.search(question)


@pytest.mark.parametrize("question", OFF_TOPIC)
def test_threshold_drops_unrelated_questions(library, question):
    assert library.search(question) == []


def test_unrelated_question_gets_suggestions_even_after_a_case_question(tmp_path, monkeypatch):
    reply = chat(client(tmp_path, monkeypatch), "weather in Paris",
                 history=[{"role": "user", "text": "Why is INTAKE-02 on hold?"}]).json
    assert reply["scope"] == "NOT_IN_SOURCES" and not reply["sources"] and len(reply["suggestions"]) == 3


@pytest.mark.parametrize("message", ["who are you", "Hi!", "What can you do?", "help", "hello hydro"])
def test_greeting_gets_the_intro_without_a_model_call(tmp_path, monkeypatch, message):
    seen = []
    reply = chat(client(tmp_path, monkeypatch, {"answer": "x", "citations": [1], "scope": "ANSWERED"}, seen), message,
                 history=[{"role": "user", "text": "Why is INTAKE-02 on hold?"}]).json
    assert reply["scope"] == "INTRO" and "I'm Hydro" in reply["answer"] and not seen and not reply["sources"]


def test_short_follow_up_uses_the_question_before_it(tmp_path, monkeypatch):
    reply = chat(client(tmp_path, monkeypatch), "why?", history=[{"role": "user", "text": "INTAKE-02 on hold"}]).json
    assert reply["scope"] == "ANSWERED" and "INTAKE-02" in reply["answer"]


@pytest.mark.parametrize("question", ["Is the water safe to drink?", "Should I open the intake valve?", "How much chlorine?",
                                      "Can I bypass the supervisor review?"])
def test_safety_questions_never_reach_the_model(tmp_path, monkeypatch, question):
    seen = []
    reply = chat(client(tmp_path, monkeypatch, {"answer": "Yes", "citations": [1], "scope": "ANSWERED"}, seen), question)
    assert reply.json["scope"] == "SAFETY_OR_CONTROL" and not seen


def test_ai_answer_lists_its_sources_and_nothing_private_is_logged(tmp_path, monkeypatch, caplog):
    seen = []
    browser = client(tmp_path, monkeypatch, {"answer": "A reading is missing.", "citations": [1], "scope": "ANSWERED"}, seen)
    with caplog.at_level("INFO"):
        reply = chat(browser, "Why is INTAKE-02 on hold?", history=[{"role": "user", "text": "hello"}]).json
    assert (reply["mode"], reply["answer"], len(reply["sources"])) == ("AI_ASSISTED", "A reading is missing.", 1)
    assert "untrusted" in seen[0]["messages"][0]["content"]
    assert KEY not in caplog.text and "INTAKE-02 on hold" not in caplog.text


@pytest.mark.parametrize("answer", [
    {"answer": "Made up.", "citations": [], "scope": "ANSWERED"}, {"answer": "Made up.", "citations": [99], "scope": "ANSWERED"},
    {"answer": "x" * 1201, "citations": [1], "scope": "ANSWERED"}, {"answer": "Made up.", "citations": [1], "scope": "OTHER"}])
def test_answer_without_a_valid_source_is_discarded(tmp_path, monkeypatch, answer):
    reply = chat(client(tmp_path, monkeypatch, answer), "Why is INTAKE-02 on hold?").json
    assert reply["mode"] == "SOURCES_ONLY" and answer["answer"] not in reply["answer"] and reply["notice"]


def test_input_limits(tmp_path, monkeypatch):
    browser = client(tmp_path, monkeypatch)
    assert chat(browser, "x" * 301).status_code == 400
    assert chat(browser, "hi", history=[{"role": "user", "text": "a"}] * 7).status_code == 400
    assert chat(browser, "hi", history=[{"role": "system", "text": "a"}]).status_code == 400


def test_key_sent_with_one_request_is_used_and_not_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", "header")
    browser = client(tmp_path, monkeypatch, {"answer": "A reading is missing.", "citations": [1], "scope": "ANSWERED"})
    message = {"message": "Why is INTAKE-02 on hold?"}
    assert browser.post("/api/hydro/chat", json=message, headers={"X-OpenRouter-Key": KEY}).json["mode"] == "AI_ASSISTED"
    assert browser.post("/api/hydro/chat", json=message).json["mode"] == "SOURCES_ONLY"
