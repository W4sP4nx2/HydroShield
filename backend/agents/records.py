"""Record a human decision, export receipts and handoffs, and check the record log."""

from __future__ import annotations

import csv
import io
import json
import os
import re
from collections.abc import Callable
from datetime import date, datetime, timezone

from flask import Flask, Response, jsonify, request
from pydantic import ValidationError

from hydroshield.roles import Permission, RoleRefused

from .access import current_role, require
from . import team
from .alerts import secret_matches
from .contracts import DecisionRequest, StoreCheck, checked, read
from .flow import AlreadyDecided, Flow, RunNotFound
from .http_input import RequestError, read_body, read_text
from .store import KINDS, RecordLog, StoreUnavailable, verify

EXPORTS = {"receipts": "receipt", "handoffs": "handoff"}
FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _day(name: str) -> str | None:
    value = request.args.get(name)
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise RequestError(400, f"`{name}` must be a date such as 2026-12-16.") from None


def _cell(value: object) -> str:
    """Write one CSV cell. A leading quote stops a spreadsheet from running typed text as a formula."""
    text = "; ".join(map(str, value)) if isinstance(value, list) else "" if value is None else str(value)
    return f"'{text}" if text.startswith(FORMULA) else text


def _csv(kind: str, rows: list[dict]) -> str:
    stream = io.StringIO()
    writer = csv.DictWriter(stream, ["row", *KINDS[kind].model_fields, "previous_row_sha256", "row_sha256"])
    writer.writeheader()
    writer.writerows({name: _cell(value) for name, value in row.items()} for row in rows)
    return stream.getvalue()


def _allow_export(hosted: bool) -> None:
    """Receipts hold typed names. A hosted site needs a token, and has no export until one is set."""
    if not hosted:
        return
    expected = os.getenv("HYDROSHIELD_EXPORT_TOKEN")
    if not expected:
        raise RequestError(403, "Exports are turned off on this site.")
    if not secret_matches(request.headers.get("Authorization"), f"Bearer {expected}"):
        raise RequestError(401, "Exports need the export token.")


def register(app: Flask, store: RecordLog, flow: Flow, scope: Callable[[], str], tenant: str, hosted: bool, count: Callable[[str], None],
             spend: Callable[[], None]) -> None:
    @app.errorhandler(StoreUnavailable)
    def unavailable(error: StoreUnavailable) -> tuple[Response, int]:
        return jsonify(error=str(error)), 503

    def note(review_id: object, reason: str, attempted: str, status: int) -> None:
        """Show a refused attempt in the conversation of the run, when it is this visitor's run."""
        try:
            result = flow.saved_result(review_id, scope()) if isinstance(review_id, str) and re.fullmatch(r"[0-9a-f]{32}", review_id) else None
        except RunNotFound:
            return
        if result:
            team.refused(store, scope(), result, reason, current_role(), attempted, status)

    @app.post("/api/decision")
    def decide() -> Response:
        spend()
        data = read_body({"review_id", "decision", "reviewer", "hold"})  # `hold` is read only to refuse it.
        if "hold" in data:
            note(data.get("review_id"), "HOLD_RELEASE", "RELEASE_HOLD", 400)
            raise RequestError(400, "A decision cannot change a hold. Only new evidence can.")
        review_id, reviewer = read_text(data, "review_id", 32), read_text(data, "reviewer", 40)
        try:
            read(DecisionRequest, {**data, "review_id": review_id, "reviewer": reviewer})
        except ValidationError as error:
            if error.errors()[0]["loc"] == ("decision",):
                raise RequestError(400, "Choose APPROVE or REJECT.") from None
            raise RequestError(400, "Use letters, numbers, spaces, dots or dashes for the reviewer.") from None
        try:
            role = require(Permission(data["decision"].lower()))
        except RoleRefused as error:
            note(review_id, "WRONG_ROLE", data["decision"], error.status)
            raise
        try:
            # The run has waited at its person step, in the database, so any copy of this service can take the decision.
            record = flow.decide(review_id, {"decision": data["decision"], "role": role, "reviewer": reviewer,
                                             "at": datetime.now(timezone.utc).isoformat()}, scope())
        except RunNotFound:
            raise RequestError(404, "This review has expired. Run it again.") from None
        except AlreadyDecided:
            note(review_id, "ALREADY_DECIDED", data["decision"], 409)
            raise RequestError(409, "A decision is already recorded for this review.") from None
        count(f"human.{data['decision']}")
        return jsonify(record)

    @app.get("/api/exports/verify")
    def verify_log() -> Response:
        """Only counts and hashes are returned, so this needs no token."""
        rows, saved = request.args.get("rows"), request.args.get("sha256")
        if (rows is None) != (saved is None) or (rows is not None and not (
                re.fullmatch(r"[1-9]\d{0,8}", rows) and re.fullmatch(r"[0-9a-f]{64}", saved))):
            raise RequestError(400, "Send both `rows` and `sha256` from an earlier check, or neither.")
        return jsonify(checked(StoreCheck, verify(store, int(rows) if rows else None, saved)))

    @app.get("/api/exports/<name>")
    def export(name: str) -> Response:
        _allow_export(hosted)
        require(Permission.EXPORT)
        kind, style = EXPORTS.get(name), request.args.get("format", "json")
        if kind is None or style not in ("csv", "json"):
            raise RequestError(404 if kind is None else 400, "Export receipts or handoffs, as csv or json.")
        start, end = _day("from"), _day("to")
        if start and end and start > end:
            raise RequestError(400, "`from` must not be after `to`.")
        rows = [{"row": row.seq, **json.loads(row.body), "previous_row_sha256": row.previous_sha256,
                 "row_sha256": row.row_sha256} for row in store.rows(kind, start=start, end=end, tenant=tenant)]
        reply = (Response(_csv(kind, rows), mimetype="text/csv") if style == "csv"
                 else jsonify({"export": name, "from": start, "to": end, "rows": rows}))
        reply.headers["Content-Disposition"] = f'attachment; filename="hydroshield-{name}.{style}"'
        count(f"export.{name}")
        return reply
