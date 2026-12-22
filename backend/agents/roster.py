"""The support desk team: who does what, what each one reads and writes, and who settles it. Read from the graph that runs."""

from __future__ import annotations

from typing import Literal

from flask import Flask, Response, jsonify
from pydantic import Field

from .checkpoints import KEEP_DAYS
from .contracts import CONTRACTS, Contract, Text, checked
from .flow import READS, WRITES
from .memory import BUDGETS
from .team_contracts import DUTIES, MESSAGES, Pattern, Settles

CODE = {"research": "backend/agents/research.py", "citations": "backend/agents/citations.py", "guardrail": "backend/agents/guardrail.py", "monitor": "backend/agents/monitor.py",
        "triage": "backend/agents/tool_agents.py", "challenger": "backend/agents/tool_agents.py", "receiver": "backend/agents/cards.py"}
# Not steps of the graph, so their reads are named here.
OTHERS = {"monitor": (["handoffs", "decisions", "receipts"], []), "receiver": (["HandoffRecord"], ["CardSeen"])}
ORDER: tuple[Pattern, ...] = ("SPECIALIST", "HANDOFF", "CRITIC", "GUARDRAIL", "PERSON")


class RosterEntry(Contract):
    name: Text
    job_title: Text
    pattern: Pattern
    settled_by: Settles
    reads: list[Text] = Field(min_length=1)
    writes: list[Text]
    status: Literal["BUILT", "PLANNED"]
    code: Text


class SharedState(Contract):
    """What the team shares in one run, and what stays for the next."""

    fields: int = Field(ge=1)
    core_characters: int = Field(ge=1)
    recall_characters: int = Field(ge=1)
    saved_days: int = Field(ge=1)
    status: Literal["BUILT", "PLANNED"]
    code: list[Text]


class Roster(Contract):
    team: list[RosterEntry] = Field(min_length=1)
    shared: SharedState
    message_types: list[Text] = Field(min_length=1)


def roster() -> dict:
    team = [{"name": name, "job_title": title, "pattern": pattern, "settled_by": settles,
             "reads": OTHERS[name][0] if name in OTHERS else list(READS[name].model_fields),
             "writes": OTHERS[name][1] if name in OTHERS else sorted(WRITES[name]), "status": "BUILT",
             "code": CODE.get(name, "backend/agents/flow.py")} for name, (title, pattern, settles) in DUTIES.items()]
    team.sort(key=lambda item: ORDER.index(item["pattern"]))
    every = set().union(*WRITES.values())
    return checked(Roster, {"team": team, "message_types": list(MESSAGES), "shared": {
        "fields": len(every), "core_characters": BUDGETS["core"], "recall_characters": BUDGETS["recall"], "saved_days": KEEP_DAYS, "status": "BUILT",
        "code": ["backend/agents/flow.py", "backend/agents/memory.py", "backend/agents/checkpoints.py"]}})


def register(app: Flask) -> None:
    @app.get("/api/roster")
    def show_roster() -> Response:
        return jsonify(roster())


CONTRACTS["roster"] = (Roster, "Agent service", "Agentic actions page", "Read from the running graph. AI only suggests.")
