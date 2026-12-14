import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from backend.app.main import build_services, create_app
from backend.app.settings import Settings
from backend.intake_demo import create_app as create_intake
from hydroshield.release_bundle import canonical_bundle_bytes
from run_signed_vision_rehearsal import write_revision
from test_readiness import _test_settings

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:8765"
DISCOVERY = "/.well-known/agent-card.json"
HEADERS = {"A2A-Version": "1.0", "Content-Type": "application/a2a+json"}


APPROVED_STUDIES = (
    "HydroShield-public-indicators.json",
    "HydroShield-public-study.json",
    "HydroShield-public-study-v3.json",
    "HydroShield-public-study-v4.json",
    "HydroShield-public-study-v5.json",
)


def indicator_tags(card):
    return next(skill["tags"] for skill in card["skills"] if skill["id"] == "public-indicators")


def expected_tags(raw):
    packet = json.loads(raw)
    return [
        "indicators", "research", "read-only",
        f"schema_version:{packet['schema_version']}",
        f"evidence_sha256:{packet['evidence_sha256']}",
        f"receipt_sha256:{sha256(raw).hexdigest()}",
    ]


def message(skill):
    return {
        "message": {
            "messageId": "test-request",
            "role": "ROLE_USER",
            "parts": [{"text": skill}],
        }
    }


@pytest.mark.parametrize("study_file", APPROVED_STUDIES)
def test_demo_discovers_agent_from_origin_and_invokes_advertised_skills(tmp_path, monkeypatch, study_file):
    receipt = ROOT / "configs/public_satellite_context.json"
    indicators = ROOT / "outputs" / study_file
    monkeypatch.setenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", str(indicators))
    correct_pin = sha256(receipt.read_bytes()).hexdigest()
    monkeypatch.setenv("HYDROSHIELD_PUBLIC_SATELLITE_RECEIPT", str(receipt))
    monkeypatch.setenv("HYDROSHIELD_PUBLIC_SATELLITE_SHA256", correct_pin)
    monkeypatch.setenv("HYDROSHIELD_RELEASE_BUNDLE_PATH", str(tmp_path / "missing-release"))
    monkeypatch.setenv("HYDROSHIELD_QDRANT_PATH", str(tmp_path / "qdrant"))
    monkeypatch.delenv("HYDROSHIELD_API_TOKEN", raising=False)
    monkeypatch.delenv("HYDROSHIELD_TOKEN_REGISTRY_PATH", raising=False)
    app = create_intake(tmp_path / "rehearsal.db", edge_api=True)
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 50000)) as client:
        response = client.get(DISCOVERY)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        card = response.json()
        assert card == client.get(f"/edge{DISCOVERY}").json()
        assert card["supportedInterfaces"] == [{
            "url": f"{ORIGIN}/edge/a2a/v1",
            "protocolBinding": "HTTP+JSON",
            "protocolVersion": "1.0",
        }]
        assert card["capabilities"] == {
            "streaming": False, "pushNotifications": False, "extendedAgentCard": False,
        }
        assert "securitySchemes" not in card
        command_url = urlsplit(card["supportedInterfaces"][0]["url"]).path + "/message:send"
        results = {}
        for skill in card["skills"]:
            command = skill["examples"][0]
            assert command == skill["id"]
            reply = client.post(command_url, headers=HEADERS, json=message(command))
            assert reply.status_code == 200, reply.text
            assert reply.headers["content-type"] == "application/a2a+json"
            assert reply.headers["cache-control"] == "no-store"
            output = reply.json()["message"]
            assert output["role"] == "ROLE_AGENT" and output["messageId"] and output["contextId"]
            assert "taskId" not in output
            results[command] = output["parts"][0]["data"]

        assert results["vision-readiness"] == {
            "service_status": "NOT_READY",
            "analysis_enabled": False,
            "release_id": None,
            "blockers": ["RELEASE_BUNDLE_MISSING"],
            "model_configured": False,
        }
        assert results["public-satellite-context"] == json.loads(receipt.read_bytes())
        assert card["version"] == "1.1.0"
        assert indicator_tags(card) == expected_tags(indicators.read_bytes())
        assert results["public-indicators"] == json.loads(indicators.read_bytes())
        assert results["public-indicators"]["advisory"]["network_called"] is False
        assert results["public-indicators"]["decision"] == "REQUEST_INDEPENDENT_REVIEW"


