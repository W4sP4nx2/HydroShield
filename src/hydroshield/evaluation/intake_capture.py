"""Causal participant views and outcome capture for the synthetic intake replay."""

from bisect import bisect_left
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, TypeAdapter, model_validator

from hydroshield.research_runs import receipt_digest

from . import replay_worker
from .intake_comparison import hydroshield_timing_gaps, shared_inputs
from .intake_replay import evaluate_intake
from .intake_replay_inputs import IntakeReplayInput, Reading, Record, Timestamp
from .pilot_cohort import Digest, Identifier
from .turbidity_replay import collapse_slot, replay_sensor


class Offer(Record):
    review_id: Identifier
    surfaced_at: Timestamp
    source_qualified_at: Timestamp
    supporting_readings: tuple[Reading, ...]


class CapturedAcknowledgement(Record):
    review_id: Identifier
    presented_at: Timestamp
    occurred_at: Timestamp


class Capture(Record):
    schema_version: Literal[1, 2]
    clock: Literal["synthetic_replay"]
    run_id: Identifier
    scope_sha256: Digest
    observation_end: Timestamp
    offers: tuple[Offer, ...]
    acknowledgements: tuple[CapturedAcknowledgement, ...]
    view_ticks: tuple[Timestamp, ...] | None = None
    receipt_sha256: Digest

    @model_validator(mode="after")
    def validate_view_schema(self):
        if self.schema_version == 1 and "view_ticks" in self.model_fields_set:
            raise ValueError("version 1 does not record view ticks")
        if self.schema_version == 2 and self.view_ticks is None:
            raise ValueError("version 2 requires the view tick ledger")
        return self


class Verdict(Record):
    review_id: Identifier
    requires_review: bool = Field(strict=True)
    case_id: Identifier | None

    @model_validator(mode="after")
    def validate_case_link(self):
        if not self.requires_review and self.case_id is not None:
            raise ValueError("an unnecessary review cannot link to a verified case")
        return self


@dataclass(frozen=True)
class AdjudicatedCapture:
    replay: IntakeReplayInput
    exposure: dict


TIMESTAMP = TypeAdapter(Timestamp)


