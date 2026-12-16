"""Action cards for the notification bell: each one needs a person. Marking a card as seen never changes a case."""

from __future__ import annotations

import hashlib
from collections.abc import Callable

from flask import Flask, Response, g, jsonify

from .alerts import Alerts
from .contracts import CardFeed, checked
from .http_input import RequestError, read_body, read_text
from .satellite import SatelliteModel
from .store import Item, RecordStore

TITLES = {"HOLD_REVIEW": "{0} is on hold. What should happen next?",
          "HANDOFF_WAITING": "{0} is ready. Approve the referral?",
          "CHALLENGER_CONCERN": "The second check raised a concern on {0}. Review it?",
          "ALERT": "A new model version was pushed. Review it?"}
KINDS = {"CASE_HELD": "HOLD_REVIEW", "CASE_WAITING": "HANDOFF_WAITING"}


def _from_alert(alert: dict) -> dict:
    kind = KINDS.get(alert["kind"], "ALERT")
    return {"id": alert["id"], "kind": kind, "title": TITLES[kind].format(alert["source"]), "detail": alert["message"],
            "case_id": alert["source"] if kind != "ALERT" else None, "review_id": None,
            "hold": kind == "HOLD_REVIEW", "created_at": alert["created_at"]}


def concern_card(review: dict, at: str) -> dict | None:
    """The challenger agent's concern, as a question for a person."""
    concern = review["concern"]
    if not concern or concern["code"] == "NONE":
        return None
    return {"id": hashlib.sha256(f"concern:{review['review_id']}".encode()).hexdigest()[:16], "kind": "CHALLENGER_CONCERN",
            "title": TITLES["CHALLENGER_CONCERN"].format(review["case_id"]), "detail": concern["text"],
            "case_id": review["case_id"], "review_id": review["review_id"], "hold": True, "created_at": at}


def register(app: Flask, alerts: Alerts, scenes: SatelliteModel, store: RecordStore, scope: Callable[[], str],
             count: Callable[[str], None]) -> None:
    def waiting() -> list[dict]:
        found = alerts.waiting(scenes.status(), scenes.config["hugging_face"], scope())
        shown = [_from_alert(item) for item in found if item["needs_person"]]
        session = g.get("session") or {"cards": {}, "decided": set()}
        shown += [card for review_id, card in session["cards"].items() if review_id not in session["decided"]]
        seen = {row.item_key for row in store.rows("acknowledgement", scope())}
        return [card for card in shown if card["id"] not in seen]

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
        store.append(scope(), Item("card", card_id, card),
                     Item("acknowledgement", card_id, {"card_id": card_id, "case_id": card["case_id"], "hold": card["hold"]}))
        count("card.acknowledged")
        return show_cards()
