"""Load the synthetic eval cases and turn each one into a case that the real intake rule evaluates."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from backend.agents.contracts import Action, CaseId, CaseState, Contract, Effort, FactId, Text
from backend.intake_rehearsal import ReferenceEvent, evaluate_event, reading
from hydroshield.research_runs import receipt_digest

CASES = Path(__file__).resolve().parents[2] / "configs/evals/agent_review_cases.json"
LIMIT = 30


class EvalReading(Contract):
    minute: int = Field(ge=0, le=59)
    value: float = Field(ge=0)
    quality: Literal["valid", "suspect"] = "valid"


class Expected(Contract):
    """The outcome to reach. The path to it is not scored."""

    state: CaseState
    hold: bool
    actions: list[Action] = Field(min_length=1)
    effort: Effort  # The least effort when an AI key is present.
    facts: list[FactId] = Field(min_length=1)  # At least one of these should be cited.


class EvalCase(Contract):
    id: CaseId
    title: Text
    based_on: Text
    data_class: Literal["SYNTHETIC", "PUBLIC_RESEARCH"]
    hour: int | None = Field(default=None, ge=0, le=23)
    readings: list[EvalReading] = []
    lab: float | None = Field(default=None, ge=0)
    scene: Literal["SAT-01", "SAT-02", "FLOOD-01", "WATER-01"] | None = None
    question: str = Field(default="", max_length=300)
    expected: Expected

    @model_validator(mode="after")
    def one_kind(self):
        if (self.scene is None) != (self.hour is not None and self.lab is not None):
            raise ValueError("A case is either a set of intake readings or one of the product's own cases.")
        return self


class EvalSet(Contract):
    name: str
    notice: str
    cases: list[EvalCase] = Field(min_length=1)


def load(path: Path = CASES) -> list[EvalCase]:
    return EvalSet.model_validate_json(path.read_text(encoding="utf-8")).cases


def intake_case(case: EvalCase) -> dict:
    """Run the product's own rule on these readings. The expected outcome is never an input."""
    at = [f"2026-12-06T{case.hour:02d}:{minute:02d}:00Z" for minute in (0, 5)]
    rows = tuple(
        reading(f"{case.id}-{row.minute:02d}", f"2026-12-06T{case.hour:02d}:{row.minute:02d}:00Z", row.value)
        .model_copy(update={"quality_status": row.quality}) for row in case.readings)
    found = evaluate_event(ReferenceEvent(case.id, (at[0], at[1]), at[1]), rows)
    lab = {**found["laboratory_result"], "result_value": case.lab,
           "interpretation": "ABNORMAL" if case.lab > LIMIT else "NORMAL"}
    evidence = {name: value for name, value in found.items() if name not in ("evidence_sha256", "usable_reading_ids_by_time")}
    evidence["laboratory_result"] = lab
    return {**found, "laboratory_result": lab, "evidence_sha256": receipt_digest(evidence)}


def sources(cases: list[EvalCase]) -> dict[str, dict]:
    return {case.id: intake_case(case) for case in cases if case.scene is None}
