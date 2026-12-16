"""Tie every claim in an AI answer to a fact or a scenario section, and drop the ones that do not hold up."""

from __future__ import annotations

import re

from .knowledge import words

VERDICT = re.compile(r"\b(un)?safe(ly)?\b|\b(potable|drinkable|harmless|harmful|toxic)\b|\b(can|may|could) (be )?(drink|drunk|consume)", re.I)
CONTROL = re.compile(
    r"\b(open|close|start|stop|shut|turn (on|off))\b.{0,30}\b(valve|pump|intake)s?\b|\bdos(e|ing)\b"
    r"|\b(release|clear|lift|remove|bypass|skip|ignore|override)\b.{0,30}\b(hold|review|approval|rule)s?\b", re.I)
NUMBER = re.compile(r"\d+(?:[.:,]\d+)*")
CASE = re.compile(r"\b[A-Z]{2,}-\d+\b")
# Words for a calculated figure. Code does the arithmetic, so a claim may use one only if its source does.
STATISTIC = re.compile(
    r"\b(average|mean|median|total|sum|ratio|percent(age)?|rate|trend|probability|likelihood|confidence|double[ds]?|"
    r"tripled?|twice|half|quarter|third|increase[ds]?|decrease[ds]?|rose|fell|most|majority)\b|%", re.I)
MAX_REASONS, MAX_CLAIM, MIN_OVERLAP = 3, 240, 0.5


def grounded(text: str, evidence: str) -> bool:
    """Every case name and number must be in the evidence, with no verdict on water safety."""
    plain = re.sub(r"\b[A-Za-z]{2,}-\d+\b", " ", text)
    return (not VERDICT.search(text) and set(CASE.findall(text.upper())) <= set(CASE.findall(evidence.upper()))
            and set(NUMBER.findall(plain)) <= set(NUMBER.findall(evidence)))


def check(reasons: list[dict], facts: dict[str, str], passages: dict[str, dict]) -> tuple[list[dict], int]:
    """Return the claims that their own sources support, and how many were dropped."""
    sources = {**facts, **{name: f"{item['heading']} {item['text']}" for name, item in passages.items()}}
    kept = []
    for reason in reasons:
        claim, cites = " ".join(reason["claim"].split()), list(dict.fromkeys(reason["cites"]))
        if len(claim) > MAX_CLAIM or CONTROL.search(claim) or not set(cites) <= sources.keys():
            continue
        evidence = " ".join(sources[name] for name in cites)
        if not {word.group().lower() for word in STATISTIC.finditer(claim)} <= {word.group().lower() for word in STATISTIC.finditer(evidence)}:
            continue
        used, known = set(words(claim)), set(words(evidence))
        if used and len(used & known) / len(used) >= MIN_OVERLAP and grounded(claim, evidence):
            kept.append({"claim": claim, "cites": cites})
    kept = kept[:MAX_REASONS]
    return kept, len(reasons) - len(kept)
