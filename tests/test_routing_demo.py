from copy import deepcopy
from pathlib import Path
import sqlite3
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.intake_demo import create_app
from backend.pilot_dashboard import pilot_scenarios
from backend.routing_demo import A2A_ROOT, ROUTING_ROOT

ORIGIN = "http://127.0.0.1:8765"
POST = {"Origin": ORIGIN}
A2A_POST = {
    **POST,
    "A2A-Version": "1.0",
    "Content-Type": "application/a2a+json",
}


def registered_case(case_id):
    fixture = Path("configs/water_workflow_pilot.synthetic.json")
    registered = pilot_scenarios(fixture)["matched"]["case_drilldown"]["cases"]
    return next(row for row in registered if row["case_id"] == case_id)


def message_for(case_id):
    case = registered_case(case_id)
    return {
        "message": {
            "messageId": str(uuid4()),
            "role": "ROLE_USER",
            "parts": [
                {
                    "data": {
                        "schema_version": 1,
                        "purpose": "REVIEW_MISSED_ROUTE",
                        "case_id": case_id,
                        "matched_cohort_sha256": case["matched_cohort_sha256"],
                        "case_evidence_sha256": case["case_evidence_sha256"],
                    }
                }
            ],
        }
    }


def audit_count(path):
    with sqlite3.connect(path.with_suffix(".routing.sqlite3")) as connection:
        return connection.execute("SELECT COUNT(*) FROM audit_records").fetchone()[0]


def send(client, case_id):
    response = client.post(A2A_ROOT + "/message:send", headers=A2A_POST, json=message_for(case_id))
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/a2a+json"
    task = response.json()["task"]
    finding = task["artifacts"][0]["parts"][0]["data"]
    assert task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert finding["ticket"]["case_id"] == case_id
    assert finding["ticket"]["case_evidence_sha256"] == registered_case(case_id)["case_evidence_sha256"]
    assert finding["evidence"]["pilot"]["independently_missed"] is True
    assert finding["outcome"] == "HUMAN_REVIEW_REQUIRED"
    return task


def case_path(case_id):
    return f"{ROUTING_ROOT}/cases/{case_id}"


def proposal(client, case_id, expected_state):
    state = client.get(case_path(case_id)).json()
    assert state["state"] == expected_state
    return {"proposal_sha256": state["proposal_sha256"]}


def test_typed_handoff_rejects_out_of_scope_and_changed_references(tmp_path):
    app = create_app(tmp_path / "demo.sqlite3")
    with TestClient(app, base_url=ORIGIN) as client:
        target = A2A_ROOT + "/message:send"
        payload = message_for("PILOT-7")
        payload["configuration"] = {
            "acceptedOutputModes": ["application/json"],
            "returnImmediately": True,
        }
        assert client.post(target, headers=A2A_POST, json=payload).status_code == 401
        assert "HttpOnly" in client.get("/").headers["set-cookie"]
        discovery = client.get(A2A_ROOT + "/.well-known/agent-card.json")
        assert discovery.headers["cache-control"] == "no-store"
        card = discovery.json()
        assert card["supportedInterfaces"] == [
            {
                "url": ORIGIN + A2A_ROOT,
                "protocolBinding": "HTTP+JSON",
                "protocolVersion": "1.0",
            }
        ]
        assert client.post(target, headers=POST, json=payload).status_code == 400
        assert (
            client.post(
                target,
                headers={**A2A_POST, "Origin": "http://different.invalid"},
                json=payload,
            ).status_code
            == 403
        )
        assert client.post(target, headers=A2A_POST, json=message_for("PILOT-5")).status_code == 404
        for field in ("matched_cohort_sha256", "case_evidence_sha256"):
            changed = deepcopy(payload)
            changed["message"]["parts"][0]["data"][field] = "0" * 64
            assert client.post(target, headers=A2A_POST, json=changed).status_code == 409
        payload["message"]["parts"][0]["data"]["confirmed"] = True
        assert client.post(target, headers=A2A_POST, json=payload).status_code == 422
        assert client.get(case_path("PILOT-7")).json() == {"state": "NOT_SENT"}


