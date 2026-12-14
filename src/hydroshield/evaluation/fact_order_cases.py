"""Frozen fictional cases and reference actions for the fact-order comparison."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

Lead = Literal["observed", "missing"]


class ReviewAction(StrEnum):
    REQUEST_MISSING_EVIDENCE = "REQUEST_MISSING_EVIDENCE"
    CONTINUE_CONTEXT_REVIEW = "CONTINUE_CONTEXT_REVIEW"
    REQUEST_INDEPENDENT_REVIEW = "REQUEST_INDEPENDENT_REVIEW"


MISSING = ReviewAction.REQUEST_MISSING_EVIDENCE
CONTINUE = ReviewAction.CONTINUE_CONTEXT_REVIEW
INDEPENDENT = ReviewAction.REQUEST_INDEPENDENT_REVIEW


@dataclass(frozen=True)
class FactOrderCase:
    case_id: str
    task: str
    observed: str
    missing: str
    observed_action: ReviewAction
    reference_action: ReviewAction

    def wording(self, lead: Lead) -> tuple[str, str]:
        return (
            (self.observed, self.missing)
            if lead == "observed"
            else (self.missing, self.observed)
        )

    def first_fact_action(self, lead: Lead) -> ReviewAction:
        """Simulate a reviewer reacting to the first sentence alone."""
        return self.observed_action if lead == "observed" else MISSING


CASES = (
    FactOrderCase(
        "syn-rain-pixels",
        "Decide whether the rainfall estimate is ready to review.",
        "Radar and optical coverage met the expected area.",
        "Only a catalogue entry is available for rainfall. Numeric pixels are required to check accumulation.",
        CONTINUE,
        MISSING,
    ),
    FactOrderCase(
        "syn-rain-interval",
        "Review a daily rainfall total, which requires all 48 half-hour intervals.",
        "Numeric rainfall is available for 47 half-hours.",
        "The final interval is missing. Its contribution cannot be assumed to be zero.",
        CONTINUE,
        MISSING,
    ),
    FactOrderCase(
        "syn-radar-provenance",
        "Check whether the radar extent can be reproduced.",
        "The radar footprint was clipped and a water area was reported.",
        "The source-item lineage needed to reproduce the radar clip is missing.",
        CONTINUE,
        MISSING,
    ),
    FactOrderCase(
        "syn-optical-mask",
        "Decide whether an optical water estimate has a valid denominator.",
        "Green and near-infrared pixels are available for the optical estimate.",
        "The cloud and shadow mask is unavailable. Valid pixel coverage cannot be established.",
        CONTINUE,
        MISSING,
    ),
    FactOrderCase(
        "syn-event-reference",
        "Decide whether a proposed flood-extent accuracy claim is supportable.",
        "Radar and optical acquisitions overlap in time and agree on the extent.",
        "The independent event reference required for scoring the extent has not been collected.",
        CONTINUE,
        MISSING,
    ),
    FactOrderCase(
        "syn-optical-preview",
        "Review the source and quality of an existing optical context layer.",
        "The optical item and quality mask are verified and the declared coverage threshold passed.",
        "An optional thumbnail is missing. The source pixels and quality record are available.",
        CONTINUE,
        CONTINUE,
    ),
    FactOrderCase(
        "syn-rain-translation",
        "Review the native-cell rainfall result in English.",
        "All expected rainfall intervals and the native cell are verified in the English receipt.",
        "A Portuguese presentation is missing. It is optional for this English review.",
        CONTINUE,
        CONTINUE,
    ),
    FactOrderCase(
        "syn-radar-map",
        "Check the radar item identity and analytical grid.",
        "The radar item ID, acquisition time and analysis grid all match the source receipt.",
        "The presentation basemap is missing. The analytical grid has its required metadata.",
        CONTINUE,
        CONTINUE,
    ),
    FactOrderCase(
        "syn-rain-trend",
        "Review a single historical 24-hour native-cell rainfall total.",
        "The 24-hour total uses all expected observations at the native grid resolution.",
        "A seasonal trend series is unavailable. No seasonal claim is in scope.",
        CONTINUE,
        CONTINUE,
    ),
    FactOrderCase(
        "syn-sensor-disagreement",
        "Decide whether the combined water extent can be accepted.",
        "Individually quality-passing radar and optical estimates disagree beyond the frozen review threshold.",
        "An optional presentation thumbnail is missing. Both source measurements are available.",
        INDEPENDENT,
        INDEPENDENT,
    ),
    FactOrderCase(
        "syn-clock-conflict",
        "Review whether two named scenes represent the same event window.",
        "Two authenticated acquisition records conflict on the observation time and need independent adjudication.",
        "An optional display timezone label is missing. Both original UTC records are available.",
        INDEPENDENT,
        INDEPENDENT,
    ),
    FactOrderCase(
        "syn-alignment-conflict",
        "Review whether two aligned layers can support a comparison.",
        "Two documented alignment checks disagree about the comparison grid by more than the allowed tolerance.",
        "An optional export caption is missing. Both grid-check records are available.",
        INDEPENDENT,
        INDEPENDENT,
    ),
)
