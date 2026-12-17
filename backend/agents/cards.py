"""The notification bell: what the current role must decide, what it must review, and what is only good to know.

Each case has one card, however many notes it has. A card to decide stays until somebody acts on the case. A card to review leaves when it is
marked as reviewed. Neither changes a case or its hold. A signed-out visitor sees every open case for information and can mark none.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime

from flask import Flask, Response, jsonify

from hydroshield.roles import RoleId

from . import monitor
from .access import current_role
from .alerts import Alerts
from .contracts import CardFeed, checked
from .crew import Crew
from .http_input import RequestError, read_body, read_text
from .satellite import SatelliteModel
from .store import Item, RecordLog

TITLES = {"HOLD_REVIEW": "{0} is on hold. What should happen next?",
          "HANDOFF_WAITING": "{0} is ready. Acknowledge it?",
          "CASE_ACKNOWLEDGED": "{0} was acknowledged. Approve the referral?",
          "CHALLENGER_CONCERN": "The second check raised a concern on {0}. Review it?",
          "ALERT": "A new model version was pushed. Review it?",
          "SERVICE": "A service does not answer."}
GROUPS = ("DECIDE", "REVIEW", "FYI")
CHECK_SECONDS = 60  # How long one answer from the camera service counts.
# The open concern of each case's newest run. A decision or a newer run closes it.
CONCERNS = """SELECT a.body FROM agent_cards c JOIN agent_records a ON a.seq = c.record_seq
  WHERE c.scope = ? AND c.kind = 'CHALLENGER_CONCERN' AND NOT EXISTS (SELECT 1 FROM agent_decisions d WHERE d.trace_id = c.trace_id)
  AND c.trace_id = (SELECT r.trace_id FROM agent_runs r WHERE r.scope = c.scope AND r.case_id = c.case_id ORDER BY r.record_seq DESC LIMIT 1)
  ORDER BY c.record_seq"""
KINDS = {"CASE_HELD": "HOLD_REVIEW", "CASE_WAITING": "HANDOFF_WAITING", "CASE_ACKNOWLEDGED": "HANDOFF_WAITING"}


def _for_roles(kind: str, case_id: str | None) -> list[str]:
    """Who a card is for, from docs/SCENARIOS.md. The operator acknowledges first. Then it is the supervisor's turn."""
    if kind == "HANDOFF_WAITING":
        return [RoleId.OPERATOR]
    worker = {"CHALLENGER_CONCERN": RoleId.ANALYST,
              "HOLD_REVIEW": RoleId.ENERGY if (case_id or "").startswith("INTAKE-") else RoleId.ANALYST}.get(kind)
    return [*([worker] if worker else []), RoleId.SUPERVISOR]


def _group(card: dict, role: str, late: bool) -> str:
    """The supervisor decides on cases. The operator's only task is to acknowledge one. All other work is a review."""
    if role == RoleId.EVERYONE or card["group"] == "FYI":
        return "FYI"
    decides = late or card["kind"] in ("HOLD_REVIEW", "HANDOFF_WAITING", "CHALLENGER_CONCERN")
    return "DECIDE" if decides and role in (RoleId.SUPERVISOR, RoleId.OPERATOR) else "REVIEW"


def _merge(parts: list[dict]) -> list[tuple[dict, list[dict]]]:
    """One card for each case, with its most pressing and newest note in front, and the notes behind it."""
    cases: dict[str, list[dict]] = {}
    for part in parts:
        cases.setdefault(part["case_id"] or part["id"], []).append(part)
    found = []
    for same in cases.values():
        newest = sorted(same, key=lambda part: part["created_at"], reverse=True)
        first = min(newest, key=lambda part: GROUPS.index(part["group"]))
        found.append(({**first, "hold": any(part["hold"] for part in same), "updates": len(same)}, same))
    return sorted(found, key=lambda item: GROUPS.index(item[0]["group"]))


def _from_alert(alert: dict, tenant: str) -> dict:
    kind = KINDS.get(alert["kind"], "ALERT")
    case_id = alert["source"] if kind != "ALERT" else None
    return {"id": alert["id"], "kind": kind, "title": TITLES.get(alert["kind"], TITLES[kind]).format(alert["source"]), "detail": alert["message"],
            "case_id": case_id, "review_id": None, "hold": kind == "HOLD_REVIEW", "created_at": alert["created_at"],
            "roles": [RoleId.SUPERVISOR] if alert["kind"] == "CASE_ACKNOWLEDGED" else _for_roles(kind, case_id), "tenant": tenant, "group": "REVIEW"}