def test_agent_preserves_original_card_when_indicators_are_disabled(tmp_path, monkeypatch):
    monkeypatch.delenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", raising=False)
    settings = replace(
        Settings.from_env(), qdrant_path=tmp_path / "qdrant", token_registry_path=None, api_token=None,
    )
    app = create_app(build_services(settings))
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 50000)) as client:
        card = client.get(DISCOVERY).json()
        assert card["version"] == "1.0.0"
        assert [skill["id"] for skill in card["skills"]] == [
            "vision-readiness", "public-satellite-context",
        ]
        reply = client.post("/a2a/v1/message:send", headers=HEADERS, json=message("public-indicators"))
        assert reply.status_code == 503
        assert reply.json()["error"]["status"] == "UNAVAILABLE"


@pytest.mark.parametrize("study_file", APPROVED_STUDIES)
def test_indicator_skill_checks_auth_and_revalidates_the_offline_packet_on_every_request(tmp_path, study_file):
    source = (ROOT / "outputs" / study_file).read_bytes()
    receipt = tmp_path / "public.json"
    receipt.write_bytes(source)
    settings = replace(
        Settings.from_env(), qdrant_path=tmp_path / "qdrant", token_registry_path=None,
        api_token="test-indicator-token", public_indicator_receipt_path=receipt,
    )
    app = create_app(build_services(settings))
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 50000)) as client:
        card = client.get(DISCOVERY).json()
        assert indicator_tags(card) == expected_tags(source)
        assert str(receipt) not in json.dumps(card)
        assert settings.api_token not in json.dumps(card)
        endpoint = card["supportedInterfaces"][0]["url"] + "/message:send"
        payload = message("public-indicators")
        authenticated = {**HEADERS, "Authorization": "Bearer test-indicator-token"}
        for headers in (HEADERS, {**HEADERS, "Authorization": "Bearer wrong-token"}):
            denied = client.post(endpoint, headers=headers, json=payload)
            assert denied.status_code == 401
            assert denied.json()["error"]["status"] == "UNAUTHENTICATED"
        reply = client.post(endpoint, headers=authenticated, json=payload)
        assert reply.status_code == 200
        assert reply.headers["A2A-Version"] == "1.0"
        assert reply.headers["cache-control"] == "no-store"
        assert reply.json()["message"]["parts"] == [
            {"data": json.loads(source), "mediaType": "application/json"}
        ]

        def expect_unavailable():
            rejected = client.post(endpoint, headers=authenticated, json=payload)
            assert rejected.status_code == 503
            assert rejected.json()["error"]["status"] == "UNAVAILABLE"
            assert str(receipt) not in rejected.text
            assert set(rejected.json()) == {"error"}

        # The allowlist contains multiple reviewed studies. Only the startup one
        # belongs to this service, even when a different file is itself approved.
        for replacement in APPROVED_STUDIES:
            if replacement != study_file:
                receipt.write_bytes((ROOT / "outputs" / replacement).read_bytes())
                expect_unavailable()
                assert client.get(DISCOVERY).json() == card
        receipt.write_bytes(source + b" ")
        expect_unavailable()
        receipt.write_bytes((ROOT / "outputs/HydroShield-public-indicators-replay.json").read_bytes())
        expect_unavailable()
        receipt.unlink()
        expect_unavailable()
        receipt.write_bytes(source)
        assert client.post(endpoint, headers=authenticated, json=payload).status_code == 200