class ReplayCapture:
    """Reveal events by recorded feed arrival, with no reference outcomes in the view."""

    def __init__(self, study: IntakeReplayInput, run_id: str) -> None:
        if study.data_class != "synthetic_fixture":
            raise ValueError("local replay capture supports synthetic fixtures only")
        schedule = study.schedule
        if study.observation_end < schedule.end:
            raise ValueError("observation cutoff must reach the schedule end for capture")
        self._required = study.rule.required_readings(schedule.interval_seconds)
        if self._required > (schedule.end - schedule.start) // schedule.step:
            raise ValueError("replay schedule cannot supply the required persistence window")
        self._run_id = TypeAdapter(Identifier).validate_python(run_id)
        self._scope = _scope_digest(study)
        self._study = study.model_copy(
            update={"verified_events": [], "acknowledgement_entries": [], "adjudicated_reviews": None},
            deep=True,
        )
        by_arrival: dict[datetime, list[Reading]] = defaultdict(list)
        for reading in self._study.readings:
            if reading.ingested_at is None:
                raise ValueError("every replay reading needs a recorded ingestion time")
            by_arrival[reading.ingested_at].append(reading)
        self._pending = deque(sorted(by_arrival.items()))
        self._arrived: dict[datetime, list[Reading]] = defaultdict(list)
        self._offered_windows: set[datetime] = set()
        self._offers: list[Offer] = []
        self._presented: dict[str, datetime] = {}
        self._view_ticks: list[datetime] = []
        self._acks: dict[str, CapturedAcknowledgement] = {}
        self._now = study.schedule.start
        self._sealed = False
        self._zone = ZoneInfo(study.local_timezone)
        self._days = frozenset(study.eligible_local_days)
        self._latest = None
        self._plan = None
        if replay_worker.enabled(len(study.readings) >= 128 or (schedule.end - schedule.start) // schedule.step > 4096):
            self._plan = replay_worker.arrival_plan(self._study, self._pending, self._required, self._zone, self._days)

    def _surface_reviews(self, tick: datetime) -> None:
        schedule, rule = self._study.schedule, self._study.rule
        if self._plan is not None:
            for qualified in self._plan.pop(tick, ()):
                self._offer(tick, qualified)
            return
        if tick < schedule.end and tick.astimezone(self._zone).date() not in self._days:
            return
        elapsed_slots = (tick - schedule.start) // schedule.step + 1
        end = min(schedule.end, schedule.start + elapsed_slots * schedule.step)
        if schedule.step * self._required > end - schedule.start:
            return
        replay = replay_sensor(
            {stamp: [(row.quality, row.value) for row in rows]
             for stamp, rows in self._arrived.items()},
            start=schedule.start, end=end, step=schedule.step,
            required_readings=self._required, threshold=rule.threshold,
            inclusive=rule.comparison == ">=",
        )
        for episode in replay.episodes:
            windows = {
                episode.qualified_at + index * schedule.step
                for index in range(episode.qualifying_windows)
            }
            already_offered = not self._offered_windows.isdisjoint(windows)
            self._offered_windows.update(windows)
            if already_offered:
                continue
            self._offer(tick, episode.qualified_at)

    def _offer(self, tick: datetime, qualified: datetime) -> None:
        rule, step = self._study.rule, self._study.schedule.step
        support = []
        for offset in reversed(range(self._required)):
            rows = self._arrived.get(qualified - offset * step, [])
            _, value = collapse_slot([(row.quality, row.value) for row in rows])
            if value is None or value < rule.threshold or (value == rule.threshold and rule.comparison == ">"):
                raise ValueError("Proposed replay window lacks qualifying evidence at this tick")
            support.append(rows[0])
        identity = receipt_digest({
            "run_id": self._run_id, "point_id": self._study.point_id,
            "rule_revision": rule.revision, "first_window": qualified.isoformat(),
        })
        self._offers.append(Offer(
            review_id=f"review-{identity[:24]}", surfaced_at=tick,
            source_qualified_at=qualified, supporting_readings=tuple(support),
        ))

    def advance(self, at: datetime) -> None:
        at = TIMESTAMP.validate_python(at)
        if self._sealed or not self._now <= at <= self._study.observation_end:
            raise ValueError("advance requires an open capture and a nondecreasing tick within follow-up")
        while self._pending and self._pending[0][0] <= at:
            tick, rows = self._pending.popleft()
            for row in rows:
                self._arrived[row.observed_at].append(row)
                if self._latest is None or row.observed_at > self._latest:
                    self._latest = row.observed_at
            self._surface_reviews(tick)
        self._now = at

    def view(self) -> dict:
        # Include arrivals at schedule start even when this is the first view.
        if not self._sealed:
            self.advance(self._now)
            self._view_ticks.append(self._now)
        latest = None
        if self._latest is not None:
            stamp = self._latest
            status, value = collapse_slot([(row.quality, row.value) for row in self._arrived[stamp]])
            latest = {"observed_at": stamp.isoformat(), "quality": status, "value": value}
        reviews = []
        for offer in self._offers:
            if not self._sealed:
                self._presented.setdefault(offer.review_id, self._now)
            reviews.append({
                **offer.model_dump(mode="json"),
                "acknowledged": offer.review_id in self._acks,
            })
        return {
            "clock": "synthetic_replay",
            "replay_time": self._now.isoformat(),
            "site_name": self._study.site_name,
            "point_id": self._study.point_id,
            "rule": self._study.rule.model_dump(mode="json"),
            "latest_received_slot": latest,
            "reviews": reviews,
        }

    def acknowledge(self, review_id: str) -> dict:
        if self._sealed or review_id not in self._presented:
            raise ValueError("acknowledgement requires a presented review in an open capture")
        ack = self._acks.setdefault(review_id, CapturedAcknowledgement(
            review_id=review_id,
            presented_at=self._presented[review_id],
            occurred_at=self._now,
        ))
        return ack.model_dump(mode="json")

    def finish(self) -> dict:
        if self._now != self._study.observation_end:
            raise ValueError("capture must reach the registered observation cutoff before sealing")
        if not self._sealed:
            self.advance(self._now)
        self._sealed = True
        body = {
            "schema_version": 2, "clock": "synthetic_replay", "run_id": self._run_id,
            "scope_sha256": self._scope,
            "observation_end": self._now.isoformat(),
            "offers": [offer.model_dump(mode="json") for offer in self._offers],
            "acknowledgements": [ack.model_dump(mode="json") for ack in self._acks.values()],
            "view_ticks": self._view_ticks,
        }
        record = Capture(**body, receipt_sha256="0" * 64)
        return _capture_payload(record)


def _scope_digest(study: IntakeReplayInput) -> str:
    return receipt_digest({
        "cohort": shared_inputs(study), "authorization_reference": study.authorization_reference,
    })


def _capture_payload(record: Capture) -> dict:
    excluded = {"receipt_sha256"}
    if record.schema_version == 1:
        excluded.add("view_ticks")
    body = record.model_dump(mode="json", exclude=excluded)
    return {**body, "receipt_sha256": receipt_digest(body)}


def _first_presentations(capture: Capture, schedule_start: datetime) -> dict[str, datetime] | None:
    ticks = capture.view_ticks
    if ticks is None:
        return None
    if any(
        not schedule_start <= tick <= capture.observation_end for tick in ticks
    ) or any(left > right for left, right in zip(ticks, ticks[1:])):
        raise ValueError("capture view ticks must be ordered and within the observation window")
    presented = {}
    for offer in capture.offers:
        index = bisect_left(ticks, offer.surfaced_at)
        if index < len(ticks):
            presented[offer.review_id] = ticks[index]
    return presented


def _exposure_report(
    capture: Capture,
    replay: IntakeReplayInput,
    judgments: dict[str, Verdict],
    presented: dict[str, datetime] | None,
    adjudication_revision: str,
) -> dict:
    included = {review.review_id for review in replay.adjudicated_reviews or ()}
    ack_times = {ack.review_id: ack.occurred_at for ack in capture.acknowledgements}
    first_views = (
        presented if presented is not None
        else {ack.review_id: ack.presented_at for ack in capture.acknowledgements}
    )
    reviews = [
        {
            "review_id": offer.review_id,
            "queued_at": offer.surfaced_at,
            "first_presented_at": first_views.get(offer.review_id),
            "first_acknowledged_at": ack_times.get(offer.review_id),
            "requires_review": judgments[offer.review_id].requires_review,
            "case_id": judgments[offer.review_id].case_id,
            "counted_in_workload": offer.surfaced_at < replay.schedule.end,
            "included_in_replay": offer.review_id in included,
        }
        for offer in capture.offers
    ]
    return {
        "schema_version": 1,
        "clock": "synthetic_replay",
        "capture_receipt_sha256": capture.receipt_sha256,
        "normalized_replay_sha256": receipt_digest(replay.model_dump(mode="json")),
        "adjudication_revision": adjudication_revision,
        "schedule_end": replay.schedule.end,
        "observation_end": capture.observation_end,
        "view_ticks_recorded": capture.view_ticks is not None,
        "view_count": len(capture.view_ticks) if capture.view_ticks is not None else None,
        "queued_reviews": len(reviews),
        "presented_reviews": len(presented) if presented is not None else None,
        "queued_without_view": len(reviews) - len(presented) if presented is not None else None,
        "excluded_followup_reviews": sum(not row["included_in_replay"] for row in reviews),
        "reviews": reviews,
    }


def adjudicate_capture(
    study: IntakeReplayInput,
    receipt: dict,
    verdicts: list[dict],
    *,
    adjudication_revision: str,
) -> AdjudicatedCapture:
    """Project a sealed replay and report its independently adjudicated exposure."""
    capture = Capture.model_validate(receipt)
    if (
        capture.receipt_sha256 != _capture_payload(capture)["receipt_sha256"]
        or capture.scope_sha256 != _scope_digest(study)
        or capture.observation_end != study.observation_end
    ):
        raise ValueError("capture receipt or frozen intake inputs do not match")
    expected = ReplayCapture(study, capture.run_id)
    expected.advance(study.observation_end)
    if expected.finish()["offers"] != [offer.model_dump(mode="json") for offer in capture.offers]:
        raise ValueError("capture offers do not match the time-causal replay")
    offers = {offer.review_id: offer for offer in capture.offers}
    judgments = TypeAdapter(list[Verdict]).validate_python(verdicts)
    by_review = {item.review_id: item for item in judgments}
    if offers.keys() != by_review.keys() or len(judgments) != len(by_review):
        raise ValueError("adjudication must cover every captured review exactly once")
    presented = _first_presentations(capture, study.schedule.start)
    acknowledgements = []
    seen = set()
    for ack in capture.acknowledgements:
        offered = offers.get(ack.review_id)
        if offered is None or ack.review_id in seen or not (
            offered.surfaced_at <= ack.presented_at <= ack.occurred_at <= capture.observation_end
        ):
            raise ValueError("invalid timing or identity for captured acknowledgement")
        if presented is not None and presented.get(ack.review_id) != ack.presented_at:
            raise ValueError("captured acknowledgement does not match the first view")
        seen.add(ack.review_id)
        verdict = by_review[ack.review_id]
        if verdict.requires_review and verdict.case_id is not None:
            acknowledgements.append({
                "case_id": verdict.case_id, "occurred_at": ack.occurred_at,
                "action": "human_acknowledgement", "role": "duty_operator", "authenticated": True,
            })
    payload = study.model_dump()
    payload["acknowledgement_entries"] = acknowledgements
    payload["adjudicated_reviews"] = [
        {
            "review_id": offer.review_id, "point_id": study.point_id, "surfaced_at": offer.surfaced_at,
            "requires_review": by_review[offer.review_id].requires_review,
            "case_id": by_review[offer.review_id].case_id,
        }
        for offer in capture.offers
        if offer.surfaced_at < study.schedule.end or by_review[offer.review_id].case_id is not None
    ]
    payload["source_revisions"].update(
        acknowledgements=f"synthetic-capture-{capture.receipt_sha256}",
        reviews=adjudication_revision,
    )
    for case in payload["verified_events"]:
        case["acknowledgement_log"] = "complete"
    replay = IntakeReplayInput.model_validate(payload)
    gaps = hydroshield_timing_gaps(replay, evaluate_intake(replay))
    if gaps:
        raise ValueError(f"capture timing does not support the adjudicated links: {', '.join(gaps)}")
    return AdjudicatedCapture(
        replay, _exposure_report(capture, replay, by_review, presented, adjudication_revision),
    )


def attach_capture(
    study: IntakeReplayInput,
    receipt: dict,
    verdicts: list[dict],
    *,
    adjudication_revision: str,
) -> IntakeReplayInput:
    """Bind adjudication to the normalized intake replay used by the comparator."""
    return adjudicate_capture(
        study, receipt, verdicts, adjudication_revision=adjudication_revision,
    ).replay
