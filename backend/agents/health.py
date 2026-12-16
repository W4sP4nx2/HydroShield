"""GET /health and GET /ready for the agent service. No AI provider is called."""

from __future__ import annotations

from flask import Flask, Response, jsonify

from hydroshield.health import check, health, readiness

from .contracts import CONTRACTS, describe
from .crew import Crew
from .knowledge import Knowledge
from .satellite import SatelliteModel
from .store import RecordStore


def register(app: Flask, crew: Crew, scenes: SatelliteModel, library: Knowledge,
             store: RecordStore) -> None:
    def contracts() -> str:
        return f"{len([describe(name) for name in CONTRACTS])} typed messages loaded."

    def hydro() -> str:
        status = library.status()
        return f"Qdrant loaded with {status['passages']} scenario passages, revision {status['revision']}."

    def flood() -> str:
        status = scenes.status()
        if status["status"] == "UNAVAILABLE" or not status["scenes"]:
            raise RuntimeError("not loaded")
        return f"Research model loaded, SHA-256 {status['sha256'][:12]}, {len(status['scenes'])} scenes."

    def model_service() -> str:
        status = crew.vision_agent()["status"]
        if status in ("UNREACHABLE", "INVALID_RESPONSE"):
            raise RuntimeError("not reached")
        return f"Camera model service answered: {status}."

    @app.get("/health")
    def agents_health() -> Response:
        return jsonify(health("agents").model_dump())

    @app.get("/ready")
    def agents_ready() -> tuple[Response, int]:
        answer = readiness("agents", [
            check("agents", lambda: "The agent service answered.", "The agent service did not answer."),
            check("contracts", contracts, "The typed messages could not be loaded."),
            check("hydro_search", hydro, "The Hydro search index is not loaded."),
            check("flood_model", flood, "The flood model or its scenes are not loaded."),
            check("record_store", lambda: f"{store.name} answered with {store.count()} records.",
                  "The record store did not answer."),
            check("model_service", model_service, "The camera model service did not answer. Cases still run.",
                  required=False),
        ])
        return jsonify(answer.model_dump()), 200 if answer.status == "READY" else 503