@pytest.mark.parametrize("startup", ["missing", "damaged", "approved"])
def test_mounted_discovery_and_messages_share_one_startup_revision(tmp_path, monkeypatch, startup):
    active = tmp_path / "active.json"
    original = (ROOT / "outputs/HydroShield-public-study-v4.json").read_bytes()
    other = (ROOT / "outputs/HydroShield-public-study-v3.json").read_bytes()
    if startup != "missing":
        active.write_bytes(original if startup == "approved" else original + b" ")
    monkeypatch.setenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", str(active))
    monkeypatch.setenv("HYDROSHIELD_QDRANT_PATH", str(tmp_path / "qdrant"))
    monkeypatch.setenv("HYDROSHIELD_RELEASE_BUNDLE_PATH", str(tmp_path / "missing-release"))
    monkeypatch.delenv("HYDROSHIELD_API_TOKEN", raising=False)
    monkeypatch.delenv("HYDROSHIELD_TOKEN_REGISTRY_PATH", raising=False)
    opts = {"base_url": ORIGIN, "client": ("127.0.0.1", 50000)}
    state = tmp_path / "rehearsal.db"
    with TestClient(create_intake(state, edge_api=True), **opts) as client:
        card = client.get(DISCOVERY).json()
        expected = expected_tags(original) if startup == "approved" else [
            "indicators", "research", "read-only", "receipt_unavailable",
        ]
        assert indicator_tags(card) == expected
        endpoint = card["supportedInterfaces"][0]["url"] + "/message:send"
        for replacement in (other, original):
            active.write_bytes(replacement)
            assert client.get(DISCOVERY).json() == client.get(f"/edge{DISCOVERY}").json() == card
            result = client.post(endpoint, headers=HEADERS, json=message("public-indicators"))
            assert result.headers["cache-control"] == "no-store"
            if startup == "approved" and replacement == original:
                assert result.status_code == 200
                assert result.json()["message"]["parts"][0]["data"] == json.loads(original)
            else:
                assert result.status_code == 503
                assert result.json()["error"]["status"] == "UNAVAILABLE"
                assert str(active) not in result.text and "message" not in result.json()
    # Explicit restart can select a different approved historical packet.
    active.write_bytes(other)
    with TestClient(create_intake(state, edge_api=True), **opts) as restarted:
        card = restarted.get(DISCOVERY).json()
        assert indicator_tags(card) == expected_tags(other)
        result = restarted.post(endpoint, headers=HEADERS, json=message("public-indicators"))
        assert result.status_code == 200
        assert result.json()["message"]["parts"][0]["data"] == json.loads(other)


def test_agent_requires_configured_auth_and_fails_closed_on_tampered_receipt(tmp_path):
    source = (ROOT / "configs/public_satellite_context.json").read_bytes()
    receipt = tmp_path / "satellite.json"
    receipt.write_bytes(source)
    settings = replace(
        Settings.from_env(),
        release_bundle_path=tmp_path / "missing-release",
        qdrant_path=tmp_path / "qdrant",
        token_registry_path=None,
        api_token="agent-test-token",
        public_satellite_receipt_path=receipt,
        public_satellite_receipt_sha256=sha256(source).hexdigest(),
    )
    app = create_app(build_services(settings))
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 50000)) as client:
        card = client.get(DISCOVERY).json()
        assert card["supportedInterfaces"][0]["url"] == f"{ORIGIN}/a2a/v1"
        assert card["securitySchemes"]["bearer"]["httpAuthSecurityScheme"]["scheme"] == "Bearer"
        assert "agent-test-token" not in json.dumps(card)
        endpoint = "/a2a/v1/message:send"
        payload = message("public-satellite-context")
        denied = client.post(endpoint, headers=HEADERS, json=payload)
        assert denied.status_code == 401
        assert denied.headers["www-authenticate"] == "Bearer"
        authenticated = {**HEADERS, "Authorization": "Bearer agent-test-token"}
        assert client.post(endpoint, headers=authenticated, json=payload).status_code == 200
        extended_card = "/a2a/v1/extendedAgentCard"
        denied = client.get(extended_card, headers=HEADERS)
        assert denied.status_code == 401
        assert denied.headers["www-authenticate"] == "Bearer"
        assert client.get(extended_card, headers=authenticated).status_code == 400
        receipt.write_bytes(source + b" ")
        rejected = client.post(endpoint, headers=authenticated, json=payload)
        assert rejected.status_code == 503
        assert rejected.json()["error"]["status"] == "UNAVAILABLE"
        assert str(tmp_path) not in rejected.text


