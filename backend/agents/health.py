"""GET /health and GET /ready for the agent service. No AI provider is called."""

from __future__ import annotations

import os

from flask import Flask, Response, jsonify

from hydroshield.health import check, health, readiness

from .contracts import CONTRACTS, describe
from .crew import Crew
from .knowledge import Knowledge
from .satellite import SatelliteModel
from .shared import VisitorStore
from .store import RecordLog


def records_note(store: RecordLog, hosted: bool) -> str:
    """What a visitor should know about how long records last."""
    if not hosted or store.name == "Postgres":
        return ""
    return "Demo records on this site are temporary. They may be lost when the database or the site restarts."


def register(app: Flask, crew: Crew, scenes: SatelliteModel, library: Knowledge,
             store: RecordLog) -> None:
    def contracts() -> str:
        return f"{len([describe(name) for name in CONTRACTS])} typed messages loaded."

    def hydro() -> str:
        status = library.status()
        return f"Qdrant loaded with {status['passages']} passages, revision {status['revision']}."

    def flood() -> str:
        status = scenes.status()
        if status["status"] == "UNAVAILABLE" or not status["scenes"]:
            raise RuntimeError("not loaded")
        if os.getenv("HYDROSHIELD_CLUSTER") == "1":
            return f"Worker results verified for {len(status['scenes'])} scenes."
        return f"Research model loaded, SHA-256 {status['sha256'][:12]}, {len(status['scenes'])} scenes."

    def model_service() -> str:
        status = crew.vision_agent()["status"]
        if status in ("UNREACHABLE", "INVALID_RESPONSE"):
            raise RuntimeError("not reached")
        return f"Camera model service answered: {status}."

    def records() -> str:
        if isinstance(store, VisitorStore):
            return store.status()[0]
        kept = "kept for good" if store.name == "Postgres" or not os.getenv("VERCEL") else "temporary on this site"
        return f"{store.name} answered with {store.count()} records, tables at version {store.version}. Records are {kept}."

    @app.get("/health")
    def agents_health() -> Response:
        return jsonify(health("agents").model_dump())

    @app.get("/ready")
    def agents_ready() -> tuple[Response, int]:
        answer = readiness("agents", [
            check("agents", lambda: "The agent service answered.", "The agent service did not answer."),
            check("contracts", contracts, "The typed messages could not be loaded."),
            check("hydro_search", hydro, "The Hydro search index is not loaded."),
            check("flood_model", flood, "The flood model or its scenes are not loaded.",
                  required=os.getenv("HYDROSHIELD_CLUSTER") != "1"),
            check("record_store", records, "The record store did not answer."),
            check("model_service", model_service, "The camera model service did not answer. Cases still run.",
                  required=False),
        ])
        return jsonify(answer.model_dump()), 200 if answer.status == "READY" else 503
