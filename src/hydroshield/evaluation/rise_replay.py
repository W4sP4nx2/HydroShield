"""Causal review selection and separate scoring of first observed turbidity rises."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import isfinite, log1p
from statistics import median

import numpy as np
from sklearn.metrics import average_precision_score


STEP = timedelta(minutes=30)
START = datetime(2025, 1, 1, tzinfo=UTC)
STOP = datetime(2026, 1, 1, tzinfo=UTC)
METHODS = ("lora", "base", "logistic", "current", "slope")
BASELINES = ("current", "logistic")


@dataclass(frozen=True)
class Origin:
    at: datetime
    current: float
    features: tuple[float, float, float]


@dataclass(frozen=True)
class Outcome:
    # A censored window has no determinate target. A crossing uniquely names a hit.
    known: bool
    crossing: datetime | None = None


def origins(readings: dict[datetime, float], cutoff: float) -> list[Origin]:
    if not isfinite(cutoff) or cutoff <= 0:
        raise ValueError("Invalid turbidity cutoff")
    queue = []
    for at, current in sorted(readings.items()):
        if not isfinite(current) or current < 0:
            raise ValueError("Invalid raw observation")
        if current > cutoff or any(at - k * STEP not in readings for k in range(1, 5)):
            continue
        level = log1p(current)
        features = (level, level - log1p(readings[at - STEP]), level - log1p(readings[at - 4 * STEP]))
        queue.append(Origin(at, current, features))
    return queue


def observed_crossings(readings: dict[datetime, float], cutoff: float) -> set[datetime]:
    return {t for t, v in readings.items() if v > cutoff and t - STEP in readings and readings[t - STEP] <= cutoff}


def outcome(at: datetime, readings: dict, cutoff: float, minutes: int) -> Outcome:
    if minutes not in (30, 120) or readings[at] > cutoff:
        raise ValueError("Requires a valid horizon and origin at or below the cutoff")
    for k in range(1, minutes // 30 + 1):
        later = at + k * STEP
        if later not in readings:
            return Outcome(False)
        if readings[later] > cutoff:
            return Outcome(True, later)
    return Outcome(True)


def dispatch(queue: list[Origin], scores: np.ndarray, trigger: float) -> list[int]:
    """Consume the daily budget before later outcome availability is known."""
    if not np.isfinite(trigger) or scores.shape != (len(queue),) or not np.isfinite(scores).all():
        raise ValueError("Invalid score stream or trigger")
    selected = []
    last_date = None
    for index, row in enumerate(queue):
        if row.at.tzinfo != UTC or (index and row.at <= queue[index - 1].at):
            raise ValueError("Expected strictly increasing UTC origins")
        if row.at.date() != last_date and scores[index] >= trigger:
            selected.append(index)
            last_date = row.at.date()
    return selected


def _budget_summary(selected: list[int], queue: list[Origin], labels: list[Outcome],
                    possible: set[datetime]) -> tuple[dict, set[datetime]]:
    first_leads = {}
    unknown = false = repeats = 0
    for i in sorted(selected):
        y = labels[i]
        if not y.known:
            unknown += 1
        elif y.crossing is None:
            false += 1
        elif y.crossing in first_leads:
            repeats += 1
        else:
            first_leads[y.crossing] = (y.crossing - queue[i].at) // timedelta(minutes=1)
    hits = set(first_leads)
    count = len(selected)
    return {
        "reviews": count, "detected": len(hits), "missed": len(possible - hits),
        "false": false, "unknown": unknown, "repeated_hits": repeats,
        "median_first_lead_minutes": median(first_leads.values()) if hits else None,
        "positive_review_fraction_bounds": [
            (len(hits) + repeats) / count, (len(hits) + repeats + unknown) / count,
        ] if count else None,
    }, hits


def _paired(candidate: set[datetime], reference: set[datetime]) -> dict:
    blocks = np.zeros(((STOP - START).days + 6) // 7, dtype=int)
    for group, increment in ((candidate, 1), (reference, -1)):
        for instant in group:
            if not START <= instant < STOP:
                raise ValueError("Crossing falls outside the held-out year")
            blocks[(instant - START).days // 7] += increment
    draws = np.random.default_rng(42).choice(blocks, size=(2000, len(blocks)), replace=True)
    interval = np.quantile(draws.sum(axis=1), [.025, .975], method="inverted_cdf")
    return {"difference": int(blocks.sum()), "interval_95": interval.tolist()}


def additional_trial(methods: dict, differences: dict) -> bool:
    candidate = methods["lora"]
    return all(
        differences[name]["interval_95"][0] > 0
        and all(candidate[key] <= methods[name][key] for key in ("reviews", "false", "unknown"))
        and candidate["equal_budget"]["detected"] > methods[name]["equal_budget"]["detected"]
        for name in BASELINES
    )


def replay(readings: dict, cutoff: float, minutes: int, queue: list[Origin],
           scores: dict[str, np.ndarray], triggers: dict) -> dict:
    if not queue or set(scores) != set(METHODS) or set(triggers) != set(METHODS):
        raise ValueError("Missing study origins, scores or triggers")
    if queue != origins(readings, cutoff):
        raise ValueError("Selection must cover every eligible origin")
    chosen = {method: dispatch(queue, values, triggers[method]) for method, values in scores.items()}
    labels = [outcome(row.at, readings, cutoff, minutes) for row in queue]
    possible = {y.crossing for y in labels if y.crossing is not None}
    all_crossings = observed_crossings(readings, cutoff)
    known = np.array([y.known for y in labels])
    positives = np.array([y.crossing is not None for y in labels])[known]
    methods, detected = {}, {}
    size = len(queue) // 20
    for name, values in scores.items():
        summary, detected[name] = _budget_summary(chosen[name], queue, labels, possible)
        # This diagnostic may use later scores and is never used as a dispatch policy.
        matched = np.argsort(-values, kind="stable")[:size].tolist()
        equal_budget, _ = _budget_summary(matched, queue, labels, possible)
        methods[name] = {
            "trigger": triggers[name], **summary,
            "ap": float(average_precision_score(positives, values[known])) if positives.any() else None,
            "equal_budget": equal_budget,
        }
    differences = {key: _paired(detected["lora"], detected[key]) for key in BASELINES}
    return {
        "eligible_origins": len(queue), "eligible_days": len({o.at.date() for o in queue}),
        "unknown_windows": int((~known).sum()), "positive_windows": int(positives.sum()),
        "known_prevalence": float(positives.mean()) if positives.size else None,
        "observed_crossings": len(all_crossings), "eligible_crossings": len(possible),
        "unreachable_crossings": len(all_crossings - possible),
        "methods": methods, "paired_crossing_differences": differences,
        "meets_additional_trial_criteria": additional_trial(methods, differences),
        "example": {"at": queue[-1].at.isoformat(), "current_fnu": queue[-1].current,
                    "score": float(scores["lora"][-1])},
    }