def test_agent_rejects_unsupported_requests_and_non_loopback_discovery(tmp_path):
    settings = replace(
        Settings.from_env(), qdrant_path=tmp_path / "qdrant",
        token_registry_path=None, api_token=None,
    )
    app = create_app(build_services(settings))
    endpoint = "/a2a/v1/message:send"
    payload = message("vision-readiness")
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 50000)) as client:
        assert client.get(DISCOVERY, headers={"Host": "example.org"}).status_code == 404
        version = client.post(endpoint, headers={**HEADERS, "A2A-Version": "0.3"}, json=payload)
        assert version.status_code == 400
        assert version.json()["error"]["details"][0]["reason"] == "VERSION_NOT_SUPPORTED"

        for method, path, reason in (
            ("POST", "/message:stream", "UNSUPPORTED_OPERATION"),
            ("POST", "/tasks/example:subscribe", "UNSUPPORTED_OPERATION"),
            ("GET", "/extendedAgentCard", "UNSUPPORTED_OPERATION"),
            ("POST", "/tasks/example/pushNotificationConfigs", "PUSH_NOTIFICATION_NOT_SUPPORTED"),
            ("GET", "/tasks/example/pushNotificationConfigs", "PUSH_NOTIFICATION_NOT_SUPPORTED"),
            ("GET", "/tasks/example/pushNotificationConfigs/config", "PUSH_NOTIFICATION_NOT_SUPPORTED"),
            ("DELETE", "/tasks/example/pushNotificationConfigs/config", "PUSH_NOTIFICATION_NOT_SUPPORTED"),
        ):
            reply = client.request(method, f"/a2a/v1{path}", headers=HEADERS)
            assert reply.status_code == 400, path
            assert reply.headers["content-type"] == "application/a2a+json"
            assert reply.json()["error"]["details"][0] == {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": reason,
                "domain": "a2a-protocol.org",
            }
        wrong_version = client.get("/a2a/v1/extendedAgentCard", headers={"A2A-Version": "0.3"})
        assert wrong_version.json()["error"]["details"][0]["reason"] == "VERSION_NOT_SUPPORTED"

        payload["message"]["parts"][0]["url"] = "https://example.org/input"
        unsupported = client.post(endpoint, headers=HEADERS, json=payload)
        assert unsupported.status_code == 400
        assert unsupported.json()["error"]["details"][0]["reason"] == "CONTENT_TYPE_NOT_SUPPORTED"

        assert client.post(
            endpoint, headers=HEADERS, content=b" " * 8193
        ).status_code == 413
        assert client.post(
            endpoint, headers=HEADERS, json=message("approve-release")
        ).status_code == 400

    with TestClient(app, base_url=ORIGIN, client=("198.51.100.7", 50000)) as client:
        assert client.get(DISCOVERY).status_code == 404
        assert client.get("/a2a/v1/extendedAgentCard", headers=HEADERS).status_code == 404
        assert client.post(endpoint, headers=HEADERS, json=message("vision-readiness")).status_code == 404


@pytest.mark.parametrize("incompatible", [False, True], ids=["ready", "incompatible"])
def test_agent_vision_readiness_matches_signed_fixture_runtime(tmp_path, incompatible):
    release_path = tmp_path / "release"
    release_id = "a2a-vision-fixture"
    _, key = write_revision(release_path, release_id, incompatible=incompatible)
    services = build_services(_test_settings(release_path, release_path / "release_bundle.json", key))
    assert not services.segmenter.loaded

    expected = {
        "service_status": "NOT_READY" if incompatible else "READY",
        "analysis_enabled": not incompatible,
        "release_id": release_id,
        "blockers": ["VISION_RUNTIME_NOT_READY"] if incompatible else [],
        "model_configured": True,
    }
    if not incompatible:
        expected["evidence_basis"] = "synthetic_fixture"
        signed_bundle = json.loads((release_path / "release_bundle.json").read_bytes())
        expected["release_manifest_sha256"] = sha256(canonical_bundle_bytes(signed_bundle)).hexdigest()

    with TestClient(create_app(services), base_url=ORIGIN, client=("127.0.0.1", 50000)) as client:
        response = client.get(DISCOVERY)
        assert response.status_code == 200
        interface = response.json()["supportedInterfaces"][0]
        reply = client.post(
            interface["url"] + "/message:send", headers=HEADERS, json=message("vision-readiness"),
        )
        assert reply.status_code == 200, reply.text
        assert reply.headers["content-type"] == "application/a2a+json"
        result = reply.json()["message"]
        assert result["role"] == "ROLE_AGENT" and "taskId" not in result
        assert result["parts"] == [{"data": expected, "mediaType": "application/json"}]
        assert client.get("/v1/vision/readiness").json() == expected
        assert services.segmenter.loaded is (not incompatible)


