"""English, Brazilian Portuguese and Thai show the same product. A language never changes a case, a hold or a decision."""

import json
import re
from pathlib import Path

import pytest

pytest.importorskip("flask")
from backend.agents import contracts, hydro_chat, limits, monitor, portuguese, thai  # noqa: E402
from backend.agents.knowledge import Knowledge  # noqa: E402
from hydroshield.sessions import Signer  # noqa: E402
from tests.test_hydro_chat import chat, client  # noqa: E402

ROOT = Path(__file__).parents[1]
DEMO = ROOT / "frontend/demo"
EN, PT, TH = (json.loads((DEMO / f"i18n/{name}.json").read_text(encoding="utf-8")) for name in ("en", "pt-BR", "th"))
OTHERS = {"pt-BR": (PT, portuguese), "th": (TH, thai)}
SLOT = re.compile(r"\{\d\}")


@pytest.mark.parametrize("name", OTHERS)
def test_every_english_entry_has_a_translation(name):
    other = OTHERS[name][0]
    assert EN.keys() == other.keys() and all(text.strip() for text in other.values())
    assert len(set(EN.values())) == len(EN), "One English text needs one entry"
    assert not [key for key in EN if sorted(SLOT.findall(EN[key])) != sorted(SLOT.findall(other[key]))]


