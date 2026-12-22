"""The team's conversation. One function turns each finished step into messages and case events, whichever engine ran the step.

Agents do not call it. The bell, the chips and the pop-up read the events, never an agent's answer.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime

from flask import Flask, Response, jsonify, request
from pydantic import ValidationError

from hydroshield.roles import RoleId

from .contracts import ACTIONS, checked
from .guardrail import INSIDE
from .http_input import RequestError
from .store import Item, RecordLog, tenant_of
from .team_contracts import (
    ASKS, GROUPS, TITLES, TOLD, CaseEvent, CaseEventFeed, CaseEventQuery, Conversation, MonitorNote, SavedMessage, TeamMessage, fingerprint)

ORDER = {"plan": 1, "evidence": 2, "satellite": 2, "vision": 3, "brief": 4, "research": 5, "triage": 6, "challenger": 7, "citations": 8, "guardrail": 9, "review": 10}
LATER = 11  # What people do after the review, in the order it happened.
MAX_REFUSED = 10  # For one run, so that repeated attempts can't fill the log.
# The demo account that plays each receiving role. The names come from HANDOFFS in contracts.py.
RECEIVERS = {"Water-quality analyst": RoleId.ANALYST, "Satellite analyst": RoleId.ANALYST, "Qualified laboratory": RoleId.ANALYST,
             "Field verification lead": RoleId.ANALYST, "OT lead": RoleId.ENERGY, "Duty operator": RoleId.OPERATOR}
REFUSED = {"WRONG_ROLE": "Refused: this role cannot decide. Nothing changed.",
           "RULE_NOT_MET": "Refused: the rule is not met, so there is nothing to acknowledge. Nothing changed.",
           "ALREADY_DECIDED": "Refused: a decision is already recorded. Nothing changed.",
           "HOLD_RELEASE": "Refused: nobody can release a hold here. Only new evidence can. Nothing changed."}
Told = tuple[str, dict, str]  # The kind of message, its payload and one plain sentence.


def _id(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()[:16]


def _items(scope: str, case_id: str, run_id: str, position: int, sender: str, receivers: list[str], told: Told, events: list[tuple[str, RoleId | None]],
           hold: bool | None, ai: dict | None = None, key: str = "",
           steps: list[str] | None = None, found: dict | None = None) -> list[Item]:
    kind, payload, summary = told
    at, print_ = datetime.now(UTC).isoformat(), fingerprint(payload)
    name = f"{run_id}:{sender}:{kind}{key}"
    message = {"id": _id(name), "run_id": run_id, "case_id": case_id, "position": position, "from_agent": sender, "to_agents": receivers, "kind": kind,
               "summary": summary, "steps": steps or [], "payload": payload, "fingerprint": print_, "hold": hold, "ai": ai, "created_at": at,
               **({"found": found} if found else {})}
    return [Item("team_message", name, message, at)] + [Item("case_event", f"{run_id}:{event}{key}", {
        "id": _id(f"{run_id}:{event}{key}"), "case_id": case_id, "run_id": run_id, "tenant_id": tenant_of(scope),
        "kind": event, "from_step": sender, "to_role": role, "hold": hold, "group": GROUPS[event], "fingerprint": print_, "created_at": at}, at)
        for event, role in events]


def _ai(extra: dict) -> dict | None:
    calls = extra.get("calls")
    if not calls:
        return None
    last = calls[-1]
    tokens = [call["tokens"] for call in calls if call["tokens"] is not None]
    source = "FAILED_AI" if extra.get("failure") else "REUSED_AI" if all(call.get("cached") for call in calls) else "AI"
    return {"source": source, "provider": last["provider"], "model": last["model"], "latency_ms": sum(call["latency_ms"] for call in calls),
            "tokens": sum(tokens) if tokens else None}


def _told(name: str, state: dict, update: dict, goto: list[str], extra: dict) -> tuple[Told, list[tuple[str, RoleId | None]]]:
    """What one finished step says, and which events it stands for."""
    if name == "plan":
        return ("CasePlan", update["case_plan"], update["case_plan"]["effort_reason"]), [("started", None)]
    if name in ("evidence", "satellite"):
        packet = update["packet"]
        return ("EvidenceHandoff", packet, packet["facts"]["C1"]), [("evidence_checked", None)]
    if name == "vision":
        return ("VisionHandoff", update["camera"], update["camera"]["fact"]), []
    if name == "brief":
        text = f"{len(update['packet']['facts'])} checked facts and {len(update['packet']['allowed_actions'])} permitted steps."
        return ("EvidenceHandoff", update["packet"], text), [("ai_skipped", None)] if goto == ["guardrail"] else []
    if name == "research":
        handed = {"passages": update.get("passages", {}), "background": update.get("background", [])}
        return ("ResearchHandoff", handed, f"Sections found: {len(handed['passages'])}. Background read: {len(handed['background'])}."), []
    if name == "triage":
        if not update.get("choice"):
            failure = extra.get("failure") or {"category": "OTHER", "provider_status": None}
            return ("StepFailure", failure, "No usable AI answer. The fixed rules chose the step."), [("not_checked", RoleId.ANALYST)]
        text = f"I suggest: {ACTIONS[update['choice']['action']]}"
        return ("TriageHandoff", update["choice"], text), [("ai_reviewed", None)] if goto == ["citations"] else []
    if name == "challenger":
        concern = update["concern"]
        return ("ConcernNote", concern, concern["text"]), [("not_checked", RoleId.ANALYST) if concern["code"] == "NOT_CHECKED" else ("ai_reviewed", None)]
    if name == "citations":
        kept, dropped = len(update["reasons"]), update["dropped"]
        return (("CitationCheck", {"reasons": update["reasons"], "dropped": dropped}, f"Claims kept: {kept}. Claims dropped: {dropped}."),
                [("citation_dropped", RoleId.ANALYST)] if dropped else [])
    if name == "guardrail":
        blocked = sum(item["outcome"] == "BLOCKED" for item in update["guard"]["checks"])
        return ("GuardrailCheck", update["guard"], f"Limits blocked: {blocked}. {'A hold is set.' if blocked and update['guard']['adds_hold'] else 'No hold added.'}"), []
    result = update["result"]
    return ("ReviewResult", result, f"Please decide: {result['action_text']}"), [("waiting_for_decision", RoleId.SUPERVISOR)]


def _cites(names: list[str]) -> str:
    return ", ".join(names) or "-"


def _steps(name: str, state: dict, update: dict, goto: list[str], done: list[str]) -> list[str]:
    """What the sender did, in order. Built from recorded actions and typed fields only."""
    lines = list(done)  # The rule checks, or each tool call with what it returned.
    if name == "plan":
        lines += [f"Task for {TITLES[block['block']]}: {block['why']}" for block in update["case_plan"]["blocks"]]
    elif name == "vision":
        lines += ["Asked the model service for its status.", f"Status: {update['camera']['status']}"]
    elif name == "brief":
        lines += [f"Facts joined: {len(update['packet']['facts'])}", f"Permitted steps: {len(update['packet']['allowed_actions'])}"]
        if goto == ["guardrail"]:
            lines.append("Triage, the challenger and the citation check do not run.")
    elif name == "triage" and update.get("choice"):
        choice = update["choice"]
        lines += [f"Proposes: {ACTIONS[choice['action']]}", f"Cites: {_cites(choice['cited_fact_ids'])}"]
        lines += [f"{reason['claim']} ({_cites(reason['cites'])})" for reason in choice["reasons"]]
    elif name == "challenger":
        lines += [f"Cites: {_cites(update['concern']['cited'])}", "Hold set." if update.get("held") else "No hold added."]
    elif name == "citations":
        lines += [f"Kept: {reason['claim']} ({_cites(reason['cites'])})" for reason in update["reasons"]]
        lines.append(f"Claims dropped: {update['dropped']}")
    elif name == "guardrail":
        words = {"PASSED": "Passed", "BLOCKED": "Blocked", "NOT_NEEDED": "Not needed"}
        lines += [f"{words[item['outcome']]}: {INSIDE[item['name']]}" for item in update["guard"]["checks"]]
    elif name == "review":
        result = update["result"]
        lines += [result["notice"], f"Cites: {_cites(result['cited'])}", "The case is on hold." if result["hold"] else "There is no hold.",
                  "Waits for a person."]
    return [line[:600] for line in lines][:24]


def _decided(scope: str, record: dict) -> list[Item]:
    case_id, run_id, hold = record["case_id"], record["review_id"], record["hold"]
    choice = {"decision": record["decision"], "role": record["reviewer_role"], "reviewer": record["reviewer"], "at": record["recorded_at_utc"]}
    approved = record["decision"] == "APPROVE"
    text = f"{'Approved' if approved else 'Rejected'}. {'The case stays on hold.' if hold else 'There is no hold.'}"
    items = _items(scope, case_id, run_id, LATER, "person", ["review"], ("HumanChoice", choice, text), [("decided", None)], hold)
    if approved:
        handoff = {**{name: record[name] for name in ("review_id", "case_id", "action", "handoff_to", "hold", "execution_mode", "tenant")},
                   "approved_by": record["reviewer"], "approver_role": record["reviewer_role"], "receipt_sha256": record["record_sha256"]}
        items += _items(scope, case_id, run_id, LATER, "person", ["receiver"], ("HandoffRecord", handoff, f"Handed to: {record['handoff_to']}."),
                        [("handed_off", RECEIVERS[record["handoff_to"]])], hold)
    return items


def after(name: str, state: dict, update: dict, goto: list[str], extra: dict, scope: str, run_id: str) -> list[Item]:
    """The one place that turns a finished step into messages and events."""
    if name == "person":
        return _decided(scope, update["receipt"])
    case_id = state.get("case_id") or state["packet"]["case_id"]
    told, events = _told(name, state, update, goto, extra)
    hold = update["result"]["hold"] if name == "review" else update.get("held")
    return _items(scope, case_id, run_id, ORDER[name], name, goto, told, events, hold, _ai(extra), steps=_steps(name, state, update, goto, extra["done"]), found=extra.get("found"))


def refused(store: RecordLog, scope: str, result: dict, reason: str, role: str, attempted: str, status: int) -> None:
    """Record an attempt that was refused. It changes nothing."""
    run_id = result["review_id"]
    number = store.read("SELECT COUNT(*) AS n FROM agent_case_events WHERE trace_id = ? AND scope = ? AND kind = 'refused'", (run_id, scope))[0]["n"] + 1
    if number > MAX_REFUSED:
        return
    payload = {"reason": reason, "role": role, "attempted": attempted, "status": status}
    store.append(scope, *_items(scope, result["case_id"], run_id, LATER, "review", ["person"], ("Refusal", payload, REFUSED[reason]),
                                [("refused", RoleId.SUPERVISOR)], result["hold"], key=f":{number}"))


def noted(scope: str, result: dict, note: dict, text: str) -> list[Item]:
    """A person acknowledged the case or flagged a gap. The hold is copied, never chosen."""
    event = ("case_acknowledged", None) if note["action"] == "ACKNOWLEDGE" else ("gap_flagged", RoleId.SUPERVISOR)
    return _items(scope, result["case_id"], result["review_id"], LATER, "person", ["review"], ("DutyNote", note, text), [event], result["hold"],
                  key=f":{note['action']}:{note['role']}")


def acknowledged(scope: str, case_id: str, run_id: str, seen: dict) -> list[Item]:
    """The receiving role has seen the handoff."""
    return _items(scope, case_id, run_id, LATER, "receiver", ["monitor"], ("CardSeen", seen, "Handoff received."), [("acknowledged", None)], seen["hold"])


def chips(events: list[dict], late: bool = False) -> list[str]:
    """The short states of one run, from its events only. A hold stays in view until a new run has new evidence."""
    kinds = {event["kind"] for event in events}
    found = ["HOLD"] if any(event["hold"] for event in events) else ["NO_HOLD"] if "evidence_checked" in kinds else []
    found += [chip for kind, chip in (("ai_reviewed", "AI_REVIEWED"), ("ai_skipped", "RULES_ONLY"), ("not_checked", "NOT_CHECKED"),
                                      ("citation_dropped", "CLAIM_DROPPED")) if kind in kinds]
    found += [chip for kind, chip in (("case_acknowledged", "SEEN"), ("gap_flagged", "GAP")) if kind in kinds]
    if "decided" in kinds:
        found.append("APPROVED" if "handed_off" in kinds else "REJECTED")  # Only an approved step is handed on.
    elif "waiting_for_decision" in kinds:
        found.append("WAITING")
    if "handed_off" in kinds:
        found.append("ACKNOWLEDGED" if "acknowledged" in kinds else "HANDED_OFF")
    return found + (["LATE"] if late and "decided" not in kinds else [])


def note_events(feed: dict, scope: str, run_id: str | None = None) -> list[dict]:
    """The monitor can only read, so its notes are not recorded. Each request works them out again, with the same IDs."""
    found = []
    for note in feed["notes"]:
        if run_id in (None, note["review_id"]):
            role = RoleId.SUPERVISOR if note["kind"] in ("STALE_HANDOVER", "MISSING_RECORD") else RoleId.ANALYST
            found.append({"id": note["id"], "case_id": note["case_id"], "run_id": note["review_id"], "tenant_id": tenant_of(scope), "kind": "monitor_note",
                          "from_step": "monitor", "to_role": role, "hold": note["hold"], "group": GROUPS["monitor_note"],
                          "fingerprint": fingerprint({"title": note["title"], "text": note["text"]}), "created_at": note["at"]})
    return found


def _bodies(store: RecordLog, kind: str, scope: str, run_id: str) -> list[dict]:
    rows = store.read("SELECT body FROM agent_records WHERE kind = ? AND scope = ? AND item_key LIKE ? ORDER BY seq", (kind, scope, f"{run_id}:%"))
    return [json.loads(row["body"]) for row in rows]


def _placed(found: list[dict]) -> list[dict]:
    """Add what each message asks and which message it answers. Both follow from who sent what to whom."""
    last = {"person": "ReviewResult", "receiver": "HandoffRecord", "monitor": "ReviewResult"}  # What people and the monitor answer.
    placed = []
    for item in found:
        sender, kind = item["from_agent"], item["kind"]
        if kind == "Refusal":
            before = [other for other in found if other["kind"] == "ReviewResult"]
        elif sender in last:
            before = [other for other in found if other["kind"] == last[sender]]
        else:
            before = [other for other in found if sender in other["to_agents"] and other["position"] < item["position"]]
        asks = [{"to_agent": name, "intent": TOLD.get(kind, ASKS[name][0]), "expects": None if kind in TOLD else ASKS[name][1]} for name in item["to_agents"]]
        placed.append(checked(TeamMessage, {**item, "asks": asks, "in_reply_to": [other["id"] for other in before]}))
    return placed


def messages(store: RecordLog, scope: str, run_id: str) -> list[dict]:
    return sorted(_bodies(store, "team_message", scope, run_id), key=lambda item: item["position"])  # Stable, so later ones keep their order.


def conversation(store: RecordLog, scope: str, run_id: str, notes: dict, view: Callable[[list[dict], list[dict]], dict]) -> dict:
    found = messages(store, scope, run_id)
    if not found:
        raise RequestError(404, "No conversation is kept for this run.")
    runs = [body for body in (json.loads(row["body"]) for row in store.read(
        "SELECT body FROM agent_records WHERE kind = 'run' AND scope = ? AND item_key = ?", (scope, run_id)))]
    events = _bodies(store, "case_event", scope, run_id) + note_events(notes, scope, run_id)
    for note in notes["notes"]:
        if note["review_id"] == run_id:
            payload = checked(MonitorNote, {"title": note["title"], "text": note["text"]})
            found.append({"id": note["id"], "run_id": run_id, "case_id": note["case_id"], "position": LATER, "from_agent": "monitor", "to_agents": ["person"],
                          "kind": "MonitorNote", "summary": note["text"], "steps": [], "payload": payload, "fingerprint": fingerprint(payload), "hold": note["hold"],
                          "ai": None, "created_at": note["at"]})
    state = chips(events, any(note["review_id"] == run_id and note["kind"] == "STALE_HANDOVER" for note in notes["notes"]))
    return checked(Conversation, {"run_id": run_id, "case_id": found[0]["case_id"], "engine": (runs[0].get("engine") if runs else None) or "langgraph",
                                  "chips": state, "waiting": "WAITING" in state,
                                  "view": view(found, runs[0]["sources"] if runs else []), "messages": _placed([checked(SavedMessage, item) for item in found])})


def register(app: Flask, store: RecordLog, scope: Callable[[], str], handovers: Callable[[], dict],
             view: Callable[[list[dict], list[dict]], dict]) -> Callable[[str], dict]:
    """Add the routes and return how to read the conversation of one run."""
    def talk(run_id: str) -> dict:
        return conversation(store, scope(), run_id, handovers(), view)

    @app.get("/api/case-events")
    def case_events() -> Response:
        try:
            wanted = CaseEventQuery.model_validate(request.args.to_dict())
        except ValidationError:
            raise RequestError(400, "Use `case_id`, such as FLOOD-01, and `since`, a whole number.") from None
        rows = store.read("SELECT r.seq, r.body FROM agent_case_events e JOIN agent_records r ON r.seq = e.record_seq "
                          "WHERE e.scope = ? AND e.record_seq > ? ORDER BY e.record_seq", (scope(), wanted.since))
        events = [json.loads(row["body"]) for row in rows] + note_events(handovers(), scope())
        shown = [checked(CaseEvent, event) for event in events if wanted.case_id in (None, event["case_id"])]
        return jsonify(checked(CaseEventFeed, {"events": shown, "cursor": rows[-1]["seq"] if rows else wanted.since}))

    @app.get("/api/runs/<trace_id>/conversation")
    def run_conversation(trace_id: str) -> Response:
        return jsonify(talk(trace_id))

    return talk
