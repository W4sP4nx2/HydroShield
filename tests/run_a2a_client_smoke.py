"""Opt-in HTTP+JSON rehearsal using the official A2A client in a separate environment."""

import argparse
import asyncio
import json
import os
from importlib.metadata import version
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from a2a.client import A2ACardResolver, ClientCallContext, ClientConfig, create_client
from a2a.types.a2a_pb2 import (
    GetTaskRequest,
    Message,
    Part,
    ROLE_AGENT,
    ROLE_USER,
    SendMessageRequest,
    TASK_STATE_COMPLETED,
)
from a2a.utils.errors import TaskNotFoundError, VersionNotSupportedError
from google.protobuf.json_format import MessageToDict, ParseDict
from google.protobuf.struct_pb2 import Value

EXPECTED_SKILLS = {"vision-readiness", "public-satellite-context"}
ROUTING_ROOT = "/demo/routing-review"
DISABLED_ENDPOINTS = (
    ("POST", "/message:stream", "UNSUPPORTED_OPERATION"),
    ("POST", "/tasks/example:subscribe", "UNSUPPORTED_OPERATION"),
    ("GET", "/extendedAgentCard", "UNSUPPORTED_OPERATION"),
    ("POST", "/tasks/example/pushNotificationConfigs", "PUSH_NOTIFICATION_NOT_SUPPORTED"),
    ("GET", "/tasks/example/pushNotificationConfigs", "PUSH_NOTIFICATION_NOT_SUPPORTED"),
    ("GET", "/tasks/example/pushNotificationConfigs/config", "PUSH_NOTIFICATION_NOT_SUPPORTED"),
    ("DELETE", "/tasks/example/pushNotificationConfigs/config", "PUSH_NOTIFICATION_NOT_SUPPORTED"),
)


def message(skill: str) -> SendMessageRequest:
    return SendMessageRequest(
        message=Message(
            role=ROLE_USER,
            message_id=uuid4().hex,
            parts=[Part(text=skill)],
        )
    )


async def verify_routing(http: httpx.AsyncClient, origin: str) -> dict:
    # Use the same frozen case trace that the browser uses. GET / also starts
    # the disposable browser session for the authenticated routing operations.
    page = (await http.get(origin + "/")).raise_for_status()
    _, marker, receipt = page.text.partition("const WATER_PILOT_SCENARIOS = ")
    assert marker, "The demo must include its generated pilot receipt"
    scenarios, _ = json.JSONDecoder().raw_decode(receipt)
    case_id = "PILOT-7"
    case = next(row for row in scenarios["matched"]["case_drilldown"]["cases"] if row["case_id"] == case_id)
    assert case["pilot"]["independently_missed"] is True
    ticket = {
        "schema_version": 1,
        "purpose": "REVIEW_MISSED_ROUTE",
        "case_id": case_id,
        "matched_cohort_sha256": case["matched_cohort_sha256"],
        "case_evidence_sha256": case["case_evidence_sha256"],
    }
    routing_url = origin + ROUTING_ROOT
    case_url = f"{routing_url}/cases/{case_id}"
    assert (await http.get(case_url)).raise_for_status().json() == {"state": "NOT_SENT"}
    card = await A2ACardResolver(http, origin).get_agent_card(
        relative_card_path=ROUTING_ROOT + "/a2a/.well-known/agent-card.json",
    )
    assert len(card.supported_interfaces) == 1
    interface = card.supported_interfaces[0]
    assert interface.url == routing_url + "/a2a"
    assert interface.protocol_binding == "HTTP+JSON" and interface.protocol_version == "1.0"
    assert [skill.id for skill in card.skills] == ["reconcile-missed-route"]
    assert list(card.default_input_modes) == list(card.default_output_modes) == ["application/json"]
    client = await create_client(
        card,
        ClientConfig(
            httpx_client=http,
            streaming=False,
            supported_protocol_bindings=["HTTP+JSON"],
            accepted_output_modes=["application/json"],
        ),
    )
    request = SendMessageRequest(
        message=Message(
            role=ROLE_USER,
            message_id=uuid4().hex,
            parts=[
                Part(data=ParseDict(ticket, Value()), media_type="application/json"),
            ],
        )
    )
    events = [event async for event in client.send_message(request)]
    assert len(events) == 1 and events[0].HasField("task")
    task = events[0].task
    assert task.id and task.context_id and task.status.state == TASK_STATE_COMPLETED
    assert len(task.artifacts) == 1 and len(task.artifacts[0].parts) == 1
    part = task.artifacts[0].parts[0]
    assert part.media_type == "application/json"
    finding = MessageToDict(part.data)
    assert finding["ticket"] == ticket and finding["outcome"] == "HUMAN_REVIEW_REQUIRED"
    assert await client.get_task(GetTaskRequest(id=task.id)) == task
    raw_task = await http.get(interface.url + "/tasks/" + task.id, headers={"A2A-Version": "1.0"})
    assert raw_task.status_code == 200 and raw_task.headers["cache-control"] == "no-store"
    assert raw_task.headers["A2A-Version"] == "1.0"
    older = await http.get(interface.url + "/tasks/" + task.id, headers={"A2A-Version": "0.3"})
    assert older.status_code == 400 and older.json()["error"]["details"][0]["reason"] == "VERSION_NOT_SUPPORTED"
    review = (await http.get(case_url)).raise_for_status().json()
    assert review["state"] == "AWAITING_HUMAN_APPROVAL" and review["approval"] is None
    assert review["audit_record"] is None

    http.cookies.clear()
    (await http.get(origin + "/")).raise_for_status()
    try:
        await client.get_task(GetTaskRequest(id=task.id))
    except TaskNotFoundError:
        pass
    else:
        raise AssertionError("The routing task crossed the demo session boundary")
    return {
        "interface": MessageToDict(interface),
        "task_state": "TASK_STATE_COMPLETED",
        "get_task_matches_send": True,
        "other_session": "TaskNotFoundError",
        "review_state": review["state"],
        "audit_record_created": False,
    }