def test_sdk_send_configuration_returns_same_terminal_task_without_approval(tmp_path):
    state_path = tmp_path / "demo.sqlite3"
    case_id = "PILOT-7"
    target = A2A_ROOT + "/message:send"
    with TestClient(create_app(state_path), base_url=ORIGIN) as client:
        client.get("/")
        configured_tasks = []
        for return_immediately in (True, False):
            payload = message_for(case_id)
            payload["configuration"] = {
                "acceptedOutputModes": ["application/json"],
                "returnImmediately": return_immediately,
                "historyLength": 0,
            }
            payload["message"]["parts"][0]["mediaType"] = "application/json"
            response = client.post(target, headers=A2A_POST, json=payload)
            assert response.status_code == 200, response.text
            assert response.headers["content-type"] == "application/a2a+json"
            task = response.json()["task"]
            assert task["status"]["state"] == "TASK_STATE_COMPLETED"
            assert task["artifacts"][0]["parts"][0]["mediaType"] == "application/json"
            assert "history" not in task
            configured_tasks.append(task)

        unconfigured_task = send(client, case_id)
        assert configured_tasks == [unconfigured_task, unconfigured_task]
        digest = proposal(client, case_id, "AWAITING_HUMAN_APPROVAL")
        rejected = client.post(case_path(case_id) + "/commit", headers=POST, json=digest)
        assert rejected.status_code == 409
        assert audit_count(state_path) == 0


@pytest.mark.parametrize(
    ("configuration", "media_type", "status", "reason"),
    [
        pytest.param(
            {"acceptedOutputModes": ["text/plain"]},
            None,
            "INVALID_ARGUMENT",
            "CONTENT_TYPE_NOT_SUPPORTED",
            id="unsupported-output",
        ),
        pytest.param(
            {"taskPushNotificationConfig": {"url": "https://example.invalid/push"}},
            None,
            "FAILED_PRECONDITION",
            "PUSH_NOTIFICATION_NOT_SUPPORTED",
            id="push-notifications",
        ),
        pytest.param(
            {},
            "text/plain",
            "INVALID_ARGUMENT",
            "CONTENT_TYPE_NOT_SUPPORTED",
            id="unsupported-input",
        ),
    ],
)
def test_sdk_unsupported_send_configuration_has_typed_error(
    tmp_path,
    configuration,
    media_type,
    status,
    reason,
):
    state_path = tmp_path / "demo.sqlite3"
    case_id = "PILOT-7"
    with TestClient(create_app(state_path), base_url=ORIGIN) as client:
        client.get("/")
        payload = message_for(case_id)
        payload["configuration"] = configuration
        if media_type is not None:
            payload["message"]["parts"][0]["mediaType"] = media_type
        response = client.post(A2A_ROOT + "/message:send", headers=A2A_POST, json=payload)
        assert response.status_code == 400, response.text
        assert response.headers["content-type"] == "application/a2a+json"
        error = response.json()["error"]
        assert error["code"] == 400
        assert error["status"] == status
        assert error["details"] == [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": reason,
                "domain": "a2a-protocol.org",
            }
        ]
        assert client.get(case_path(case_id)).json() == {"state": "NOT_SENT"}
        assert audit_count(state_path) == 0


