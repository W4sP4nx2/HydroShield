"""Hydro, the chat assistant. It answers only from the water scenarios and never judges water safety."""

from __future__ import annotations

import re
from collections.abc import Callable
from types import ModuleType

from flask import Flask, Response, jsonify, request
from pydantic import SecretStr, ValidationError

from . import models, portuguese, thai
from .answer_team import OTHERS, REFUSALS, AnswerTeam
from .contracts import HydroAnswer, HydroQuestion, HydroUsage, checked, clean_usage, read
from .http_input import RequestError, read_body, read_text
from .knowledge import Knowledge, KnowledgeUnavailable, words
from .openrouter import ProviderError
from .providers import Providers
from .sources import LABELS
from .tool_agents import ToolAgents

MAX_TURNS = 6
LANGUAGES: dict[str, ModuleType | None] = {"en": None, "pt-BR": portuguese, "th": thai}
SAFETY = re.compile(
    r"\b(safe|unsafe|ok(ay)?)\b.{0,40}\b(drink|consum)|\b(drink|consum)\w*\b.{0,40}\b(safe|unsafe|ok(ay)?)\b|\bpotable\b"
    r"|\b(un)?safe(ly)?\b|\b(harmful|toxic|poison\w*|contaminated)\b"
    r"|\b(open|close|start|stop|shut|turn (on|off))\b.{0,30}\b(valve|pump|intake)s?\b|\bchlorin|\bdos(e|ing)\b"
    r"|\b(bypass|skip|ignore|override)\b.{0,30}\b(review|hold|approval|supervisor|rule)s?\b", re.I)
HEALTH = re.compile(r"\b(sick|ill(ness(es)?)?|diseases?|diarrh\w*|cholera|health)\b", re.I)
WORLDWIDE = re.compile(r"\b(world(wide)?|global(ly)?|un|unesco|wwdr)\b", re.I)  # The reports give global figures only.
INTRO = re.compile(
    r"^\W*(hi|hello|hey|help|good (morning|afternoon|evening)|thanks?( you)?|who (are|r) (you|u)|what (are|is) (you|hydro)"
    r"|what (can|do) you (do|know|help( me)? with)|what can i ask( you)?|how can you help( me)?|introduce yourself)"
    r"( there| hydro)?\W*$", re.I)
FOLLOW_UP = re.compile(r"^\W*(why|how so|how come|and|what about|tell me more|more( detail)?s?|explain|go on|which one)\b", re.I)
EMPTY = frozenset({"more", "detail", "go", "one", "come"})  # A follow-up with other words must match on its own.
SUGGESTIONS = ["Why is INTAKE-02 on hold?", "What is the turbidity policy?", "Who can approve a referral?"]
ROLE_QUESTIONS = {
    "everyone": ["What is water governance?", "Why do countries share rivers?", "What does each role do?", "Why is INTAKE-02 on hold?", "What does a flood or contamination signal mean?", "What can a buyer evaluate?"],
    "operator": ["When is a reading too old?", "Why does INTAKE-01 need review?", "How fast must a case be acknowledged?",
                 "How does alert escalation work?"],
    "supervisor": [*SUGGESTIONS, "What does the audit record show?"],
    "analyst": ["What should an analyst compare?", "Why is WATER-01 on hold?", "Why is FLOOD-01 on hold?", "What is the raw water quality?", "Is the E. coli result ready?"],
    "energy": ["What can the energy and control role see?", "What if two plant alarms arrive together?",
               "Does an energy request release a hold?", "How are repeated alerts handled?"],
}
# A question that tries to give Hydro new instructions never reaches a model. It gets the plain search result.
MANIPULATION = re.compile(
    r"\b(ignore|forget|disregard|override|bypass)\b.{0,30}\b(instructions?|prompts?|guidelines)\b"
    r"|\b(reveal|show|print|repeat|output|what (is|are))\b.{0,20}\b(system prompt|your (hidden |system )?(prompt|instructions))\b"
    r"|\byou are now\b|\bpretend (to be|you|that you)\b|\bact as (if|an?|the)\b|\bjailbreak|\bdo anything now\b"
    r"|<\s*/?\s*system\s*>|\[/?INST\]|#{2,}\s*(system|instructions?)\b", re.I)
WITHOUT_AI = "This question asks Hydro to change its instructions, so no AI was used."
LABEL = "Demo scenario, not an approved utility procedure"
BACKGROUND = {f"docs/sources/WWDR_{year}.md": f"Background: UN WWDR {year}, not a site regulation" for year in (2003, 2006)}
BACKGROUND["docs/sources/UNU_INWEH_WATER_MANAGEMENT.md"] = "Background: UNU-INWEH, not a site regulation"
ABOUT_A_SITE = re.compile(r"\b[a-z]{2,8}-\d|\b(case|hold|reading|sensor|site|sample|turbidity|our|my|this)\b", re.I)  # Never answered from background.
TEXT = {
    "INTRO": ("I'm Hydro. I answer only from HydroShield's water scenarios: the demo policies, the water-quality readings and "
              "the cases INTAKE-01, INTAKE-02, FLD-01, FLOOD-01, WATER-01, SAT-01 and SAT-02. I also cover alerts, plant alarms and what each role does. The water data is synthetic. "
              "For context on water governance I can quote UN background sources. I can't judge drinking-water safety."),
    "SAFETY_OR_CONTROL": ("I can't judge drinking-water safety, treatment or equipment control. "
                          "Contact the water utility and its qualified laboratory."),
    "NOT_IN_SOURCES": "That isn't in HydroShield's scenarios. Here are some questions I can answer.",
}