async def verify(
    origin: str,
    satellite_receipt: Path,
    *,
    expected_readiness: Path | None = None,
    indicator_receipt: Path | None = None,
    shared_summary: Path | None = None,
    demo_bearer: str | None = None,
) -> dict:
    origin_url = urlsplit(origin)
    if (
        origin_url.scheme != "http"
        or origin_url.hostname != "127.0.0.1"
        or origin_url.username is not None
        or origin_url.path
        or origin_url.query
        or origin_url.fragment
    ):
        raise ValueError("Provide the disposable demo's http://127.0.0.1:<port> origin")
    async with httpx.AsyncClient(
        timeout=5,
        trust_env=False,
        headers={"Origin": origin},
    ) as http:
        card = await A2ACardResolver(http, origin).get_agent_card()
        assert len(card.supported_interfaces) == 1
        interface = card.supported_interfaces[0]
        assert interface.protocol_binding == "HTTP+JSON" and interface.protocol_version == "1.0"
        assert interface.url == f"{origin}/edge/a2a/v1"
        expected_skills = EXPECTED_SKILLS.copy()
        shared_expected = None
        if shared_summary is not None:
            from hydroshield.public_indicator_receipt import read_public_indicators
            from hydroshield.shared_receipt import shared_payload

            if indicator_receipt is None:
                raise ValueError("The shared comparison requires its v5 parent study")
            shared_expected = shared_payload(shared_summary, read_public_indicators(indicator_receipt))
            expected_skills.add("shared-review")
            assert card.version == "1.2.0"
            tags = next(s.tags for s in card.skills if s.id == "shared-review")
            assert set(tags) == {"research", "read-only", "summary_sha256:" + shared_expected["summary_sha256"]}
        revision = None
        if indicator_receipt is not None:
            expected_skills.add("public-indicators")
            raw = indicator_receipt.read_bytes()
            obj = json.loads(raw)
            revision = {
                "schema_version": obj["schema_version"],
                "receipt_sha256": sha256(raw).hexdigest(),
                "evidence_sha256": obj["evidence_sha256"],
            }
            tags = next(s.tags for s in card.skills if s.id == "public-indicators")
            assert set(tags) == {"indicators", "research", "read-only", *(f"{k}:{v}" for k, v in revision.items())}
        assert {skill.id for skill in card.skills} == expected_skills
        assert not card.capabilities.streaming
        assert not card.capabilities.push_notifications
        assert not card.capabilities.extended_agent_card
        if demo_bearer:
            assert card.security_schemes["bearer"].http_auth_security_scheme.scheme == "Bearer"
            denied = await http.post(
                interface.url + "/message:send",
                headers={"A2A-Version": "1.0"},
                json=MessageToDict(message("public-indicators" if indicator_receipt else "vision-readiness")),
            )
            assert denied.status_code == 401
            assert denied.json()["error"]["status"] == "UNAUTHENTICATED"
            if shared_expected is not None:
                denied = await http.post(
                    interface.url + "/message:send",
                    headers={"A2A-Version": "1.0"},
                    json=MessageToDict(message("shared-review")),
                )
                assert denied.status_code == 401
            http.headers["Authorization"] = f"Bearer {demo_bearer}"
        client = await create_client(
            card,
            ClientConfig(
                httpx_client=http,
                streaming=False,
                supported_protocol_bindings=["HTTP+JSON"],
                accepted_output_modes=["application/json"],
            ),
        )
        decoded = {}
        for skill in card.skills:
            events = [event async for event in client.send_message(message(skill.id))]
            assert len(events) == 1 and events[0].HasField("message")
            response = events[0].message
            assert response.role == ROLE_AGENT and response.message_id and response.context_id
            assert not response.task_id and len(response.parts) == 1
            assert response.parts[0].media_type == "application/json"
            decoded[skill.id] = MessageToDict(response.parts[0].data)

        readiness = decoded["vision-readiness"]
        direct_readiness = (await http.get(f"{origin}/edge/v1/vision/readiness")).raise_for_status()
        assert readiness == direct_readiness.json()
        if expected_readiness is None:
            assert readiness["service_status"] == "NOT_READY"
            assert readiness["blockers"] == ["RELEASE_BUNDLE_MISSING"]
        else:
            assert readiness == json.loads(expected_readiness.read_bytes())
        satellite = decoded["public-satellite-context"]
        assert satellite == json.loads(satellite_receipt.read_bytes())
        if indicator_receipt is not None:
            indicators = decoded["public-indicators"]
            assert indicators == json.loads(indicator_receipt.read_bytes())
            assert indicators["decision"] == "REQUEST_INDEPENDENT_REVIEW"
            assert indicators["advisory"]["mode"] == "LOCAL_DEFAULT"
            assert indicators["advisory"]["network_called"] is False

        if shared_expected is not None:
            shared = decoded["shared-review"]
            assert shared == shared_expected
            assert shared["status"] == "RESEARCH_ONLY" and shared["deployment_authorized"] is False

        try:
            context = ClientCallContext(service_parameters={"A2A-Version": "0.3"})
            async for _ in client.send_message(message("vision-readiness"), context=context):
                raise AssertionError("Unadvertised protocol version accepted")
        except VersionNotSupportedError:
            pass

        disabled = []
        for method, route, reason in DISABLED_ENDPOINTS:
            reply = await http.request(method, interface.url + route, headers={"A2A-Version": "1.0"})
            assert reply.status_code == 400, (route, reply.status_code, reply.text)
            assert reply.headers["content-type"] == "application/a2a+json"
            assert reply.json()["error"]["details"][0] == {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": reason,
                "domain": "a2a-protocol.org",
            }
            disabled.append({"method": method, "route": route, "reason": reason})
        http.headers.pop("Authorization", None)
        routing = await verify_routing(http, origin)

    return {
        "sdk": {"package": "a2a-sdk", "version": version("a2a-sdk")},
        "agent": card.name,
        "interface": MessageToDict(interface),
        "vision_readiness": readiness,
        "vision_rest_readiness_match": True,
        "satellite_receipt_match": True,
        "indicator_revision": revision,
        **({"shared_review": {
            "summary_sha256": shared_expected["summary_sha256"],
            "payload_match": True,
            "metric_rows": len(shared_expected["metrics"]),
            "unauthenticated_access_denied": True if demo_bearer else None,
        }} if shared_expected is not None else {}),
        "public_indicator_receipt_match": True if indicator_receipt is not None else None,
        "unauthenticated_access_denied": True if demo_bearer else None,
        "unsupported_version": "VersionNotSupportedError",
        "disabled_capabilities": disabled,
        "routing_review": routing,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("satellite_receipt", type=Path)
    parser.add_argument(
        "--demo-bearer",
        action="store_true",
        help="test a disposable server using the HYDROSHIELD_A2A_TEST_TOKEN environment variable",
    )
    parser.add_argument(
        "--indicator-receipt",
        type=Path,
        help="require the configured public-indicators skill and verify the decoded packet",
    )
    parser.add_argument(
        "--shared-summary",
        type=Path,
        help="require the shared-review skill and verify the entire response with the local v5 parent",
    )
    parser.add_argument(
        "--expected-readiness",
        type=Path,
        help="verify an exact fixture expectation JSON instead of the default missing-release hold",
    )
    args = parser.parse_args()
    if args.shared_summary and not args.indicator_receipt:
        parser.error("--shared-summary requires --indicator-receipt")
    token = os.getenv("HYDROSHIELD_A2A_TEST_TOKEN") if args.demo_bearer else None
    if args.demo_bearer and not token:
        parser.error("--demo-bearer requires HYDROSHIELD_A2A_TEST_TOKEN")
    result = asyncio.run(
        verify(
            args.origin.rstrip("/"),
            args.satellite_receipt,
            expected_readiness=args.expected_readiness,
            indicator_receipt=args.indicator_receipt,
            shared_summary=args.shared_summary,
            demo_bearer=token,
        )
    )
    print(json.dumps(result, indent=2))
