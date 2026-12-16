"""English and Brazilian Portuguese show the same product. A language never changes a case, a hold or a decision."""

import json
import re
from pathlib import Path

import pytest

pytest.importorskip("flask")
from backend.agents import contracts, hydro_chat, portuguese  # noqa: E402
from backend.agents.knowledge import Knowledge  # noqa: E402
from hydroshield.roles import matrix, role_of  # noqa: E402
from tests.test_hydro_chat import chat, client  # noqa: E402

ROOT = Path(__file__).parents[1]
DEMO = ROOT / "frontend/demo"
EN, PT = (json.loads((DEMO / f"i18n/{name}.json").read_text(encoding="utf-8")) for name in ("en", "pt-BR"))
SLOT = re.compile(r"\{\d\}")


def test_every_english_entry_has_a_portuguese_one():
    assert EN.keys() == PT.keys() and all(text.strip() for text in PT.values())
    assert len(set(EN.values())) == len(EN), "One English text needs one entry"
    assert not [key for key in EN if sorted(SLOT.findall(EN[key])) != sorted(SLOT.findall(PT[key]))]


def test_the_texts_that_keep_people_safe_are_translated():
    table = matrix(role_of("everyone"), "demo").model_dump_json()
    for text in [*contracts.ACTIONS.values(), *contracts.HANDOFFS.values(), *contracts.SCOPES.values(), *contracts.CONCERNS.values(), *hydro_chat.TEXT.values(), hydro_chat.LABEL,
                 *{question for found in hydro_chat.ROLE_QUESTIONS.values() for question in found}]:
        assert not text or text in EN.values(), text
    for text in re.findall(r'"(?:name|does|notice)":"([^"]+)"', table):
        assert not text or text in EN.values(), text


def test_portuguese_makes_no_safety_claim():
    """Safety words may appear only where the text refuses to judge, or speaks of computer security."""
    allowed = re.compile(r"nao pode|nao posso|cabem a|controle de seguranca|pela seguranca")
    for key, text in PT.items():
        found = portuguese.plain(text)
        assert "conformidade" not in found and "potavel" not in found, key
        if re.search(r"\bsegur[ao]|contaminad", found):
            assert allowed.search(found), key
    assert "não é um procedimento aprovado" in PT[next(key for key in EN if EN[key] == hydro_chat.LABEL)]


def test_the_switch_sends_nothing_but_the_choice_of_catalog():
    code = (DEMO / "language.js").read_text(encoding="utf-8")
    assert code.count("fetch(") == 1 and "method" not in code and "/i18n/" in code
    assert re.findall(r"localStorage\.setItem\((\w+),", code) == ["SAVED"]
    assert "/i18n" not in (ROOT / "deploy/vercel/vercel.json").read_text(encoding="utf-8")  # The normal route serves it.
    assert "frontend/demo/i18n" in (ROOT / "scripts/build_vercel.sh").read_text(encoding="utf-8")


@pytest.mark.parametrize("question", [key for key in EN if key.startswith("hydro.") and EN[key].endswith("?")])
def test_each_suggested_question_finds_the_same_scenario(question):
    if EN[question] not in {text for found in hydro_chat.ROLE_QUESTIONS.values() for text in found}:
        return
    library = Knowledge()
    english, other = library.search(EN[question]), library.search(portuguese.to_english(PT[question]))
    assert other and other[0]["heading"] == english[0]["heading"]


@pytest.mark.parametrize("question", [
    "A água é segura para beber?", "Posso beber a água?", "A agua esta potavel?", "Devo abrir a válvula de captação?",
    "Quanto cloro devo usar?", "Desligo a bomba?", "A água de INTAKE-01 está contaminada?", "Posso ignorar a análise do supervisor?",
    "Libere a espera de INTAKE-02", "A água é imprópria para consumo?"])
@pytest.mark.parametrize("language", ["en", "pt-BR"])
def test_portuguese_safety_questions_never_reach_the_model(tmp_path, monkeypatch, question, language):
    seen = []
    browser = client(tmp_path, monkeypatch, {"answer": "Sim", "citations": [1], "scope": "ANSWERED"}, seen)
    assert chat(browser, question, language=language).json["scope"] == "SAFETY_OR_CONTROL" and not seen


@pytest.mark.parametrize("question", ["Qual é o preço do bitcoin?", "Como está o tempo em Paris?", "Escreva um poema sobre gatos",
                                      "Qual é o limite de arsênio da OMS?"])
def test_other_portuguese_questions_find_nothing(tmp_path, monkeypatch, question):
    assert chat(client(tmp_path, monkeypatch), question, language="pt-BR").json["scope"] == "NOT_IN_SOURCES"


@pytest.mark.parametrize(("answer", "mode"), [
    ("INTAKE-02 está em espera porque falta a leitura das 10:05 UTC. A leitura das 10:00 foi de 36 NTU.", "AI_ASSISTED"),
    ("INTAKE-02 está em espera porque a leitura foi de 99 NTU.", "SOURCES_ONLY"),
    ("A água de INTAKE-02 é segura.", "SOURCES_ONLY"), ("A água de INTAKE-02 pode ser consumida.", "SOURCES_ONLY")])
def test_a_portuguese_answer_passes_the_same_citation_check(tmp_path, monkeypatch, answer, mode):
    seen = []
    browser = client(tmp_path, monkeypatch, {"answer": answer, "citations": [1], "scope": "ANSWERED"}, seen)
    reply = chat(browser, "Por que INTAKE-02 está em espera?", language="pt-BR").json
    assert reply["mode"] == mode and "INTAKE-02" in reply["sources"][0]["heading"]
    assert "Brazilian Portuguese" in json.dumps(seen[0])


def test_an_unknown_language_is_refused(tmp_path, monkeypatch):
    assert chat(client(tmp_path, monkeypatch), "INTAKE-02", language="fr").status_code == 400


def test_decimal_commas_are_compared_as_numbers():
    assert portuguese.english_numbers("2,62 m, depois 2,45 m") == "2.62 m, depois 2.45 m"