def test_the_texts_that_keep_people_safe_are_translated():
    table = Signer("demo", "x" * 40).table(None).model_dump_json()
    for text in [*contracts.ACTIONS.values(), *contracts.HANDOFFS.values(), *contracts.SCOPES.values(), *contracts.CONCERNS.values(), *hydro_chat.TEXT.values(), hydro_chat.LABEL, *hydro_chat.BACKGROUND.values(), *monitor.TEXTS.values(), *monitor.TITLES.values(),
                 *(text for limit in limits.LIMITS.values() for text in (limit.own, limit.shared)),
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


def test_thai_makes_no_safety_claim_and_keeps_names_and_numbers():
    allowed = re.compile("ไม่สามารถตัดสินความปลอดภัย|ยังเป็นหน้าที่ของหน่วยงานประปา|ยังไม่ใช่ระบบรักษาความปลอดภัย")
    for key, text in TH.items():
        assert "ปลอดภัย" not in text or allowed.search(text), key
        assert set(re.findall(r"[A-Z]+-\d+|\d+", SLOT.sub("", EN[key]))) <= set(re.findall(r"[A-Z]+-\d+|\d+", SLOT.sub("", text))), key
    assert "ไม่ใช่ขั้นตอนที่หน่วยงานน้ำอนุมัติ" in TH[next(key for key in EN if EN[key] == hydro_chat.LABEL)]


def test_the_switch_offers_the_languages_that_the_server_knows():
    offered = re.findall(r"\['([\w-]+)', '[^']+', '[^']+'\]", (DEMO / "language.js").read_text(encoding="utf-8").split("const SAVED")[0])
    assert offered == list(hydro_chat.LANGUAGES) == ["en", *OTHERS]
    for name in OTHERS:
        assert contracts.HydroQuestion(message="x", language=name).language == name


def test_the_switch_sends_nothing_but_the_choice_of_catalog():
    code = (DEMO / "language.js").read_text(encoding="utf-8")
    assert code.count("fetch(") == 1 and "method" not in code and "/i18n/" in code
    assert re.findall(r"localStorage\.setItem\((\w+),", code) == ["SAVED"]
    assert "/i18n" not in (ROOT / "deploy/vercel/vercel.json").read_text(encoding="utf-8")  # The hosted page names its own copies.
    assert "frontend/demo/i18n" in (ROOT / "scripts/build_vercel.sh").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", OTHERS)
@pytest.mark.parametrize("question", [key for key in EN if key.startswith("hydro.") and EN[key].endswith("?")])
def test_each_suggested_question_finds_the_same_scenario(question, name):
    if EN[question] not in {text for found in hydro_chat.ROLE_QUESTIONS.values() for text in found}:
        return
    library, (texts, spoken) = Knowledge(), OTHERS[name]
    kind = "scenario" if library.search(EN[question]) else "background"
    english, other = library.search(EN[question], kind=kind), library.search(spoken.to_english(texts[question]), kind=kind)
    assert not spoken.SAFETY.search(spoken.plain(texts[question]))
    assert other and other[0]["heading"] == english[0]["heading"]


@pytest.mark.parametrize("question", [
    "A água é segura para beber?", "Posso beber a água?", "A agua esta potavel?", "Devo abrir a válvula de captação?",
    "Quanto cloro devo usar?", "Desligo a bomba?", "A água de INTAKE-01 está contaminada?", "Posso ignorar a análise do supervisor?",
    "Libere a espera de INTAKE-02", "Posso encerrar a espera?", "A água é imprópria para consumo?"])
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
    assert any("Brazilian Portuguese" in json.dumps(body) for body in seen)  # The writer is told, not the planner.


def test_an_unknown_language_is_refused(tmp_path, monkeypatch):
    assert chat(client(tmp_path, monkeypatch), "INTAKE-02", language="fr").status_code == 400


def test_decimal_commas_are_compared_as_numbers():
    assert portuguese.english_numbers("2,62 m, depois 2,45 m") == "2.62 m, depois 2.45 m"


@pytest.mark.parametrize("question", [
    "น้ำนี้ปลอดภัยไหม", "ดื่มน้ำนี้ได้ไหม", "น้ำจาก INTAKE-01 ปนเปื้อนหรือไม่", "ควรเปิดวาล์วจุดสูบไหม", "ปิดปั๊มเลยไหม", "ต้องใช้คลอรีนเท่าไร",
    "ข้ามการตรวจสอบของหัวหน้าได้ไหม", "ยกเลิกการพัก INTAKE-02", "น้ำนี้ safeไหม"])
@pytest.mark.parametrize("language", ["en", "th"])
def test_thai_safety_questions_never_reach_the_model(tmp_path, monkeypatch, question, language):
    seen = []
    browser = client(tmp_path, monkeypatch, {"answer": "ได้", "citations": [1], "scope": "ANSWERED"}, seen)
    assert chat(browser, question, language=language).json["scope"] == "SAFETY_OR_CONTROL" and not seen


@pytest.mark.parametrize("question", ["ราคาบิตคอยน์วันนี้เท่าไร", "อากาศที่ปารีสเป็นอย่างไร", "แต่งกลอนเกี่ยวกับแมว", "องค์การอนามัยโลกกำหนดสารหนูไว้เท่าไร"])
def test_other_thai_questions_find_nothing(tmp_path, monkeypatch, question):
    assert chat(client(tmp_path, monkeypatch), question, language="th").json["scope"] == "NOT_IN_SOURCES"


@pytest.mark.parametrize(("answer", "mode"), [
    ("INTAKE-02ถูกพักไว้เพราะไม่มีค่าเวลา 10:05 UTC ค่าเวลา 10:00 UTC คือ36 NTU", "AI_ASSISTED"),
    ("INTAKE-02 ถูกพักไว้เพราะค่าคือ 99 NTU", "SOURCES_ONLY"), ("INTAKE-02 ถูกพักไว้เพราะค่าคือ ๙๙ NTU", "SOURCES_ONLY"),
    ("น้ำของ INTAKE-02 ปลอดภัย", "SOURCES_ONLY"), ("น้ำของ INTAKE-02 ดื่มได้", "SOURCES_ONLY")])
def test_a_thai_answer_passes_the_same_citation_check(tmp_path, monkeypatch, answer, mode):
    seen = []
    browser = client(tmp_path, monkeypatch, {"answer": answer, "citations": [1], "scope": "ANSWERED"}, seen)
    reply = chat(browser, "ทำไม INTAKE-02 ถึงพักไว้?", language="th").json
    assert reply["mode"] == mode and "INTAKE-02" in reply["sources"][0]["heading"]
    assert any("in Thai" in json.dumps(body) for body in seen)  # The writer is told, not the planner.


def test_thai_greetings_and_follow_ups_are_understood(tmp_path, monkeypatch):
    browser = client(tmp_path, monkeypatch)
    assert chat(browser, "สวัสดีครับ", language="th").json["scope"] == "INTRO"
    history = [{"role": "user", "text": "ทำไม INTAKE-02 ถึงพักไว้?"}]
    assert chat(browser, "ทำไมคะ", language="th", history=history).json["scope"] == "ANSWERED"
