"""What the person on duty sees and can do: acknowledge, forward or flag a gap. Nothing here can release a hold or reach any equipment.

Forwarding is the supervisor's approval in records.py. The operator acknowledges, and cannot forward.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import NoReturn

from flask import Flask, Response, jsonify
from pydantic import ValidationError

from hydroshield.roles import Permission, RoleId, RoleRefused

from . import team
from .access import current_role, require
from .contracts import checked, read
from .duty_contracts import GAPS, CaseNow, CaseView, DutyReply, DutyRequest
from .findings import TITLE, passage
from .crew import AgentInputError
from .flow import AlreadyDecided, Flow, RunNotFound
from .http_input import RequestError, read_body
from .store import RecordLog

NEEDS = {"ACKNOWLEDGE": Permission.ACKNOWLEDGE, "FLAG_GAP": Permission.FLAG_GAP}


def _clock(at: str) -> str:
    return f"{at[11:16]} UTC"


def _person(notes: dict[str, dict], decided: dict | None, handed: dict | None) -> str:
    gap = notes.get("FLAG_GAP")
    if handed:
        return f"Forwarded to {handed['payload']['handoff_to']} at {_clock(handed['created_at'])}."
    if decided:
        return f"Gap flagged at {_clock(gap['created_at'])}. Not forwarded." if gap else f"Not forwarded. Decided at {_clock(decided['created_at'])}."
    if gap:
        return f"Gap flagged at {_clock(gap['created_at'])}. Waiting for the supervisor."
    if seen := notes.get("ACKNOWLEDGE"):
        return f"Acknowledged at {_clock(seen['created_at'])}. Waiting for the supervisor."
    return "Waiting for a person."


def view(messages: list[dict], sources: list[dict]) -> dict:
    """The three steps of one run, from its recorded messages only. `sources` are what the run record says was cited."""
    kinds = {item["kind"]: item for item in messages}
    found = next((item["found"] for item in messages if item.get("found")), None)
    result, decided, handed = kinds.get("ReviewResult"), kinds.get("HumanChoice"), kinds.get("HandoffRecord")
    notes: dict[str, dict] = {}
    for item in messages:
        if item["kind"] == "DutyNote":
            notes[item["payload"]["action"]] = item  # The newest of each.
    rule = found["outcome"] if found else "This run is from before this view existed."
    if found and found["outcome"].startswith("Rule met, no hold") and any(item["hold"] for item in messages):
        rule = "Rule met, and the second check set a hold."
    usable = sum(row["quality"] == "VALID" for row in found["readings"]) if found else 0
    reading = ("No readings are kept for this run." if not found or not found["readings"] else "Two water maps of one image, for research only."
               if found["readings"][0]["quality"] == "RESEARCH_ONLY" else f"Usable readings: {usable} of {len(found['readings'])}.")
    passages = [{"heading": found["passage"], "text": passage(found["passage"], found["passage_sha256"]), "cited_by": "RULE"}] if found else []
    passages += [{"heading": item["source"].removeprefix(TITLE), "text": passage(item["source"]), "cited_by": "AI"} for item in sources if item["kind"] == "scenario"]
    waits, met = bool(result) and not decided, found["met"] if found else None
    at = lambda item: item["created_at"] if item else None  # noqa: E731
    gap_roles = {item["payload"]["role"] for item in messages if item["kind"] == "DutyNote" and item["payload"]["action"] == "FLAG_GAP"}
    return checked(CaseView, {
        "readings": found["readings"] if found else [], "reading": reading, "rule": rule, "person": _person(notes, decided, handed), "met": met,
        "passages": passages, "decision": decided["payload"]["decision"] if decided else None,
        "choices": [
            {"action": "ACKNOWLEDGE", "roles": [RoleId.OPERATOR], "open": waits and met is True and "ACKNOWLEDGE" not in notes, "done_at": at(notes.get("ACKNOWLEDGE"))},
            {"action": "FORWARD", "roles": [RoleId.SUPERVISOR], "open": waits, "done_at": at(handed)},
            {"action": "FLAG_GAP", "roles": [role for role in (RoleId.OPERATOR, RoleId.SUPERVISOR) if role not in gap_roles] or [RoleId.SUPERVISOR],
             "open": waits, "done_at": at(notes.get("FLAG_GAP"))}]})


def _seen(store: RecordLog, scope: str, run_id: str) -> tuple[list[dict], dict]:
    messages = team.messages(store, scope, run_id)
    return messages, view(messages, [])


def register(app: Flask, store: RecordLog, flow: Flow, scope: Callable[[], str], count: Callable[[str], None], spend: Callable[[], None]) -> None:
    @app.get("/api/duty/<case_id>")
    def case_now(case_id: str) -> Response:
        """The three steps of a case for its own page. Reading it starts nothing and records nothing."""
        crew, owner = flow.crew, scope()
        try:
            crew.check_case(case_id)
        except AgentInputError:
            raise RequestError(404, "Unknown case.") from None
        newest = next((run for run in reversed([json.loads(row.body) for row in store.rows("run", owner)]) if run["case_id"] == case_id), None)
        messages = team.messages(store, owner, newest["trace_id"]) if newest else []
        shown = view(messages, newest["sources"]) if messages else None
        if shown and shown["readings"]:  # A run from before this view existed kept none, so the page shows the case as it is now.
            return jsonify(checked(CaseNow, {"case_id": case_id, "run_id": newest["trace_id"], "view": shown}))
        found = crew.findings(case_id, crew.evidence_agent(case_id))
        before = {**view([{"kind": "Evidence", "found": found, "hold": False}], []), "person": "No review yet."}
        return jsonify(checked(CaseNow, {"case_id": case_id, "run_id": None, "view": before}))

    @app.post("/api/duty")
    def on_duty() -> Response:
        """Acknowledge a case or flag a gap. A supervisor who flags a gap also rejects the suggested step."""
        spend()
        try:
            asked = read(DutyRequest, read_body({"review_id", "action", "gap", "reviewer"}))
        except ValidationError:
            raise RequestError(400, "Send `action` as ACKNOWLEDGE or FLAG_GAP, `gap` as READING, RULE or PROCEDURE for a gap only, and an alias.") from None
        owner, run_id = scope(), asked.review_id
        try:
            result = flow.saved_result(run_id, owner)
        except RunNotFound:
            raise RequestError(404, "This review has expired. Run it again.") from None

        def refuse(reason: str, status: int, text: str) -> NoReturn:
            team.refused(store, owner, result, reason, current_role(), asked.action, status)
            raise RequestError(status, text)

        try:
            role = require(NEEDS[asked.action])
        except RoleRefused as error:
            team.refused(store, owner, result, "WRONG_ROLE", current_role(), asked.action, error.status)
            raise
        messages, seen = _seen(store, owner, run_id)
        if seen["decision"]:
            refuse("ALREADY_DECIDED", 409, "A decision is already recorded for this review.")
        if asked.action == "ACKNOWLEDGE" and not seen["met"]:
            refuse("RULE_NOT_MET", 409, "The rule is not met, so there is nothing to acknowledge. Flag a gap instead.")
        if any(item["kind"] == "DutyNote" and (item["payload"]["action"], item["payload"]["role"]) == (asked.action, role) for item in messages):
            raise RequestError(409, "This is already recorded for this review.")
        at, receipt = datetime.now(UTC).isoformat(), None
        if role == RoleId.SUPERVISOR:
            try:
                receipt = flow.decide(run_id, {"decision": "REJECT", "role": role, "reviewer": asked.reviewer, "at": at}, owner)
            except AlreadyDecided:
                refuse("ALREADY_DECIDED", 409, "A decision is already recorded for this review.")
            count("human.REJECT")
        note = {"action": asked.action, "gap": asked.gap, "role": role, "reviewer": asked.reviewer, "at": at}
        text = f"Gap flagged: {GAPS[asked.gap]}" if asked.gap else "Acknowledged."
        store.append(owner, *team.noted(owner, result, note, text))
        count(f"duty.{asked.action}")
        return jsonify(checked(DutyReply, {"note": note, "receipt": receipt}))