def _service_card(alert: dict, tenant: str, today: str) -> dict:
    """Marked as read, it stays away until the next day."""
    return {"id": hashlib.sha256(f"{alert['id']}:{today}".encode()).hexdigest()[:16], "kind": "ALERT", "title": TITLES["SERVICE"],
            "detail": alert["message"], "case_id": None, "review_id": None, "hold": False, "created_at": alert["created_at"],
            "roles": [role for role in RoleId if role is not RoleId.EVERYONE], "tenant": tenant, "group": "FYI"}


def concern_card(review: dict, at: str, tenant: str) -> dict | None:
    """The challenger agent's concern, as a question for a person."""
    concern = review["concern"]
    if not concern or concern["code"] == "NONE":
        return None
    return {"id": hashlib.sha256(f"concern:{review['review_id']}".encode()).hexdigest()[:16], "kind": "CHALLENGER_CONCERN",
            "title": TITLES["CHALLENGER_CONCERN"].format(review["case_id"]), "detail": concern["text"],
            "case_id": review["case_id"], "review_id": review["review_id"], "hold": True, "created_at": at,
            "roles": _for_roles("CHALLENGER_CONCERN", review["case_id"]), "tenant": tenant}


def register(app: Flask, alerts: Alerts, crew: Crew, scenes: SatelliteModel, store: RecordLog, scope: Callable[[], str],
             tenant: str, count: Callable[[str], None], handovers: Callable[[], dict]) -> Callable[[], list[dict]]:
    """Add the routes and return the list of cards that ask the current role for work."""
    checked_at, vision = float("-inf"), {}

    def camera() -> dict:
        nonlocal checked_at, vision
        if time.monotonic() - checked_at > CHECK_SECONDS:
            vision, checked_at = crew.vision_agent(), time.monotonic()
        return vision

    def waiting() -> list[tuple[dict, list[dict]]]:
        satellite = scenes.status()
        found = alerts.waiting(satellite, scenes.config["hugging_face"], scope())
        parts = [_from_alert(item, tenant) for item in found if item["needs_person"]]
        parts += [{"group": "REVIEW", **json.loads(row["body"])} for row in store.read(CONCERNS, (scope(),))]
        notes = handovers()["notes"]
        parts += [{"group": "REVIEW", **monitor.card(note, tenant)} for note in notes]
        today = datetime.now(UTC).date().isoformat()
        parts += [_service_card(item, tenant, today) for item in alerts.services(satellite, camera())]
        late = {note["id"] for note in notes if note["kind"] == "STALE_HANDOVER"}
        role = current_role()
        marks = [json.loads(row.body) for row in store.rows("acknowledgement", scope())]
        seen = {mark["card_id"] for mark in marks if mark.get("role") in (None, role)}  # Older marks have no role.
        mine = [{**part, "group": _group(part, role, part["id"] in late)} for part in parts if role == RoleId.EVERYONE or role in part["roles"]]
        return _merge([part for part in mine if part["group"] == "DECIDE" or part["id"] not in seen])  # Only the decision itself closes a card to decide.

    def work() -> list[dict]:
        return [card for card, _ in waiting() if card["group"] != "FYI"]

    @app.get("/api/cards")
    def show_cards() -> Response:
        cards = [card for card, _ in waiting()]
        return jsonify(checked(CardFeed, {"cards": cards, "unread": sum(card["group"] != "FYI" for card in cards)}))

    @app.post("/api/cards/ack")
    def mark_seen() -> Response:
        card_id = read_text(read_body({"card_id"}), "card_id", 16)
        card, parts = next((item for item in waiting() if item[0]["id"] == card_id), (None, []))
        if card is None:
            raise RequestError(404, "This card is no longer open.")
        role = current_role()
        if role not in card["roles"]:
            raise RequestError(401, "Sign in first. Everyone can read the cards but not mark them.")
        if card["group"] == "DECIDE":
            raise RequestError(409, "This card closes when you act on the case.")
        for part in parts:
            store.append(scope(), Item("card", part["id"], part), Item("acknowledgement", f"{part['id']}:{role}", {
                "card_id": part["id"], "case_id": part["case_id"], "hold": part["hold"], "role": role, "tenant": tenant}))
        count("card.acknowledged")
        return show_cards()

    return work