def test_each_audit_write_requires_separately_confirmed_human_approval(tmp_path):
    state_path = tmp_path / "demo.sqlite3"
    app = create_app(state_path)
    with TestClient(app, base_url=ORIGIN) as client:
        client.get("/")
        first = send(client, "PILOT-7")
        second = send(client, "PILOT-8")
        assert first["id"] != second["id"]
        assert first["contextId"] == second["contextId"]
        assert send(client, "PILOT-7") == first
        task_url = A2A_ROOT + "/tasks/" + first["id"]
        assert client.get(task_url, headers={"A2A-Version": "1.0"}).json() == first
        with TestClient(app, base_url=ORIGIN) as other:
            other.get("/")
            assert other.get(task_url, headers={"A2A-Version": "1.0"}).status_code == 404
            assert other.get(case_path("PILOT-7")).json() == {"state": "NOT_SENT"}

        proposals = {
            case_id: proposal(client, case_id, "AWAITING_HUMAN_APPROVAL") for case_id in ("PILOT-7", "PILOT-8")
        }
        for case_id, expected in proposals.items():
            rejected = client.post(case_path(case_id) + "/commit", headers=POST, json=expected)
            assert rejected.status_code == 409
            assert "human approval is required" in rejected.json()["detail"]
        assert audit_count(state_path) == 0

        approval_path = case_path("PILOT-7") + "/approve"
        assert (
            client.post(
                approval_path,
                headers=POST,
                json={**proposals["PILOT-7"], "confirmed": False},
            ).status_code
            == 422
        )
        assert (
            client.post(
                approval_path,
                headers=POST,
                json={**proposals["PILOT-8"], "confirmed": True},
            ).status_code
            == 409
        )
        refused = client.post(approval_path, headers=POST, json={**proposals["PILOT-7"], "confirmed": True})
        assert refused.status_code == 401  # Nobody has signed in yet.
        assert client.post("/demo/session", headers=POST, json={"account": "demo-supervisor"}).status_code == 200
        approval = client.post(
            approval_path,
            headers=POST,
            json={**proposals["PILOT-7"], "confirmed": True},
        )
        assert approval.status_code == 200
        assert approval.json()["approved_by"] == "demo-duty-supervisor"
        assert "approval_receipt" not in approval.json()
        assert audit_count(state_path) == 0
        proposal(client, "PILOT-7", "APPROVED")
        proposal(client, "PILOT-8", "AWAITING_HUMAN_APPROVAL")
        cookies = dict(client.cookies)

    # The approval stays server-side and is recovered across an app restart.
    with TestClient(create_app(state_path), base_url=ORIGIN, cookies=cookies) as client:
        first_commit = client.post(case_path("PILOT-7") + "/commit", headers=POST, json=proposals["PILOT-7"])
        assert first_commit.status_code == 200
        assert first_commit.json()["committed_by"] == "demo-audit-recorder"
        assert "PILOT-7" in first_commit.json()["record"]["evidence_ids"]
        retry = client.post(case_path("PILOT-7") + "/commit", headers=POST, json=proposals["PILOT-7"])
        assert retry.json()["record_hash"] == first_commit.json()["record_hash"]
        assert audit_count(state_path) == 1

        second_path = case_path("PILOT-8")
        assert client.post(second_path + "/commit", headers=POST, json=proposals["PILOT-8"]).status_code == 409
        assert (
            client.post(
                second_path + "/approve",
                headers=POST,
                json={**proposals["PILOT-8"], "confirmed": True},
            ).status_code
            == 200
        )
        assert audit_count(state_path) == 1
        second_commit = client.post(second_path + "/commit", headers=POST, json=proposals["PILOT-8"])
        assert second_commit.status_code == 200
        assert second_commit.json()["previous_hash"] == first_commit.json()["record_hash"]
        assert audit_count(state_path) == 2


def test_routing_task_headers_and_errors_are_private(tmp_path):
    with TestClient(create_app(tmp_path / "routing.sqlite3"), base_url=ORIGIN) as client:
        client.get("/")
        path = A2A_ROOT + "/message:send"
        for version in (None, "0.3", "1.0, 0.3"):
            response = client.post(
                path, headers={**POST, **({"A2A-Version": version} if version else {})}, json=message_for("PILOT-7")
            )
            assert response.status_code == 400
            assert response.json()["error"]["details"][0]["reason"] == "VERSION_NOT_SUPPORTED"
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["a2a-version"] == "1.0"
        assert client.get(case_path("PILOT-7")).json() == {"state": "NOT_SENT"}
        response = client.post(path, headers=A2A_POST, json=message_for("PILOT-7"))
        assert response.status_code == 200
        url = A2A_ROOT + "/tasks/" + response.json()["task"]["id"]
        task = client.get(url, headers={"A2A-Version": "1.0"})
        bad = client.get(url, headers={"A2A-Version": "0.3"})
        malformed = client.post(path, headers=A2A_POST, json={"invalid": "do not reflect"})
        assert [task.status_code, bad.status_code, malformed.status_code] == [200, 400, 422]
        assert "do not reflect" not in malformed.text
        for r in (task, bad, response, malformed):
            assert r.headers["a2a-version"] == "1.0"
            assert r.headers["cache-control"] == "no-store"
            assert r.headers["content-type"] == "application/a2a+json"
