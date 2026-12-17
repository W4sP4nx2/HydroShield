"""The last check before a person sees a case. Plain code repeats the limits that the steps before it already follow.

It can add a hold and never clear one, and it never changes the suggested step. The limits on a request, such as the caller's role, stay
where the request comes in. OUTSIDE lists them, so one card shows them all.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from . import citations
from .contracts import Contract, Text
from .limits import LIMITS

CheckName = Literal["RULE_HOLD", "PERMITTED_STEP", "CITED_FACTS", "CLAIM_LIMITS", "TOKEN_CAP"]
INSIDE: dict[str, str] = {
    "RULE_HOLD": "No hold from the rule or the second check was lost.",
    "PERMITTED_STEP": "The suggested step is permitted for this case.",
    "CITED_FACTS": "Every cited fact belongs to this case.",
    "CLAIM_LIMITS": "No claim gives a verdict on drinking water or an order to equipment, or lacks a source.",
    "TOKEN_CAP": "The AI stayed within its token limit."}
OUTSIDE = [
    "Every request: the service checks the role before it records a decision.",
    "Every message: a field that its type does not list is refused.",
    f"Every visitor: at most {LIMITS['ai'].visitor} AI requests an hour and {LIMITS['decision'].visitor} decisions a minute."]


class LimitCheck(Contract):
    name: CheckName
    outcome: Literal["PASSED", "BLOCKED", "NOT_NEEDED"]


class GuardrailCheck(Contract):
    """Which limits held. `adds_hold` is the only thing that the next step acts on."""

    checks: list[LimitCheck] = Field(min_length=len(INSIDE), max_length=len(INSIDE))
    adds_hold: bool

    @model_validator(mode="after")
    def limits(self):
        if [item.name for item in self.checks] != list(INSIDE):
            raise ValueError("Every limit is checked, in order.")
        # The token limit stops the next AI call. It says nothing about the case.
        if self.adds_hold != any(item.outcome == "BLOCKED" and item.name != "TOKEN_CAP" for item in self.checks):
            raise ValueError("A blocked limit sets a hold, and nothing else does.")
        return self


def check(packet: dict, choice: dict | None, concern: dict | None, held: bool, reasons: list[dict], passages: dict[str, dict],
          tokens: int, cap: int) -> dict:
    must_hold = packet["state"] == "HELD" or bool(concern and concern["code"] != "NONE")
    found = {
        "RULE_HOLD": held or not must_hold,
        "PERMITTED_STEP": (choice["action"] if choice else packet["default_action"]) in packet["allowed_actions"],
        "CITED_FACTS": set(choice["cited_fact_ids"]) <= packet["facts"].keys() if choice else None,
        "CLAIM_LIMITS": citations.check(reasons, packet["facts"], passages)[1] == 0 if choice else None,
        "TOKEN_CAP": tokens <= cap if tokens else None}
    outcome = {True: "PASSED", False: "BLOCKED", None: "NOT_NEEDED"}
    return {"checks": [{"name": name, "outcome": outcome[value]} for name, value in found.items()],
            "adds_hold": any(value is False for name, value in found.items() if name != "TOKEN_CAP")}
