"""One view of a case for the person on duty: the reading, the rule, and what a person did. The types only."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from hydroshield.roles import RoleId

from .contracts import CONTRACTS, CaseId, Contract, Decision, Digest, Receipt, ReviewId, Text
from .run_contracts import Time

DutyAction = Literal["ACKNOWLEDGE", "FORWARD", "FLAG_GAP"]
Gap = Literal["READING", "RULE", "PROCEDURE"]
GAPS: dict[str, str] = {"READING": "A reading is missing or looks wrong.", "RULE": "The rule or its limit does not fit this case.",
                        "PROCEDURE": "The procedure is missing or unclear."}


class CaseReading(Contract):
    """One reading with everything a person needs to judge it."""

    id: str = Field(pattern=r"^[A-Z]\d{1,2}$")
    measure: Text
    place: Text
    at: str = Field(min_length=10, max_length=20)  # A date, or a date and time in UTC.
    value: float | None  # None: the reading is missing.
    unit: str = Field(min_length=1, max_length=10)
    quality: Literal["VALID", "MISSING", "FAILED_CHECK", "RESEARCH_ONLY"]

    @model_validator(mode="after")
    def limits(self):
        if (self.value is None) != (self.quality == "MISSING"):
            raise ValueError("Only a missing reading has no value.")
        return self


class Findings(Contract):
    """What the evidence step read, what the fixed rule made of it, and the passage that explains the rule."""

    readings: list[CaseReading] = Field(max_length=8)
    met: bool
    outcome: Text
    passage: Text
    passage_sha256: Digest


class DutyNote(Contract):
    """The operator saw the case, or somebody flagged a gap. It decides nothing and has no field that could."""

    action: Literal["ACKNOWLEDGE", "FLAG_GAP"]
    gap: Gap | None
    role: RoleId
    reviewer: str = Field(min_length=1, max_length=40)
    at: Time

    @model_validator(mode="after")
    def limits(self):
        if (self.gap is not None) != (self.action == "FLAG_GAP"):
            raise ValueError("A gap needs its kind, and an acknowledgement has none.")
        return self


class DutyRequest(Contract):
    review_id: ReviewId
    action: Literal["ACKNOWLEDGE", "FLAG_GAP"]
    gap: Gap | None = None
    reviewer: str = Field(min_length=1, max_length=40, pattern=r"^[\w .-]+$")

    @model_validator(mode="after")
    def limits(self):
        if (self.gap is not None) != (self.action == "FLAG_GAP"):
            raise ValueError("A gap needs its kind, and an acknowledgement has none.")
        return self


class DutyReply(Contract):
    note: DutyNote
    receipt: Receipt | None  # Only when a supervisor flags a gap. That also rejects the suggested step.


class Choice(Contract):
    """One thing a person can do, who may do it, and when it was done."""

    action: DutyAction
    roles: list[RoleId] = Field(min_length=1)
    open: bool
    done_at: Time | None


class Passage(Contract):
    heading: Text
    text: str | None  # None when the passage has changed since the run.
    cited_by: Literal["RULE", "AI"]


class CaseView(Contract):
    """Reading, rule and human decision, each with one line. Worked out from the recorded messages of a run."""

    readings: list[CaseReading]
    reading: Text
    rule: Text
    person: Text
    met: bool | None  # None for runs from before this view existed.
    passages: list[Passage]
    choices: list[Choice] = Field(min_length=3, max_length=3)
    decision: Decision | None


class CaseNow(Contract):
    """One case as it stands: its newest review, or only what the fixed rule says when nobody has started a review yet."""

    case_id: CaseId
    run_id: ReviewId | None
    view: CaseView


CONTRACTS.update({
    "case-now": (CaseNow, "Record log", "Flood and Water pages", "Without a review, no choice is open."),
    "duty-request": (DutyRequest, "Operator or supervisor", "Review coordinator", "Acknowledge, or flag a gap with its kind."),
    "duty-note": (DutyNote, "Operator or supervisor", "Review coordinator", "It decides nothing."),
    "duty-reply": (DutyReply, "Review coordinator", "Agentic actions page", "A receipt only when a supervisor flags a gap."),
    "case-view": (CaseView, "Record log", "Agentic actions page", "Exactly three choices: acknowledge, forward, flag a gap."),
})
