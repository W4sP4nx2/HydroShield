"""Read-only alert feed, and a Hugging Face webhook that can raise an alert but change nothing."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from flask import Flask, Response, jsonify, request
from pydantic import ValidationError

from hydroshield.roles import Permission, RoleId

from backend.intake_rehearsal import evaluated_cases
from backend.signal_cases import SIGNALS

from .access import current_role, require
from .contracts import AlertFeed, IntakeRecord, IntakeStep, ModelPush, Receipt, checked, read
from .crew import Crew, evidence_agent
from .http_input import RequestError, read_body
from .satellite import SCENE_DATE, SatelliteModel
from .store import Item, RecordLog, StoreUnavailable

MAX_REVISIONS = 20
REVISION = re.compile(r"[0-9a-f]{40}")
CASE_IDS = ("INTAKE-01", "INTAKE-02")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def secret_matches(sent: str | None, expected: str) -> bool:
    return hmac.compare_digest((sent or "").encode(), expected.encode())


class Alerts:
    """Pushed model revisions are kept in memory and in the state folder."""

    def __init__(self, state_dir: Path, store: RecordLog) -> None:
        self._path, self._store = state_dir / "model-revisions.json", store
        self._lock = Lock()
        self._since: dict[str, str] = {}
        self._written: set[tuple[str, str]] = set()
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8"))
            self._revisions = {key: str(value) for key, value in saved.items() if REVISION.fullmatch(key)}
        except (OSError, ValueError, AttributeError):
            self._revisions = {}

    def receive(self, payload: object, pinned: dict) -> bool:
        """Record a push to the pinned repository. Return False when the event does not concern it."""
        try:
            repo = read(ModelPush, payload).repo
        except ValidationError:
            return False
        revision = repo.headSha
        if not pinned["repo_id"] or repo.name != pinned["repo_id"] or revision == pinned["revision"]:
            return False
        with self._lock:
            if revision not in self._revisions:
                self._revisions[revision] = _now()
                while len(self._revisions) > MAX_REVISIONS:
                    del self._revisions[next(iter(self._revisions))]
                self._path.write_text(json.dumps(self._revisions), encoding="utf-8")
        return True

    def _decided(self, scope: str) -> set[str]:
        try:
            return {Receipt.model_validate_json(row.body).case_id for row in self._store.rows("receipt", scope)}
        except (StoreUnavailable, ValueError):
            return set()  # An unreadable or changed record leaves every alert open.

    def steps(self, scope: str) -> dict[str, str]:
        """The last step on the intake page for each case."""
        try:
            found = [IntakeRecord.model_validate_json(row.body) for row in self._store.rows("intake", scope)]
        except (StoreUnavailable, ValueError):
            return {}  # As above: when unsure, the alert stays open.
        return {item.case_id: item.step for item in found}

    def _cases(self, satellite: dict, scope: str) -> list[dict]:
        steps, found = self.steps(scope), []
        decided = self._decided(scope) | {case_id for case_id, step in steps.items() if step == "REFERRED"}
        for case_id in CASE_IDS:
            case = evidence_agent(case_id)
            held = case["state"] == "HELD"
            if held or case_id not in decided:
                acknowledged = steps.get(case_id) == "ACKNOWLEDGED"
                found.append(dict(kind="CASE_HELD" if held else "CASE_ACKNOWLEDGED" if acknowledged else "CASE_WAITING", severity="warning",
                                  source=case_id, message=case["facts"]["C1"],
                                  created_at=evaluated_cases()[case_id]["expected_times"][-1],
                                  needs_person=case_id not in decided))
        found += [dict(kind="CASE_HELD", severity="warning", source=case_id, message=evidence_agent(case_id)["facts"]["C1"],
                       created_at=signal.at, needs_person=case_id not in decided) for case_id, signal in SIGNALS.items()]
        if satellite["status"] != "UNAVAILABLE" and "SAT-02" in satellite["scenes"]:
            found.append(dict(kind="CASE_HELD", severity="info", source="SAT-02", created_at="2019-05-22",
                              message=f"Satellite scene from {SCENE_DATE} is on hold. The model is research only.",
                              needs_person="SAT-02" not in decided))
        return found

    def waiting(self, satellite: dict, pinned: dict, scope: str) -> list[dict]:
        """Cases and pushed model revisions. Each new one is also written to the record log."""
        with self._lock:
            pushed = [dict(kind="MODEL_REVISION", severity="warning", source=revision[:12], created_at=at,
                           message="New model revision pushed. Review it before pinning.", needs_person=True)
                      for revision, at in self._revisions.items() if revision != pinned["revision"]]
        return self._logged(self._cases(satellite, scope) + pushed)

    def _logged(self, found: list[dict]) -> list[dict]:
        for item in found:
            item["id"] = hashlib.sha256(f"{item['kind']}:{item['source']}".encode()).hexdigest()[:16]
        new = [item for item in found if (item["id"], item["created_at"]) not in self._written]
        if new:
            try:
                self._store.append("shared", *(
                    Item("alert", f"{item['id']}:{item['created_at']}", item) for item in new))
                self._written.update((item["id"], item["created_at"]) for item in new)
            except StoreUnavailable:
                pass  # Showing an alert matters more than logging it. The next request tries again.
        return found

    def services(self, satellite: dict, vision: dict) -> list[dict]:
        """Parts that do not answer. Nobody has to decide anything about them."""
        health = []
        if satellite["status"] == "UNAVAILABLE":
            health.append(("satellite-model", satellite["reason"]))
        if vision["status"] in ("UNREACHABLE", "INVALID_RESPONSE"):
            health.append(("camera-model", "The camera model service cannot be reached."))
        with self._lock:
            self._since = {name: self._since.get(name) or _now() for name, _ in health}
            services = [dict(kind="SERVICE", severity="info", source=name, message=message,
                           created_at=self._since[name], needs_person=False) for name, message in health]
        return self._logged(services)

    def feed(self, satellite: dict, vision: dict, pinned: dict, scope: str) -> list[dict]:
        return self.waiting(satellite, pinned, scope) + self.services(satellite, vision)


def register(app: Flask, crew: Crew, scenes: SatelliteModel, alerts: Alerts, scope: Callable[[], str], store: RecordLog, tenant: str) -> None:
    @app.get("/api/alerts")
    def show_alerts() -> Response:
        items = alerts.feed(scenes.status(), crew.vision_agent(), scenes.config["hugging_face"], scope())
        return jsonify(checked(AlertFeed, {
            "alerts": items, "open": len(items), "needs_person": sum(item["needs_person"] for item in items)}))

    @app.post("/api/intake")
    def intake_step() -> Response:
        """Let the alerts follow the intake page. A hold never ends here, because no evidence arrives here."""
        from hydroshield import cluster
        if cluster.enabled():
            # The transactional outbox owns these transitions. Never write from a browser relay.
            return show_alerts()
        try:
            step = read(IntakeStep, read_body({"case_id", "step"}))
        except ValidationError:
            raise RequestError(400, "Send INTAKE-01 or INTAKE-02 with OPEN, ACKNOWLEDGED or REFERRED. A case on hold can only be referred.") from None
        last = alerts.steps(scope()).get(step.case_id, "OPEN")
        refers = step.step == "REFERRED" or (step.step == "OPEN" and current_role() is RoleId.SUPERVISOR)
        role = require(Permission.REFER if refers else Permission.ACKNOWLEDGE)
        if (step.case_id, step.step, last) == ("INTAKE-01", "REFERRED", "OPEN"):
            raise RequestError(409, "Acknowledge the case first.")
        if step.step != last:
            store.append(scope(), Item("intake", f"{step.case_id}:{uuid.uuid4().hex}", {
                **step.model_dump(), "role": role.value, "tenant": tenant}))
        return show_alerts()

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
