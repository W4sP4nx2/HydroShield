"""A run in the data format of the A2A 1.0 specification: one Task with its Messages and Artifacts.

The case is the context, the run is the task, and each typed handoff is a data part. The review and the approved handoff are the results,
so they are artifacts. https://a2a-protocol.org/latest/specification/ defines the fields. configs/a2a has the schema that the tests use.
"""

from __future__ import annotations

from datetime import UTC, datetime

RESULTS = ("ReviewResult", "HandoffRecord")
PEOPLE = ("person", "receiver")
JSON = "application/json"


def _time(at: str) -> str:
    """UTC with milliseconds and a Z, the only form that the specification permits."""
    return datetime.fromisoformat(at).astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _about(message: dict) -> dict:
    return {"from": message["from_agent"], "to": message["to_agents"], "type": message["kind"], "sha256": message["fingerprint"],
            "createdAt": _time(message["created_at"])}


def artifact(message: dict) -> dict:
    return {"artifactId": message["id"], "name": message["kind"], "description": message["summary"],
            "parts": [{"data": message["payload"], "mediaType": JSON}], "metadata": _about(message)}


def message(item: dict) -> dict:
    return {"messageId": item["id"], "contextId": item["case_id"], "taskId": item["run_id"],
            "role": "ROLE_USER" if item["from_agent"] in PEOPLE else "ROLE_AGENT",
            "parts": [{"text": item["summary"], "mediaType": "text/plain"}, {"data": item["payload"], "mediaType": JSON}], "metadata": _about(item)}


def task(conversation: dict) -> dict:
    """The finished part of a run. It waits for input until a person decides."""
    found = conversation["messages"]
    reviewed = any(item["kind"] == "ReviewResult" for item in found)
    state = "TASK_STATE_INPUT_REQUIRED" if conversation["waiting"] else "TASK_STATE_COMPLETED" if reviewed else "TASK_STATE_WORKING"
    return {"id": conversation["run_id"], "contextId": conversation["case_id"],
            "status": {"state": state, "timestamp": _time(found[-1]["created_at"])},
            "artifacts": [artifact(item) for item in found if item["kind"] in RESULTS],
            "history": [message(item) for item in found if item["kind"] not in RESULTS],
            "metadata": {"engine": conversation["engine"], "executionMode": "SIMULATION"}}


def problem(status: int, text: str, reason: str) -> dict:
    """An error in the form of the HTTP binding, section 11.6."""
    name = {400: "INVALID_ARGUMENT", 404: "NOT_FOUND", 415: "INVALID_ARGUMENT", 429: "RESOURCE_EXHAUSTED", 503: "UNAVAILABLE"}.get(status, "INTERNAL")
    return {"error": {"code": status, "status": name, "message": text, "details": [
        {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason, "domain": "a2a-protocol.org"}]}}