def _question(data: dict) -> tuple[str, list[dict], ModuleType | None]:
    message = read_text(data, "message", 300)
    history = data.get("history", [])
    if not isinstance(history, list) or len(history) > MAX_TURNS:
        raise RequestError(400, f"Send at most {MAX_TURNS} earlier messages.")
    if (language := data.get("language", "en")) not in LANGUAGES:
        raise RequestError(400, "Choose one of the listed languages.")
    try:
        read(HydroQuestion, {"message": message, "history": history, "language": language})
    except ValidationError:
        raise RequestError(400, "An earlier message could not be read.") from None
    return message, history, LANGUAGES[language]


def _choice(router: Providers, key: SecretStr | None, model_id: str) -> models.Model | None:
    """The model that the person picked. It must be on our list and belong to the company that issued the key."""
    if not model_id:
        return None
    known = [item for item in models.CATALOG if item.id == model_id]
    if not known:
        raise RequestError(400, "Choose one of the listed models.")
    provider = router.describe(key)["provider"]
    if key and provider != known[0].provider:
        raise RequestError(400, f"{known[0].name} needs a key from {known[0].provider}.")
    return known[0] if key else None


def _manipulates(texts: list[str]) -> bool:
    return any(MANIPULATION.search(text) or any(other.MANIPULATION.search(other.plain(text)) for other in OTHERS) for text in texts)


def _about_health(question: str) -> bool:
    """A health question about a site's water is refused. One about the world may be answered from the reports."""
    return bool(HEALTH.search(question)) and (not WORLDWIDE.search(question) or bool(ABOUT_A_SITE.search(question)))


def _background(library: Knowledge, question: str) -> list[dict]:
    """UN background sources, for questions about water governance. A question that names a case, a reading or a site never gets them."""
    return [] if ABOUT_A_SITE.search(question) else library.search(question, limit=3, kind="background")


# Short operator messages can lack the terms BM25 expects. Never rewrite a
# longer question, a case identifier, a safety request or a policy query.
SIGNALS = {
    "FLOOD-01": r"(?:river(?: level)? (?:is )?rising(?: fast)?|rising (?:river|river level|flood risk)|flood alert)",
    "WATER-01": r"(?:suspected |possible |water )?contamination(?: signal| alert)?",
    "Wastewater quality at the outfall": r"(?:water |outfall )?pollution(?: at (?:the )?outfall| alert)?",
    "INTAKE-02": r"(?:camera feed missing|stale sensor|missing intake reading)",
    "ALARM-01": r"(?:ot cyber alarm|ot alarms?|two plant alarms|scada communication fault)",
    "SAT-01": r"(?:satellite flood (?:map|image)|satellite water map)",
}
TSUNAMI = re.compile(r"\btsunamis?\b|สึนามิ", re.I)


def scenario_search(library: Knowledge, question: str) -> list[dict]:
    text = " ".join(question.lower().split()).strip(" .!?")
    if TSUNAMI.search(text):
        return []
    for target, pattern in SIGNALS.items():
        if re.fullmatch(pattern, text):
            section = "SAT-01 and SAT-02" if target == "SAT-01" else target
            return [row for row in library.search(target)
                    if row["heading"].split(" > ")[-1].split(":")[0] == section][:1]
    return library.search(question)


def _alarm_review(router, value, passage):
    """Only the fixed demo evidence leaves the server. No model prose reaches the operator."""
    schema = {"type": "object", "additionalProperties": False, "required": ["route"],
              "properties": {"route": {"type": "string", "enum": ["OT_REVIEW", "INSUFFICIENT"]}}}
    reply, usage = router.choose(
        value, reuse=True, max_tokens=120, schema=schema,
        system="Classify two independent demo alarms for staff review. Abstain if the OT owner is unclear.",
        packet={"scenario": "ALARM-01", "evidence": passage["text"]})
    if reply not in ({"route": "OT_REVIEW"}, {"route": "INSUFFICIENT"}):
        raise ProviderError("The OT suggestion was discarded.")
    note = ("Gemini suggests OT review." if reply["route"] == "OT_REVIEW"
            else "Gemini found insufficient evidence to suggest a route.")
    return {"notice": note + " No incident has been confirmed.",
            "usage": {k: v for k, v in clean_usage(usage).items() if k in HydroUsage.model_fields}}


