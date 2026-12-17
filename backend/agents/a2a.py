"""Agent cards, messages and tasks in the A2A 1.0 format. Not a full A2A server: it has no task list, streaming or push.

A single agent answers with a message. The review coordinator answers with a task, because its run waits for a person."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import NoReturn
from uuid import uuid4

from flask import Flask, Response, g, jsonify, request
from pydantic import SecretStr, ValidationError

from hydroshield.agent_card import checked_card

from .a2a_format import problem, task
from .contracts import AGENTS, CONTRACTS, REPLIES, AgentRequest, checked, describe, read
from .crew import AgentInputError, Crew, evidence_agent
from .http_input import RequestError, read_body
from .scopes import limits, reads_and_returns
from .tool_agents import Desk

A2A_PATH = re.compile(r"/agents/[a-z]+/(message:[a-z]+|tasks(/.*)?)")


def register(app: Flask, crew: Crew, key: Callable[[], SecretStr | None], spend: Callable[[], None],
             run_review: Callable[[str, str], dict], talk: Callable[[str], dict]) -> None:
    @app.after_request
    def a2a_reply(reply: Response) -> Response:
        """Give the A2A routes the version header, the media type and the error form of the specification."""
        if not A2A_PATH.fullmatch(request.path):
            return reply
        body = reply.get_json(silent=True)
        if reply.status_code >= 400 and isinstance(body, dict) and isinstance(body.get("error"), str):
            reply.set_data(app.json.dumps(problem(reply.status_code, body["error"], g.get("a2a_reason", "INVALID_REQUEST"))))
        reply.mimetype = "application/a2a+json"
        reply.headers["A2A-Version"] = "1.0"
        return reply

    def stop(status: int, text: str, reason: str) -> NoReturn:
        g.a2a_reason = reason
        raise RequestError(status, text)

    def version(agent: str) -> None:
        if agent not in AGENTS:
            raise RequestError(404, "Unknown agent.")
        if request.headers.get("A2A-Version") != "1.0":
            stop(400, "Use A2A-Version: 1.0.", "VERSION_NOT_SUPPORTED")

    def run_task(agent: str, run_id: str) -> dict:
        """The task of a run that this caller started. Anybody else gets the same answer as for an unknown one."""
        if agent == "review":
            try:
                return task(talk(run_id))
            except RequestError:
                pass
        stop(404, "No task with that ID.", "TASK_NOT_FOUND")

    @app.get("/api/runs/<trace_id>/a2a")
    def run_as_task(trace_id: str) -> Response:
        """The conversation of a run as one A2A task."""
        return jsonify(task(talk(trace_id)))

    @app.get("/agents/<agent>/tasks/<run_id>")
    def get_task(agent: str, run_id: str) -> Response:
        version(agent)
        return jsonify(run_task(agent, run_id))

    @app.post("/agents/<agent>/tasks/<run_id>:cancel")
    def cancel_task(agent: str, run_id: str) -> Response:
        version(agent)
        run_task(agent, run_id)
        stop(400, "A review cannot be canceled. A person decides it on the page.", "TASK_NOT_CANCELABLE")

    @app.get("/agents/<agent>/tasks")
    @app.post("/agents/<agent>/message:stream")
    def unsupported(agent: str) -> Response:
        version(agent)
        stop(400, "This agent has no task list and no streaming.", "UNSUPPORTED_OPERATION")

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
        version(agent)
        body = read_body({"message", "configuration", "metadata"})
        try:
            sent = read(AgentRequest, body).message
        except ValidationError:
            raise RequestError(400, "Send one ROLE_USER message with one JSON data part: case_id, question or action.") from None
        if sent.taskId is not None:
            run_task(agent, sent.taskId)
            stop(400, "A person decides a waiting review on the page, not through a message.", "UNSUPPORTED_OPERATION")
        wanted = sent.parts[0].data
        case_id, question = wanted.case_id.strip(), wanted.question.strip()
        if agent == "evidence":
            answer = evidence_agent(case_id)
        elif agent == "satellite":
            answer = crew.satellite_agent(case_id)
        elif agent == "vision":
            answer = crew.vision_agent()
        elif agent == "review":
            # The case is the context of its runs, so another name for it cannot be kept.
            if sent.contextId not in (None, case_id):
                stop(400, "Leave `contextId` out, or send the case ID.", "INVALID_REQUEST")
            return jsonify(task=task(talk(run_review(case_id, question)["review_id"])))
        else:
            if not key():
                raise RequestError(503, "This agent needs an OpenRouter, Gemini or Groq key.")
            evidence, _ = crew.gather(case_id)
            if agent == "challenger" and wanted.action is None:
                raise RequestError(400, "Name the action to check.")
            spend()
            if agent == "challenger" and wanted.action.value not in evidence["allowed_actions"]:
                raise AgentInputError("That action is not permitted for this case.")
            desk = Desk(evidence)  # An outside caller gets the case tools only: no memory and no scenarios.
            choice = (crew.ai.triage(key(), desk, question) if agent == "triage"
                      else crew.ai.challenge(key(), desk, wanted.action.value))
            answer = {**choice.model_dump(mode="json"), "usage": desk.usage()}
        return jsonify({"message": {
            "messageId": uuid4().hex, "contextId": sent.contextId or uuid4().hex, "role": "ROLE_AGENT",
            "parts": [{"data": checked(REPLIES[agent], answer), "mediaType": "application/json"}],
        }})
