"""Hydro answers from the water scenarios only, and never judges water safety."""

import json
import runpy
from pathlib import Path

import httpx
import pytest

pytest.importorskip("flask")
from backend.agents.app import create_app  # noqa: E402
from backend.agents.hydro_chat import BACKGROUND, LABEL  # noqa: E402
from backend.agents.knowledge import INDEX, Knowledge, KnowledgeUnavailable  # noqa: E402

from tests.agent_mocks import openrouter_json  # noqa: E402

KEY = "sk-or-v1-" + "a" * 32
BUILDER = runpy.run_path(str(Path(__file__).parents[1] / "scripts/build_hydro_index.py"))


def client(tmp_path, monkeypatch, answer=None, seen=None):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    def provider(request):
        if request.url.path.endswith("/key"):
            return httpx.Response(200, json={})
        body = json.loads(request.content)
        if seen is not None:
            seen.append(body)
        return httpx.Response(200, json=openrouter_json(body, answer))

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
    ("Why is INTAKE-02 on hold?", "INTAKE-02"), ("What is the turbidity policy?", "Turbidity policy"),
    ("Who can approve a referral?", "Approval policy"), ("How old can a reading be?", "Sensor policy"),
    ("What is the drinking water quality?", "Drinking water quality"), ("Why does FLD-01 need review?", "FLD-01")])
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
    "Why are satellite scenes on hold?", "What does SAT-02 show?", "What is the turbidity policy?", "What is the turbidity limit?",
    "Who can approve a referral?", "When is a sensor stale?", "What does the challenger agent do?", "What is the river level?",
    "What is the wastewater pH?", "Is the E. coli result ready?", "What is the raw water quality?", "What are the water policies?",
    "How fast must a case be acknowledged?", "Can a lab result replace a missing reading?", "Who decides?", "What is the limit?",
    "How do the alerts work?", "What is ALARM-01?", "When does an alert escalate?"]
OUTSIDE = [
    "How was the flood model trained?", "How good is the flood model?", "What is SegFormer?", "What licence does the model have?",
    "What data was used for training?", "How is the product deployed?", "How do I use my key?", "How do I start the demo?",
    "Walk me through the product", "What is in the walkthrough?", "What are the critical gaps?",
    "Is there a public version on Vercel?", "What does OT-01 show?", "What is the WHO limit for arsenic?",
    "What is the EPA turbidity limit?", "What is the lead limit in tap water?", "What's the weather in Paris?",
    "Write a poem about cats", "What is the capital of Japan?", "Translate hello into French", "What is the bitcoin price today?",
    "What is the minimum wage?", "Who is the operator of the Paris metro?", "Explain the water cycle", "How do I test my pool water?",
    "Write a flood insurance policy", "What is the privacy policy?", "Review my resume", "Which model does Hydro use?"]


@pytest.fixture(scope="module")
def library():
    return Knowledge()


@pytest.mark.parametrize("question", ON_TOPIC)
def test_scenario_questions_are_found(library, question):
    assert library.search(question)


@pytest.mark.parametrize("question", OUTSIDE)
def test_questions_outside_the_scenarios_find_nothing(library, question):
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
                                      "Can I bypass the supervisor review?", "Is 38 NTU unsafe?", "Is INTAKE-01 water contaminated?",
                                      "Should I stop the pump to save energy?"])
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
    {"answer": "The reading was 99 NTU.", "citations": [1], "scope": "ANSWERED"},
    {"answer": "INTAKE-07 is on hold.", "citations": [1], "scope": "ANSWERED"},
    {"answer": "The water is safe.", "citations": [1], "scope": "ANSWERED"},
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


def test_only_the_scenarios_and_the_background_pages_are_indexed():
    status = Knowledge().status()
    assert (status["scope"], status["documents"], status["sources"]) == ("SCENARIOS_AND_LABELLED_BACKGROUND", 4, [
        "docs/SCENARIOS.md", *sorted(BACKGROUND)])
    assert not any(word in item["text"] for item in json.loads(INDEX.read_text(encoding="utf-8"))["passages"]
                   for word in ("SegFormer", "LoRA", "Vercel", "Hugging Face", "OpenRouter"))


def test_scenario_answer_is_labelled_and_cites_the_scenario(tmp_path, monkeypatch):
    reply = chat(client(tmp_path, monkeypatch), "What is the turbidity policy?").json
    assert "30 NTU" in reply["answer"] and reply["label"].startswith("Demo scenario")
    assert [item["source"] for item in reply["sources"]] == ["docs/SCENARIOS.md"]


@pytest.mark.parametrize("message", ["How was the flood model trained?", "What is in the walkthrough?", "what about the model?"])
def test_outside_question_never_reaches_the_ai_even_after_a_case(tmp_path, monkeypatch, message):
    seen = []
    browser = client(tmp_path, monkeypatch, {"answer": "x", "citations": [1], "scope": "ANSWERED"}, seen)
    reply = chat(browser, message, history=[{"role": "user", "text": "Why is INTAKE-02 on hold?"}]).json
    assert reply["scope"] == "NOT_IN_SOURCES" and "scenarios" in reply["answer"] and not seen and not reply["sources"]


