"""What each building block is for, what it reads and returns, and what it can never do. No two have the same job."""

from __future__ import annotations

from pydantic import Field

from .contracts import AGENTS, Contract, Text, checked


class BlockScope(Contract):
    id: Text
    name: Text
    purpose: Text
    reads: list[Text] = Field(min_length=1)
    returns: list[Text] = Field(min_length=1)
    never: list[Text] = Field(min_length=1)
    uses_ai: bool


# reads, returns, never
_LIMITS: dict[str, tuple[list[str], list[str], list[str]]] = {
    "evidence": (["Sensor readings and their quality", "The laboratory result"], ["Checked facts", "Qualified or held", "The permitted steps"],
                 ["Choose a step", "Use a reading that failed its quality check"]),
    "vision": (["The camera model's status"], ["Whether the camera model may be used"], ["Read an image for these cases", "Change a case"]),
    "satellite": (["One public satellite image"], ["Two water maps and their scores", "A hold"],
                  ["Release the hold", "Give an operational result. It is research only"]),
    "triage": (["Checked facts, through its read tools", "Permitted steps and core notes", "Scenarios and past decisions, if it asks"],
               ["One permitted step with cited facts", "A request for a second check"],
               ["Choose a step that is not permitted", "Calculate a number", "Clear a hold", "Read a decision's reviewer"]),
    "challenger": (["Checked facts, through its own read tools", "The suggested step, without triage's reasons"], ["No concern, or a reason to hold"],
                   ["Choose another step", "Clear a hold"]),
    "review": (["Every checked handoff"], ["A plan", "One review for a person", "A receipt after the person decides"],
               ["Decide for a person", "Clear a hold"]),
}


def scope_of(agent: str) -> dict:
    name, purpose, uses_ai = AGENTS[agent]
    reads, returns, never = _LIMITS[agent]
    return checked(BlockScope, {"id": agent, "name": name, "purpose": purpose, "reads": reads, "returns": returns,
                                "never": never, "uses_ai": uses_ai})


def limits(agent: str) -> str:
    """The public agent card has no field for limits, so its descriptions carry them."""
    return f"Never: {'; '.join(scope_of(agent)['never'])}."


def reads_and_returns(agent: str) -> str:
    found = scope_of(agent)
    return f"Reads: {'; '.join(found['reads'])}. Returns: {'; '.join(found['returns'])}."
