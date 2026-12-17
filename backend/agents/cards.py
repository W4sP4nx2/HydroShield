"""Action cards for the notification bell: each one needs a person. Marking a card as seen never changes a case.

A role sees its own cards and marks only those. Everyone sees all of them and can mark none.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable

from flask import Flask, Response, jsonify

from hydroshield.roles import RoleId

from . import monitor
from .access import current_role
from .alerts import Alerts
from .contracts import CardFeed, checked
from .http_input import RequestError, read_body, read_text
from .satellite import SatelliteModel
from .store import Item, RecordLog

TITLES = {"HOLD_REVIEW": "{0} is on hold. What should happen next?",
          "HANDOFF_WAITING": "{0} is ready. Acknowledge it and approve the referral?",
          "CASE_ACKNOWLEDGED": "{0} was acknowledged. Approve the referral?",
          "CHALLENGER_CONCERN": "The second check raised a concern on {0}. Review it?",
          "ALERT": "A new model version was pushed. Review it?"}
# The open concern of each case's newest run. A decision or a newer run closes it.
CONCERNS = """SELECT a.body FROM agent_cards c JOIN agent_records a ON a.seq = c.record_seq
  WHERE c.scope = ? AND c.kind = 'CHALLENGER_CONCERN' AND NOT EXISTS (SELECT 1 FROM agent_decisions d WHERE d.trace_id = c.trace_id)
  AND c.trace_id = (SELECT r.trace_id FROM agent_runs r WHERE r.scope = c.scope AND r.case_id = c.case_id ORDER BY r.record_seq DESC LIMIT 1)
  ORDER BY c.record_seq"""
KINDS = {"CASE_HELD": "HOLD_REVIEW", "CASE_WAITING": "HANDOFF_WAITING", "CASE_ACKNOWLEDGED": "HANDOFF_WAITING"}


def _for_roles(kind: str, case_id: str | None) -> list[str]:
    """Who a card is for, from docs/SCENARIOS.md. The supervisor decides, and the other role does the work before it."""
    worker = {"HANDOFF_WAITING": RoleId.OPERATOR, "CHALLENGER_CONCERN": RoleId.ANALYST,
              "HOLD_REVIEW": RoleId.ENERGY if (case_id or "").startswith("INTAKE-") else RoleId.ANALYST}.get(kind)
    return [*([worker] if worker else []), RoleId.SUPERVISOR]


def _from_alert(alert: dict, tenant: str) -> dict:
    kind = KINDS.get(alert["kind"], "ALERT")
    case_id = alert["source"] if kind != "ALERT" else None
    return {"id": alert["id"], "kind": kind, "title": TITLES.get(alert["kind"], TITLES[kind]).format(alert["source"]), "detail": alert["message"],
            "case_id": case_id, "review_id": None, "hold": kind == "HOLD_REVIEW", "created_at": alert["created_at"],
            "roles": [RoleId.SUPERVISOR] if alert["kind"] == "CASE_ACKNOWLEDGED" else _for_roles(kind, case_id), "tenant": tenant}


def concern_card(review: dict, at: str, tenant: str) -> dict | None:
    """The challenger agent's concern, as a question for a person."""
    concern = review["concern"]
    if not concern or concern["code"] == "NONE":
        return None
    return {"id": hashlib.sha256(f"concern:{review['review_id']}".encode()).hexdigest()[:16], "kind": "CHALLENGER_CONCERN",
            "title": TITLES["CHALLENGER_CONCERN"].format(review["case_id"]), "detail": concern["text"],
            "case_id": review["case_id"], "review_id": review["review_id"], "hold": True, "created_at": at,
            "roles": _for_roles("CHALLENGER_CONCERN", review["case_id"]), "tenant": tenant}


def register(app: Flask, alerts: Alerts, scenes: SatelliteModel, store: RecordLog, scope: Callable[[], str],
             tenant: str, count: Callable[[str], None], handovers: Callable[[], dict]) -> Callable[[], list[dict]]:
    """Add the routes and return the list of cards that wait for the current role."""
    def waiting() -> list[dict]:
        found = alerts.waiting(scenes.status(), scenes.config["hugging_face"], scope())
        shown = [_from_alert(item, tenant) for item in found if item["needs_person"]]
        shown += [json.loads(row["body"]) for row in store.read(CONCERNS, (scope(),))]
        shown += [monitor.card(note, tenant) for note in handovers()["notes"]]
        role = current_role()
        marks = [json.loads(row.body) for row in store.rows("acknowledgement", scope())]
        seen = {mark["card_id"] for mark in marks if mark.get("role") in (None, role)}  # Older marks have no role.
        return [card for card in shown if card["id"] not in seen and (role == RoleId.EVERYONE or role in card["roles"])]

    @app.get("/api/cards")
    def show_cards() -> Response:
        cards = waiting()
        return jsonify(checked(CardFeed, {"cards": cards, "unread": len(cards)}))

    @app.post("/api/cards/ack")
    def mark_seen() -> Response:
        card_id = read_text(read_body({"card_id"}), "card_id", 16)
        card = next((item for item in waiting() if item["id"] == card_id), None)
        if card is None:
            raise RequestError(404, "This card is no longer open.")
        role = current_role()
        if role not in card["roles"]:
            raise RequestError(401, "Sign in first. Everyone can read the cards but not mark them.")
        store.append(scope(), Item("card", card_id, card), Item("acknowledgement", f"{card_id}:{role}", {
            "card_id": card_id, "case_id": card["case_id"], "hold": card["hold"], "role": role, "tenant": tenant}))
        count("card.acknowledged")
        return show_cards()

    return waiting
