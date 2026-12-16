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
        marked, decided = labels(), {body["review_id"]: body["decision"] for body in bodies("receipt")}
        shown = [{**{name: run[name] for name in ("trace_id", "case_id", "finished_at", "mode", "effort", "action", "hold", "tokens")},
                  "decision": decided.get(run["trace_id"]), "label": marked.get(run["trace_id"], {}).get("label"),
                  "reason": marked.get(run["trace_id"], {}).get("reason")} for run in bodies("run")[:-SHOWN - 1:-1]]
        return jsonify(checked(RunFeed, {"runs": shown, "labelled": len(marked), "failures": failures(list(marked.values()))}))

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