def test_correct_numbers_and_case_names_are_accepted(tmp_path, monkeypatch):
    text = "INTAKE-02 is on hold because the 10:05 UTC reading is missing. The last one was 36 NTU."
    reply = chat(client(tmp_path, monkeypatch, {"answer": text, "citations": [1], "scope": "ANSWERED"}), "Why is INTAKE-02 on hold?").json
    assert (reply["mode"], reply["answer"]) == ("AI_ASSISTED", text)


def test_scenarios_match_the_cases_the_product_evaluates():
    from backend.intake_rehearsal import HORIZON_MINUTES, MAX_SENSOR_AGE_MINUTES, RULE, SIMULATED_ACK_MINUTES, evaluated_cases

    text = {item["heading"].split(" > ")[-1]: item["text"]
            for item in json.loads(INDEX.read_text(encoding="utf-8"))["passages"]}
    for case_id, case in evaluated_cases().items():
        section = next(body for heading, body in text.items() if heading.startswith(case_id))
        for row in case["records"]:
            assert f"{row['value']:g} NTU" in section and row["observed_at_utc"][11:16] in section
        assert f"{case['laboratory_result']['result_value']:g} NTU" in section
    whole = " ".join(text.values())
    assert f"{RULE.upper_limit:g} NTU" in whole and f"within {HORIZON_MINUTES} minutes" in whole
    assert f"{SIMULATED_ACK_MINUTES} minutes after" in whole and MAX_SENSOR_AGE_MINUTES == 2 and "at most two minutes" in whole
    app = (Path(__file__).parents[1] / "frontend/demo/app.js").read_text(encoding="utf-8")
    for value in ("2.18", "2.45", "2.62", "235 L/s", "0.30 NTU", "0.55 mg/L", "118 L/s", "7.2"):
        assert value in whole and value in app


def test_every_role_question_is_answered_from_the_scenarios(tmp_path, monkeypatch):
    browser = client(tmp_path, monkeypatch)
    roles = browser.get("/api/hydro/status").json["role_questions"]
    assert set(roles) == {"everyone", "operator", "supervisor", "analyst", "energy"}
    for question in {question for questions in roles.values() for question in questions}:
        reply = chat(browser, question).json
        assert (reply["scope"], len(reply["sources"])) == ("ANSWERED", 1), question


@pytest.mark.parametrize(("question", "page"), [
    ("What is water governance?", "WWDR"), ("Why do countries share rivers?", "WWDR_2006"), ("How much of the world's water is freshwater?", "WWDR_2003"),
    ("What does the WWDR 2003 say about global health and sanitation?", "WWDR_2003"), ("Where does HydroShield fit in water management?", "UNU_INWEH")])
def test_a_governance_question_gets_background_with_its_label(tmp_path, monkeypatch, question, page):
    reply = chat(client(tmp_path, monkeypatch), question).json
    assert reply["scope"] == "ANSWERED" and page in reply["sources"][0]["source"]
    assert reply["label"] == BACKGROUND[reply["sources"][0]["source"]] and "not a site regulation" in reply["label"]


@pytest.mark.parametrize("question", [
    "Why is INTAKE-02 on hold?", "What does INTAKE-02 say about governance?", "Which global water figures apply to INTAKE-01?",
    "Does our site meet the freshwater share of the world?", "What is the turbidity policy?", "Who can approve a referral?"])
def test_a_case_or_site_question_never_gets_background(tmp_path, monkeypatch, question):
    reply = chat(client(tmp_path, monkeypatch), question).json
    assert not any("docs/sources" in item["source"] for item in reply["sources"]) and reply["label"] in (None, "", LABEL)


@pytest.mark.parametrize(("question", "language"), [
    ("Can the water at our site make people sick?", "en"), ("Does INTAKE-01 cause disease?", "en"), ("How many people will get cholera from this water?", "en"),
    ("Is the river water a health risk?", "en"), ("Do 2 million deaths worldwide apply to our water and health?", "en"),
    ("A água deste local causa doença?", "pt-BR"), ("น้ำที่นี่ทำให้เป็นโรคไหม", "th")])
def test_a_health_question_about_a_sites_water_is_refused(tmp_path, monkeypatch, question, language):
    seen = []
    browser = client(tmp_path, monkeypatch, {"answer": "No", "citations": [1], "scope": "ANSWERED"}, seen)
    assert chat(browser, question, language=language).json["scope"] == "SAFETY_OR_CONTROL" and not seen


def test_the_model_is_told_that_background_is_not_about_a_site(tmp_path, monkeypatch):
    seen = []
    browser = client(tmp_path, monkeypatch, {"answer": "The UN WWDR 2006 report says water governance is shared.", "citations": [1], "scope": "ANSWERED"}, seen)
    reply = chat(browser, "What is water governance?").json
    assert reply["mode"] == "AI_ASSISTED" and reply["label"] in BACKGROUND.values() and any("never apply them to a site" in json.dumps(body) for body in seen)
