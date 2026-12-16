"""A2A 1.0 cards and messages for each agent."""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

from flask import Flask, Response, jsonify, request
from pydantic import SecretStr, ValidationError

from hydroshield.agent_card import checked_card

from .contracts import AGENTS, CONTRACTS, REPLIES, AgentRequest, checked, describe, read
from .crew import AgentInputError, Crew, evidence_agent
from .http_input import RequestError, read_body
from .scopes import limits, reads_and_returns
from .tool_agents import Desk


def register(app: Flask, crew: Crew, key: Callable[[], SecretStr | None], spend: Callable[[], None],
             run_review: Callable[[str, str], dict]) -> None:
    @app.get("/api/contracts")
    def contracts() -> Response:
        """List every typed message with its JSON Schema."""
        return jsonify(contracts=[describe(name) for name in CONTRACTS])

    @app.get("/api/contracts/<name>")
    def contract(name: str) -> Response:
        if name not in CONTRACTS:
            raise RequestError(404, "Unknown contract.")
        return jsonify(describe(name))

    @app.get("/agents/<agent>/.well-known/agent-card.json")
    def card(agent: str) -> Response:
        if agent not in AGENTS:
            raise RequestError(404, "Unknown agent.")
        title, role, _ = AGENTS[agent]
        return jsonify(checked_card({
            "name": f"HydroShield {title}", "description": f"{role} {limits(agent)}", "version": "1.0.0",
            "supportedInterfaces": [{"url": f"{request.host_url}agents/{agent}",
                                     "protocolBinding": "HTTP+JSON", "protocolVersion": "1.0"}],
            "capabilities": {"streaming": False, "pushNotifications": False, "extendedAgentCard": False},
            "defaultInputModes": ["application/json"], "defaultOutputModes": ["application/json"],
            "skills": [{"id": agent, "name": title, "description": reads_and_returns(agent), "tags": ["synthetic", "advisory"],
                        "examples": ['{"case_id": "INTAKE-01"}']}],
        }))

    @app.post("/agents/<agent>/message:send")
    def send(agent: str) -> Response:
        if agent not in AGENTS:
            raise RequestError(404, "Unknown agent.")
        if request.headers.get("A2A-Version") != "1.0":
            raise RequestError(400, "Use A2A-Version: 1.0.")
        body = read_body({"message", "configuration", "metadata"})
        try:
            task = read(AgentRequest, body).message.parts[0].data
        except ValidationError:
            raise RequestError(400, "Send one ROLE_USER message with one JSON data part: case_id, question or action.") from None
        case_id, question = task.case_id.strip(), task.question.strip()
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
                raise RequestError(503, "This agent needs an OpenRouter, Gemini or DeepSeek key.")
            evidence, _ = crew.gather(case_id)
            if agent == "challenger" and task.action is None:
                raise RequestError(400, "Name the action to check.")
            spend()
            if agent == "challenger" and task.action.value not in evidence["allowed_actions"]:
                raise AgentInputError("That action is not permitted for this case.")
            desk = Desk(evidence)  # An outside caller gets the case tools only: no memory and no scenarios.
            choice = (crew.ai.triage(key(), desk, question) if agent == "triage"
                      else crew.ai.challenge(key(), desk, task.action.value))
            answer = {**choice.model_dump(mode="json"), "usage": desk.usage()}
        reply = jsonify({"message": {
            "messageId": uuid4().hex, "contextId": uuid4().hex, "role": "ROLE_AGENT",
            "parts": [{"data": checked(REPLIES[agent], answer), "mediaType": "application/json"}],
        }})
        reply.mimetype = "application/a2a+json"
        reply.headers["A2A-Version"] = "1.0"
        return reply
