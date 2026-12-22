"""What each agent is told to do, read from the code that runs: its scope, its real prompt, its tools and its permitted steps."""

from __future__ import annotations

from typing import Literal

from flask import Flask, Response, jsonify
from pydantic import Field

from . import research, tool_agents
from .contracts import ACTIONS, AGENTS, CONTRACTS, Action, Contract, Text, checked
from .http_input import RequestError
from .scopes import scope_of
from .guardrail import INSIDE, OUTSIDE
from .team_contracts import ASKS, DUTIES, EDGES, TITLES, Member, MessageKind, Settles

AgentName = Literal["plan", "evidence", "vision", "satellite", "brief", "research", "triage", "challenger", "citations", "guardrail", "review", "monitor"]
# The steps that have no agent card, because no other program may call them: job, reads, never.
STEPS: dict[str, tuple[str, list[str], list[str]]] = {
    "plan": ("Gives each agent its task and sets how much AI the case needs. Fixed code, no AI.", ["The case ID", "The permitted steps"],
             ["Choose the suggested step"]),
    "brief": ("Joins the results into one set of checked facts.", ["Checked facts", "The camera model's status"], ["Change a fact"]),
    "research": ("An orchestrator gives each specialist a search. Each specialist searches its own sources, judges what it found, and may search once more.",
                 ["The checked facts", "The question, if there is one", "The scenarios and the UN background pages"],
                 ["Propose a step", "Write a fact", "Look outside its own sources"]),
    "citations": ("Drops any claim its sources do not support.", ["The claims and their sources"], ["Add or rewrite a claim"]),
    "guardrail": ("Repeats the limits before a person sees the case. A blocked limit adds a hold.", ["The facts, the suggested step and its claims", "The hold"],
                  ["Change the suggested step"]),
    "monitor": ("Tells people about late or missing handovers. It can only read.", ["Handoffs, decisions and receipts"], ["Change a record"]),
}
ALWAYS = ["Decide for a person", "Clear a hold"]
PROMPTS = {"research": "\n\n".join([research.ASSIGN, *(
    research.JUDGE.format(title=item.title, covers=item.covers) for item in (research.SPECIALISTS[part] for part in research.FILES))]),
    "triage": tool_agents.GUARD + tool_agents.TRIAGE, "challenger": tool_agents.GUARD + tool_agents.CHALLENGER}
FINAL = {"triage": tool_agents.propose_action, "challenger": tool_agents.raise_concern}


class AgentTool(Contract):
    name: Text
    does: Text


class AgentInstructions(Contract):
    """The instructions of one agent. The service builds them from the running code, so they can't differ from it."""

    name: AgentName
    title: Text
    job_title: Text  # On the support desk.
    settled_by: Settles  # AI only suggests. Rules set holds. A person decides.
    job: Text
    uses_ai: bool
    prompt: str | None = Field(max_length=4000)  # The exact system prompt, in English. None: this agent is plain code.
    tools: list[AgentTool]
    may_propose: list[Action]  # For each case, the rules permit only some of these.
    must_cite: Text | None
    reads: list[Text]
    limits: list[Text]  # Only for the guardrail: what it checks, then what is checked where the request comes in.
    hands_to: list[Member] = Field(min_length=1)
    replies_with: list[MessageKind] = Field(min_length=1)
    never: list[Text] = Field(min_length=2)
    agent_card: str | None = Field(pattern=r"^/agents/[a-z]+/\.well-known/agent-card\.json$")


def instructions(name: str) -> dict:
    if name in STEPS:
        job, reads, never = STEPS[name]
        uses_ai = name in PROMPTS
    else:
        scope = scope_of(name)
        job, reads, never, uses_ai = (scope[part] for part in ("purpose", "reads", "never", "uses_ai"))
    reading = dict.fromkeys(work for group in tool_agents.READS.values() for work in group
                            if name != "triage" or work not in (tool_agents.search_scenarios, tool_agents.search_background)) if name in FINAL else ()
    tools = [{"name": work.__name__, "does": work.__doc__} for work in (*reading, *([FINAL[name]] if name in FINAL else []))]
    replies = {"plan": ["CasePlan"], "monitor": ["MonitorNote"]}.get(name) or [ASKS[name][1]]
    return checked(AgentInstructions, {
        "name": name, "title": TITLES[name], "job_title": DUTIES[name][0], "settled_by": DUTIES[name][2], "job": job, "uses_ai": uses_ai, "prompt": PROMPTS.get(name), "tools": tools,
        "may_propose": list(ACTIONS) if name == "triage" else [],
        "must_cite": "Only facts that a tool returned in this run." if name in FINAL else None, "reads": reads,
        "limits": [*INSIDE.values(), *OUTSIDE] if name == "guardrail" else [], "hands_to": list(EDGES[name]),
        "replies_with": replies, "never": list(dict.fromkeys([*never, *ALWAYS])),
        "agent_card": f"/agents/{name}/.well-known/agent-card.json" if name in AGENTS else None})


def register(app: Flask) -> None:
    @app.get("/agents/<name>/instructions")
    def agent_instructions(name: str) -> Response:
        if name not in STEPS and name not in AGENTS:
            raise RequestError(404, "Unknown agent.")
        return jsonify(instructions(name))


CONTRACTS["agent-instructions"] = (AgentInstructions, "Agent service", "A person", "Built from the running code. No agent can clear a hold.")
