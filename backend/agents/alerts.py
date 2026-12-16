"""Read-only alert feed, and a Hugging Face webhook that can raise an alert but change nothing."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from flask import Flask, Response, jsonify, request

from backend.intake_rehearsal import evaluated_cases

from .crew import Crew, evidence_agent
from .http_input import RequestError
from .satellite import SCENE_DATE, SatelliteModel

MAX_REVISIONS = 20
REVISION = re.compile(r"[0-9a-f]{40}")
CASE_IDS = ("INTAKE-01", "INTAKE-02")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def secret_matches(sent: str | None, expected: str) -> bool:
    return hmac.compare_digest((sent or "").encode(), expected.encode())


class Alerts:
    """Pushed model revisions are kept in memory and in the state folder."""

    def __init__(self, state_dir: Path, ledger: Path) -> None:
        self._path, self._ledger = state_dir / "model-revisions.json", ledger
        self._lock = Lock()
        self._since: dict[str, str] = {}
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8"))
            self._revisions = {key: str(value) for key, value in saved.items() if REVISION.fullmatch(key)}
        except (OSError, ValueError, AttributeError):
            self._revisions = {}

    def receive(self, payload: object, pinned: dict) -> bool:
        """Record a push to the pinned repository. Return False when the event does not concern it."""
        if not isinstance(payload, dict):
            return False
        event, repo = payload.get("event"), payload.get("repo")
        if not isinstance(event, dict) or not isinstance(repo, dict) or not pinned["repo_id"]:
            return False
        revision = repo.get("headSha")
        if (event.get("scope") != "repo.content" or repo.get("name") != pinned["repo_id"]
                or repo.get("type") != "model" or not isinstance(revision, str)
                or not REVISION.fullmatch(revision) or revision == pinned["revision"]):
            return False
        with self._lock:
            if revision not in self._revisions:
                self._revisions[revision] = _now()
                while len(self._revisions) > MAX_REVISIONS:
                    del self._revisions[next(iter(self._revisions))]
                self._path.write_text(json.dumps(self._revisions), encoding="utf-8")
        return True

    def _decided(self) -> set[str]:
        try:
            lines = self._ledger.read_text(encoding="utf-8").splitlines()
            return {json.loads(line)["case_id"] for line in lines if line}
        except (OSError, ValueError, KeyError, TypeError):
            return set()  # An unreadable ledger leaves every alert open.

    def _cases(self, satellite: dict) -> list[dict]:
        decided, found = self._decided(), []
        for case_id in CASE_IDS:
            case = evidence_agent(case_id)
            held = case["state"] == "HELD"
            if held or case_id not in decided:
                found.append(dict(kind="CASE_HELD" if held else "CASE_WAITING", severity="warning",
                                  source=case_id, message=case["facts"]["C1"],
                                  created_at=evaluated_cases()[case_id]["expected_times"][-1],
                                  needs_person=case_id not in decided))
        if satellite["status"] != "UNAVAILABLE" and "SAT-02" in satellite["scenes"]:
            found.append(dict(kind="CASE_HELD", severity="info", source="SAT-02", created_at="2019-05-22",
                              message=f"Satellite scene from {SCENE_DATE} is on hold. The model is research only.",
                              needs_person="SAT-02" not in decided))
        return found

    def feed(self, satellite: dict, vision: dict, pinned: dict) -> list[dict]:
        found = self._cases(satellite)
        health = []
        if satellite["status"] == "UNAVAILABLE":
            health.append(("satellite-model", satellite["reason"]))
        if vision["status"] in ("UNREACHABLE", "INVALID_RESPONSE"):
            health.append(("flood-model-api", "The flood model service cannot be reached."))
        with self._lock:
            self._since = {name: self._since.get(name) or _now() for name, _ in health}
            found += [dict(kind="SERVICE", severity="info", source=name, message=message,
                           created_at=self._since[name], needs_person=False) for name, message in health]
            found += [dict(kind="MODEL_REVISION", severity="warning", source=revision[:12], created_at=at,
                           message="New model revision pushed. Review it before pinning.", needs_person=True)
                      for revision, at in self._revisions.items() if revision != pinned["revision"]]
        for item in found:
            item["id"] = hashlib.sha256(f"{item['kind']}:{item['source']}".encode()).hexdigest()[:16]
        return found


def register(app: Flask, crew: Crew, scenes: SatelliteModel, ledger: Path) -> None:
    alerts = Alerts(ledger.parent, ledger)

    @app.get("/api/alerts")
    def show_alerts() -> Response:
        items = alerts.feed(scenes.status(), crew.vision_agent(), scenes.config["hugging_face"])
        return jsonify(alerts=items, open=len(items), needs_person=sum(item["needs_person"] for item in items))

    @app.post("/api/hooks/huggingface")
    def model_pushed() -> tuple[Response, int]:
        """Raise an alert for a pushed revision. The pinned revision never changes here."""
        expected = os.getenv("HF_WEBHOOK_SECRET")
        if not expected:
            raise RequestError(503, "The Hugging Face webhook is not set up on this server.")
        if not secret_matches(request.headers.get("X-Webhook-Secret"), expected):
            raise RequestError(401, "The webhook secret is wrong.")
        try:
            payload = json.loads(request.get_data())
        except ValueError:
            raise RequestError(400, "The JSON could not be read.") from None
        recorded = alerts.receive(payload, scenes.config["hugging_face"])
        return jsonify(status="recorded" if recorded else "ignored"), 202
