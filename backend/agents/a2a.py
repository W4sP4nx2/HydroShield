"""A2A 1.0 cards and messages for each agent."""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

from flask import Flask, Response, jsonify, request

from .crew import ACTIONS, AGENTS, Crew, evidence_agent
from .http_input import RequestError, read_body, read_text


def register(app: Flask, crew: Crew, key: Callable[[], str | None], spend: Callable[[], None],
             run_review: Callable[[str, str], dict]) -> None:
    @app.get("/agents/<agent>/.well-known/agent-card.json")
    def card(agent: str) -> Response:
        if agent not in AGENTS:
            raise RequestError(404, "Unknown agent.")
        title, role, _ = AGENTS[agent]
        return jsonify({
            "name": f"HydroShield {title}", "description": role, "version": "1.0.0",
            "supportedInterfaces": [{"url": f"{request.host_url}agents/{agent}",
                                     "protocolBinding": "HTTP+JSON", "protocolVersion": "1.0"}],
            "capabilities": {"streaming": False, "pushNotifications": False, "extendedAgentCard": False},
            "defaultInputModes": ["application/json"], "defaultOutputModes": ["application/json"],
            "skills": [{"id": agent, "name": title, "description": role, "tags": ["synthetic", "advisory"],
                        "examples": ['{"case_id": "INTAKE-01"}']}],
        })

    @app.post("/agents/<agent>/message:send")
    def send(agent: str) -> Response:
        if agent not in AGENTS:
            raise RequestError(404, "Unknown agent.")
        if request.headers.get("A2A-Version") != "1.0":
            raise RequestError(400, "Use A2A-Version: 1.0.")
        message = read_body({"message", "configuration"}).get("message")
        try:
            (part,) = message["parts"]
            data = part["data"]
            if message["role"] != "ROLE_USER" or not isinstance(data, dict):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise RequestError(400, "Send one ROLE_USER message with one JSON data part.") from None
        if not data.keys() <= {"case_id", "question", "action"}:
            raise RequestError(400, "The data part has unexpected fields.")
        case_id = read_text(data, "case_id", 40)
        question = read_text(data, "question", 300, required=False)
        if agent == "evidence":
            answer = evidence_agent(case_id)
        elif agent == "satellite":
            answer = crew.satellite_agent(case_id)
        elif agent == "vision":
            answer = crew.vision_agent()
        elif agent == "review":
            answer = run_review(case_id, question)
        else:
            if not key():
                raise RequestError(503, "This agent needs an OpenRouter or Gemini key.")
            evidence, _ = crew.gather(case_id)
            action = read_text(data, "action", 40) if agent == "challenger" else ""
            if agent == "challenger" and action not in ACTIONS:
                raise RequestError(400, "Unknown action.")
            spend()
            choice, usage = (crew.triage_agent(key(), evidence, question) if agent == "triage"
                             else crew.challenger_agent(key(), evidence, action))
            answer = {**choice.model_dump(), "usage": usage}
        reply = jsonify({"message": {
            "messageId": uuid4().hex, "contextId": uuid4().hex, "role": "ROLE_AGENT",
            "parts": [{"data": answer, "mediaType": "application/json"}],
        }})
        reply.mimetype = "application/a2a+json"
        reply.headers["A2A-Version"] = "1.0"
        return reply
