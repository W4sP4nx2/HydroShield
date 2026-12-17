"""Watch the handoffs and decisions, and tell people what looks wrong. Fixed rules, no AI.

It receives a reader that can only read. It has no way to approve, reject, refer, release or change anything: its whole output is
a list of typed notes and cards. A person's decision always stands.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from flask import Flask, Response, jsonify
from pydantic import Field, model_validator

from hydroshield.roles import RoleId

from backend.signal_cases import SIGNALS, Signal, is_met

from .contracts import CONTRACTS, CaseId, Contract, ReviewId, Text, checked
from .store import RecordLog, Row

STALE = timedelta(minutes=30)
REPEATS = 3
TITLES = {
    "STALE_HANDOVER": "{0} has waited for a decision. Decide it?",
    "PERSON_DISAGREED": "A person and the agents disagreed on {0}. Label the run?",
    "LIKELY_FALSE_ALARM": "{0} may be a false alarm. Check it?",
    "MISSING_RECORD": "A record is missing for {0}. Check it?"}
TEXTS = {
    "stale": "The agents handed this case to a person more than 30 minutes ago. Nobody has decided yet.",
    "rejected": "A person rejected the suggested step. That decision stands. A label helps to test the agents.",
    "approved": "A person approved the step although the second check raised a concern. That decision stands.",
    "spike": "The rule for this signal is not met, so this may be a short spike. The case stays on hold until a person has checked it.",
    "repeated": "The same evidence was reviewed three times or more without a decision. Nothing new has arrived.",
    "no_receipt": "A handoff has no matching receipt, so nobody can show who approved it.",
    "no_handoff": "A step was approved, but its handoff was not recorded."}
NoteKind = Literal["STALE_HANDOVER", "PERSON_DISAGREED", "LIKELY_FALSE_ALARM", "MISSING_RECORD"]


class HandoverNote(Contract):
    """One thing a person should look at. There is no field for an action, a decision or a release."""

    id: str = Field(pattern=r"^[0-9a-f]{16}$")
    kind: NoteKind
    case_id: CaseId
    review_id: ReviewId
    title: Text
    text: Text
    seen: int = Field(ge=1)  # Runs with the same case, check and evidence. They make one note, about the newest run.
    hold: bool  # Copied from the run. The monitor never sets it.
    at: Annotated[str, Field(pattern=r"^\d{4}-\d\d-\d\dT")]


class HandoverFeed(Contract):
    notes: list[HandoverNote]
    runs: int = Field(ge=0)
    decisions: int = Field(ge=0)
    older: int = Field(ge=0)  # Decisions imported from before runs and handoffs were kept. Nobody can open or label them, so they make no note.
    agreed: int = Field(ge=0)  # Decisions that approved the agents' step with no open concern.

    @model_validator(mode="after")
    def totals(self):
        if not max(self.agreed, self.older) <= self.decisions:
            raise ValueError("The totals do not fit together.")
        return self


class ReadOnly:
    """The only thing the monitor gets from the store: the rows of one visitor."""

    __slots__ = ("_rows",)

    def __init__(self, store: RecordLog, scope: str) -> None:
        self._rows: Callable[[str], list[Row]] = lambda kind: store.rows(kind, scope)

    def rows(self, kind: str) -> list[dict]:
        return [json.loads(row.body) for row in self._rows(kind)]


def watch(records: ReadOnly, now: datetime, signals: dict[str, Signal] | None = None) -> dict:
    """Check every handoff and decision of one visitor against the rules."""
    signals = SIGNALS if signals is None else signals
    runs = {run["trace_id"]: run for run in records.rows("run")}
    receipts = {row["review_id"]: row for row in records.rows("receipt")}
    handoffs = {row["review_id"]: row for row in records.rows("handoff")}
    labelled = {row["trace_id"] for row in records.rows("label")}
    newest = {run["case_id"]: run for run in runs.values()}
    undecided = Counter((run["case_id"], run["evidence_sha256"]) for trace_id, run in runs.items() if trace_id not in receipts)
    notes, agreed, older = [], 0, 0
    groups: dict[tuple[str, ...], list[tuple]] = {}  # Later finds about finished runs, by check, case and evidence.

    def note(kind: str, text: str, case_id: str, review_id: str, hold: bool, at: str, seen: int = 1) -> None:
        notes.append({"seen": seen, "id": hashlib.sha256(f"{kind}:{text}:{review_id}".encode()).hexdigest()[:16], "kind": kind, "case_id": case_id,
                      "review_id": review_id, "title": TITLES[kind].format(case_id), "text": TEXTS[text], "hold": hold, "at": at})

    for case_id, run in newest.items():
        about = (case_id, run["trace_id"], run["hold"], run["finished_at"], max(1, undecided[case_id, run["evidence_sha256"]]))
        if run["trace_id"] in receipts:
            continue
        if now - datetime.fromisoformat(run["finished_at"]) > STALE:
            note("STALE_HANDOVER", "stale", *about)
        if run["hold"] and case_id in signals and not is_met(signals[case_id]):
            note("LIKELY_FALSE_ALARM", "spike", *about)
        elif undecided[case_id, run["evidence_sha256"]] >= REPEATS:
            note("LIKELY_FALSE_ALARM", "repeated", *about)
    for review_id, receipt in receipts.items():
        about = (receipt["case_id"], review_id, receipt["hold"], receipt["recorded_at_utc"])
        approved, concern = receipt["decision"] == "APPROVE", runs.get(review_id, {}).get("concern") not in (None, "NONE")
        agreed += approved and not concern
        if not receipt.get("tenant"):  # Every receipt since runs and handoffs are kept names its tenant.
            older += 1
            continue
        if not (approved and not concern):
            key = ("PERSON_DISAGREED", "approved" if approved else "rejected", receipt["case_id"], receipt["evidence_sha256"])
            if review_id in labelled:
                groups.pop(key, None)  # The label answers the earlier ones too: same case, same evidence, same disagreement.
            else:
                groups.setdefault(key, []).append(about)
        if approved and review_id not in handoffs:
            groups.setdefault(("MISSING_RECORD", "no_handoff", receipt["case_id"], receipt["evidence_sha256"]), []).append(about)
    for review_id, handoff in handoffs.items():
        if receipts.get(review_id, {}).get("record_sha256") != handoff["receipt_sha256"]:
            at = runs.get(review_id, {}).get("finished_at") or now.isoformat()
            groups.setdefault(("MISSING_RECORD", "no_receipt", handoff["case_id"], ""), []).append((handoff["case_id"], review_id, handoff["hold"], at))
    for (kind, text, *_), found in groups.items():
        note(kind, text, *found[-1], len(found))
    return checked(HandoverFeed, {"notes": notes, "runs": len(runs), "decisions": len(receipts), "older": older, "agreed": agreed})


def card(note: dict, tenant: str) -> dict:
    """The note as a bell card. Marking it as seen changes no case."""
    roles = [RoleId.SUPERVISOR] if note["kind"] in ("STALE_HANDOVER", "MISSING_RECORD") else [RoleId.ANALYST]
    return {"id": note["id"], "kind": "HANDOVER_CHECK", "title": note["title"], "detail": note["text"], "case_id": note["case_id"],
            "review_id": note["review_id"], "hold": note["hold"], "created_at": note["at"], "roles": roles, "tenant": tenant}


def register(app: Flask, store: RecordLog, scope: Callable[[], str]) -> Callable[[], dict]:
    def feed() -> dict:
        return watch(ReadOnly(store, scope()), datetime.now(UTC))

    @app.get("/api/handovers")
    def handovers() -> Response:
        return jsonify(feed())

    return feed


CONTRACTS.update({"handover-notes": (
    HandoverFeed, "Handover monitor", "Agentic actions page and the bell", "Notes only. No field can decide, release or change a case.")})