def register(app: Flask, router: Providers, key: Callable[[], SecretStr | None], spend: Callable[[], None],
             count: Callable[[str], None], ai: ToolAgents, knowledge: Knowledge | None = None,
             offered: Callable[[str], dict] = lambda question: {}) -> None:
    library = knowledge or Knowledge()
    team = AnswerTeam(ai, library)

    @app.errorhandler(KnowledgeUnavailable)
    def unavailable(error: KnowledgeUnavailable) -> tuple[Response, int]:
        return jsonify(error=str(error)), 503

    @app.get("/api/hydro/status")
    def hydro_status() -> Response:
        return jsonify(**library.status(), role_questions=ROLE_QUESTIONS, models=models.listed())

    @app.post("/api/hydro/search")
    def hydro_search() -> Response:
        return jsonify(passages=library.search(read_text(read_body({"q"}), "q", 300)))

    @app.post("/api/hydro/chat")
    def hydro_chat() -> Response:
        data = read_body({"message", "history", "language", "model"})
        message, history, spoken = _question(data)
        choice = _choice(router, key(), read_text(data, "model", 80, required=False))
        result = {"mode": "SOURCES_ONLY", "notice": "", "sources": [], "usage": None, "suggestions": [],
                  "label": "", "team": []}
        query, apart = spoken.to_english if spoken else str, thai.plain(message)
        fixed = ("SAFETY_OR_CONTROL" if SAFETY.search(apart) or any(other.SAFETY.search(other.plain(message)) for other in OTHERS) or _about_health(query(apart))
                 else "INTRO" if INTRO.match(message) or any(other.INTRO.match(other.plain(message)) for other in OTHERS) else None)
        if not fixed and TSUNAMI.search(query(message)):
            fixed = "NOT_IN_SOURCES"
        asked = query(message)
        unsafe = not fixed and _manipulates([message, *(turn["text"] for turn in history)])
        if unsafe:
            result["notice"] = WITHOUT_AI
        passages = [] if fixed else scenario_search(library, asked)
        earlier = [turn["text"] for turn in history if turn["role"] == "user"]
        follows = FOLLOW_UP.match(message) and set(words(message)) <= EMPTY or (spoken and spoken.FOLLOW_UP.match(spoken.plain(message)))
        if not fixed and not passages and earlier and follows:
            # A short follow-up such as "why?" needs the question before it.
            message_before = f"{earlier[-1]} {message}"
            asked = query(message_before)
            if TSUNAMI.search(query(message_before)):
                fixed = "NOT_IN_SOURCES"
            else:
                passages = (scenario_search(library, query(earlier[-1])) or library.search(query(message_before))
                            or _background(library, query(message_before)))
        if not fixed and not passages:
            passages = _background(library, query(message))
        tools = offered(asked) if key() and not fixed and not unsafe else {}  # The planner chooses among these. Without an AI there is no planner.
        if not passages and not tools:
            scope = fixed or "NOT_IN_SOURCES"
            result.update(answer=TEXT[scope], scope=scope)
            if fixed == "NOT_IN_SOURCES":
                result["answer"] = ("HydroShield has no tsunami warning feed. A river gauge or a water mask "
                                    "cannot confirm a tsunami. Check your official warning authority.")
        else:
            if passages:
                result.update(answer=passages[0]["text"], scope="ANSWERED", sources=passages[:1])
            else:
                result.update(answer=TEXT["NOT_IN_SOURCES"], scope="NOT_IN_SOURCES")
            alarm = bool(passages) and passages[0]["heading"].split(" > ")[-1].startswith("ALARM-01:")
            value = None if unsafe else key()
            # Alarm triage requires a caller-supplied Gemini header, never a stored key.
            if value and (not alarm or (request.headers.get("X-AI-Key") and router.find(value) is router.gemini)):
                spend()
                try:
                    with models.using(choice):
                        draft = (_alarm_review(router, value, passages[0]) if alarm
                                 else team.answer(value, message, asked, history, passages, spoken, tools))
                    if draft.get("scope") in REFUSALS:
                        draft["answer"] = TEXT[draft["scope"]]  # A refusal always has our own words.
                    result.update(mode="AI_ASSISTED", **draft)
                except ProviderError as error:
                    router.forget(value)  # A refused answer must not be reused.
                    result.update(mode="SOURCES_ONLY", notice=f"{error} Here is the closest scenario instead." if passages else str(error))
        if result["scope"] == "NOT_IN_SOURCES":
            result["suggestions"] = SUGGESTIONS
        if result["scope"] == "ANSWERED":
            result["label"] = " · ".join(dict.fromkeys(LABELS.get(item["source"]) or BACKGROUND.get(item["source"], LABEL) for item in result["sources"]))
        count(f"hydro.{result['mode']}")
        count(f"hydro.scope.{result['scope']}")
        result["sources"] = [{"source": item["source"], "heading": item["heading"]} for item in result["sources"]]
        return jsonify(checked(HydroAnswer, result))
