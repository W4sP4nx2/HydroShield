"""Read run traces, continue a stopped run, and label runs good or bad."""

from __future__ import annotations

import json
import re
from collections.abc import Callable

from flask import Flask, Response, jsonify
from pydantic import ValidationError

from hydroshield.roles import Permission

from .access import require
from .contracts import checked, read
from .flow import RunNotFound, RunStopped
from .http_input import RequestError, read_body, read_text
from .run_contracts import LabelRequest, RunDetail, RunFeed
from .store import Item, RecordLog

SHOWN = 50
LABELS = "SELECT trace_id, MAX(position) AS newest FROM agent_labels WHERE scope = ? GROUP BY trace_id"  # The latest label counts.
FEED = f"""SELECT r.trace_id, r.case_id, r.finished_at, r.mode, r.effort, r.action, r.hold, r.tokens, d.decision, l.label, l.reason
  FROM agent_runs r LEFT JOIN agent_decisions d ON d.trace_id = r.trace_id AND d.scope = r.scope
  LEFT JOIN ({LABELS}) n ON n.trace_id = r.trace_id
  LEFT JOIN agent_labels l ON l.trace_id = n.trace_id AND l.position = n.newest
  WHERE r.scope = ? ORDER BY r.record_seq DESC LIMIT {SHOWN}"""
MARKED = f"""SELECT l.case_id, l.label, l.reason FROM agent_labels l
  JOIN ({LABELS}) n ON n.trace_id = l.trace_id AND n.newest = l.position ORDER BY l.position"""
TRACE_ID = re.compile(r"[0-9a-f]{32}")


def failures(labels: list[dict]) -> list[dict]:
    """Error analysis: group the bad runs by reason, the most frequent first."""
    groups: dict[str, list[str]] = {}
    for label in labels:
        if label["label"] == "BAD":
            groups.setdefault(label["reason"], []).append(label["case_id"])
    return [{"reason": reason, "runs": len(cases), "cases": sorted(set(cases))}
            for reason, cases in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))]


def register(app: Flask, store: RecordLog, scope: Callable[[], str], run_review: Callable[..., dict],
             count: Callable[[str], None]) -> None:
    def bodies(kind: str) -> list[dict]:
        return [json.loads(row.body) for row in store.rows(kind, scope())]

    def labels() -> dict[str, dict]:
        return {body["trace_id"]: body for body in bodies("label")}  # The latest label for a run counts.

    def find(trace_id: str) -> dict:
        run = next((body for body in bodies("run") if body["trace_id"] == trace_id), None)
        if run is None:
            raise RequestError(404, "Unknown run.")
        return run

    @app.errorhandler(RunNotFound)
    def unknown(error: RunNotFound) -> tuple[Response, int]:
        return jsonify(error="Unknown run."), 404

    @app.errorhandler(RunStopped)
    def stopped(error: RunStopped) -> tuple[Response, int]:
        count("run.stopped")
        return jsonify(error=str(error), trace_id=error.trace_id), 503

    @app.get("/api/runs")
    def feed() -> Response:
        mine = scope()
        shown = [{**run, "hold": bool(run["hold"])} for run in store.read(FEED, (mine, mine))]  # SQLite has no true or false.
        marked = store.read(MARKED, (mine,))
        return jsonify(checked(RunFeed, {"runs": shown, "labelled": len(marked), "failures": failures(marked)}))

    @app.get("/api/runs/<trace_id>")
    def detail(trace_id: str) -> Response:
        run = find(trace_id)
        decision = next((body["decision"] for body in bodies("receipt") if body["review_id"] == trace_id), None)
        return jsonify(checked(RunDetail, {"run": run, "decision": decision, "label": labels().get(trace_id)}))

    @app.post("/api/runs/<trace_id>/resume")
    def resume(trace_id: str) -> Response:
        """Continue a stopped run, or open a waiting one for a decision in this browser."""
        if not TRACE_ID.fullmatch(trace_id):
            raise RequestError(404, "Unknown run.")
        question = read_text(read_body({"question"}), "question", 300, required=False)
        return jsonify(run_review("", question, trace_id))

    @app.post("/api/runs/<trace_id>/label")
    def label(trace_id: str) -> Response:
        require(Permission.LABEL)
        run, data = find(trace_id), read_body({"label", "reason", "note"})
        try:
            choice = read(LabelRequest, data).model_dump(mode="json")
        except ValidationError:
            raise RequestError(400, "Choose GOOD, or BAD with one of the listed reasons.") from None
        earlier = sum(body["trace_id"] == trace_id for body in bodies("label"))
        item = {**choice, "trace_id": trace_id, "case_id": run["case_id"]}
        store.append(scope(), Item("label", f"{trace_id}:{earlier + 1}", item))
        count(f"label.{choice['label']}")
        return detail(trace_id)