@pytest.mark.parametrize("warm", [True, False], ids=["loaded", "uncached"])
def test_agent_vision_readiness_distinguishes_running_model_and_restart_after_removal(tmp_path, warm):
    release_path = tmp_path / "release"
    release_id = "a2a-removal-fixture"
    bundle_path = release_path / "release_bundle.json"
    receipt, key = write_revision(release_path, release_id)
    manifest_sha256 = sha256(canonical_bundle_bytes(json.loads(bundle_path.read_bytes()))).hexdigest()
    settings = _test_settings(release_path, bundle_path, key)
    services = build_services(settings)
    client_options = {"base_url": ORIGIN, "client": ("127.0.0.1", 50000)}
    analysis_request = {
        "frame_path": "synthetic_frame.png",
        "basin_id": "basin-1",
        "jurisdiction": "utility-1",
        "case_time_utc": "2024-12-31T00:00:00Z",
    }

    def assert_vision_status(client, expected):
        card = client.get(DISCOVERY)
        assert card.status_code == 200
        endpoint = card.json()["supportedInterfaces"][0]["url"] + "/message:send"
        a2a = client.post(endpoint, headers=HEADERS, json=message("vision-readiness"))
        assert a2a.status_code == 200, a2a.text
        assert a2a.headers["content-type"] == "application/a2a+json"
        assert a2a.json()["message"]["parts"] == [{"data": expected, "mediaType": "application/json"}]
        rest = client.get("/v1/vision/readiness")
        assert rest.status_code == 200
        assert rest.json() == expected

    cold_hold = {
        "service_status": "NOT_READY", "analysis_enabled": False,
        "release_id": release_id, "blockers": ["VISION_MODEL_MISSING"], "model_configured": False,
    }
    with TestClient(create_app(services), **client_options) as client:
        if warm:
            assert client.get("/ready").status_code == 200
        assert services.segmenter.loaded is warm
        services.segmenter.model_path.unlink()

        health = client.get("/health").json()
        assert health["model_configured"] is warm
        assert health["model_artifact_present"] is False
        if warm:
            assert_vision_status(client, {
                "service_status": "READY", "analysis_enabled": True, "release_id": release_id,
                "blockers": [], "model_configured": True, "evidence_basis": "synthetic_fixture",
                "release_manifest_sha256": manifest_sha256,
                "restart_blockers": ["ARTIFACT_MISSING:vision_model"],
            })
        else:
            assert_vision_status(client, cold_hold)

        ready = client.get("/ready")
        analysis = client.post("/v1/vision/analyze", json=analysis_request)
        if warm:
            assert ready.status_code == 200
            assert analysis.status_code == 200, analysis.text
            body = analysis.json()
            assert body["status"] == "NEEDS_HUMAN_REVIEW"
            assert body["capture"]["frame_sha256"] == receipt["frame_sha256"]
        else:
            assert ready.status_code == 503
            assert ready.json()["detail"] == {"code": "VISION_RUNTIME_NOT_READY"}
            assert analysis.status_code == 503
            assert analysis.json()["detail"] == "Vision model is unavailable or incompatible"
        assert services.segmenter.loaded is warm

    restarted = build_services(settings)
    with TestClient(create_app(restarted), **client_options) as client:
        blockers = ["ARTIFACT_MISSING:vision_model"]
        assert_vision_status(client, {**cold_hold, "blockers": blockers})
        ready = client.get("/ready")
        assert ready.status_code == 503
        assert ready.json()["detail"] == {"code": "SERVICE_NOT_READY", "blockers": blockers}
        analysis = client.post("/v1/vision/analyze", json=analysis_request)
        assert analysis.status_code == 503
        assert analysis.json()["detail"] == {"code": "SERVICE_NOT_READY", "blockers": blockers}
        assert not restarted.segmenter.loaded
