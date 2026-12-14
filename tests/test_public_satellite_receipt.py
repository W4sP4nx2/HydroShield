import asyncio
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.main import build_services, create_app
from backend.app.settings import Settings
from hydroshield.cli.build_demo import build_demo
from hydroshield.mcp_client import HydroShieldApiClient
from hydroshield.satellite_receipt import PublicSatelliteReceipt

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "configs/public_satellite_context.json"
INDICATOR_RECEIPT = ROOT / "outputs/HydroShield-chart-options/figure-evidence.json"
FORMATTER_RECEIPT = ROOT / "outputs/HydroShield-formatter-wording-audit.json"
CAMERA_REFERENCE_RECEIPT = ROOT / "outputs/PHOTI_LAKEICE_ADE20K_REFERENCE_2026-12-11.json"
PUBLIC_INDICATORS_RECEIPT = ROOT / "outputs/HydroShield-public-study-v5.json"
ENDPOINT = "/v1/research/satellite-context"


def test_browser_snapshot_matches_the_public_contract():
    script = (ROOT / "frontend/demo/satellite-receipt.js").read_text()
    browser = json.loads(script.split(" = ", 1)[1].removesuffix(";\n"))
    api = json.loads(RECEIPT.read_bytes())
    assert browser == api
    demo = ROOT / "frontend/demo"
    bare_demo = build_demo(demo)
    assert "colmslie-indicator-data" not in bare_demo
    assert "flood-camera-reference" not in bare_demo
    assert 'id="public-indicators"' not in bare_demo
    bundle = build_demo(
        demo,
        indicator_receipt=INDICATOR_RECEIPT,
        formatter_receipt=FORMATTER_RECEIPT,
        camera_reference_receipt=CAMERA_REFERENCE_RECEIPT,
        public_indicator_receipt=PUBLIC_INDICATORS_RECEIPT,
        station_replay=ROOT / "outputs/Station-replay/HydroShield-station-replay.json",
        shared_summary=ROOT / "outputs/Station-replay/shared/summary.json",
    )
    assert bundle == (demo / "HydroShield-product-demo.html").read_text()
    assert bundle == (ROOT / "outputs/HydroShield-product-demo.html").read_text()
    receipt = PublicSatelliteReceipt.model_validate(api)
    assert receipt.next_decision == "REQUEST_INDEPENDENT_REVIEW"
    assert receipt.event_validated is False
    assert receipt.operator_outcomes_measured is False
    assert receipt.imerg.valid_intervals == receipt.imerg.expected_intervals == 48


def test_demo_refuses_changed_public_indicator_packet(tmp_path):
    evidence = json.loads(PUBLIC_INDICATORS_RECEIPT.read_bytes())
    evidence["indicators"][0]["primary_value"] = "700 mm rainfall"
    modified = tmp_path / "changed.json"
    modified.write_text(json.dumps(evidence))
    with pytest.raises(ValueError, match="pinned offline evidence packet"):
        build_demo(ROOT / "frontend/demo", public_indicator_receipt=modified)


def test_formatter_bundle_refuses_changed_counts(tmp_path):
    report = json.loads(FORMATTER_RECEIPT.read_text())
    report["arms"]["saved_rank8_lora"]["overall"]["correct_with_schema"] += 1
    receipt = tmp_path / "changed.json"
    receipt.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="pinned wording audit and adapter"):
        build_demo(ROOT / "frontend/demo", formatter_receipt=receipt)


def test_camera_reference_bundle_refuses_changed_benchmark_counts(tmp_path):
    report = json.loads(CAMERA_REFERENCE_RECEIPT.read_bytes())
    report["pooled"]["rules"]["model"]["dry_false_positive_frames"] = 0
    candidate = tmp_path / "modified-camera-benchmark.json"
    candidate.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="pinned Photi-LakeIce"):
        build_demo(ROOT / "frontend/demo", camera_reference_receipt=candidate)


def test_indicator_bundle_refuses_an_unrecognized_source(tmp_path):
    evidence = json.loads(INDICATOR_RECEIPT.read_text())
    evidence["source_sha256"]["colmslie"] = "0" * 64
    receipt = tmp_path / "substitute.json"
    receipt.write_text(json.dumps(evidence))
    with pytest.raises(ValueError, match="pinned Colmslie"):
        build_demo(ROOT / "frontend/demo", indicator_receipt=receipt)


def test_indicator_bundle_refuses_changed_data_with_the_original_source_hash(tmp_path):
    evidence = json.loads(INDICATOR_RECEIPT.read_text())
    evidence["colmslie_review_checks"]["cadences"][0]["windows"][0]["extra_record"] = "TEST_PRIVATE_DATA"
    receipt = tmp_path / "substitute.json"
    receipt.write_text(json.dumps(evidence))
    with pytest.raises(ValueError, match="differ from the pinned public replay"):
        build_demo(ROOT / "frontend/demo", indicator_receipt=receipt)


def test_read_only_public_route_and_mcp_with_operational_release_closed(tmp_path):
    source = RECEIPT.read_bytes()
    path = tmp_path / "context.json"
    path.write_bytes(source)
    settings = replace(
        Settings.from_env(),
        api_token="research-test",
        token_registry_path=None,
        release_bundle_path=tmp_path / "missing-release",
        public_satellite_receipt_path=path,
        public_satellite_receipt_sha256=sha256(source).hexdigest(),
        qdrant_path=tmp_path / "qdrant",
    )
    api = create_app(build_services(settings))
    auth = {"Authorization": "Bearer research-test"}
    with TestClient(api) as client:
        assert client.get("/ready").status_code == 503
        assert client.get(ENDPOINT).status_code == 401
        assert client.post(ENDPOINT, headers=auth).status_code == 405

        async def read_from_mcp():
            reader = HydroShieldApiClient(
                "http://127.0.0.1:8000",
                "research-test",
                transport=httpx.ASGITransport(app=api),
            )
            return await reader.get_public_satellite_context()

        assert client.get(ENDPOINT, headers=auth).json() == json.loads(source)
        assert asyncio.run(read_from_mcp()) == json.loads(source)
        path.write_bytes(source + b" ")
        rejected = client.get(ENDPOINT, headers=auth)
        assert rejected.status_code == 503
        assert str(tmp_path) not in rejected.text


def test_public_context_is_disabled_without_configured_pin(tmp_path):
    settings = replace(
        Settings.from_env(),
        api_token="research-test",
        token_registry_path=None,
        public_satellite_receipt_path=RECEIPT,
        public_satellite_receipt_sha256=None,
        qdrant_path=tmp_path / "qdrant",
    )
    with TestClient(create_app(build_services(settings))) as client:
        response = client.get(
            ENDPOINT, headers={"Authorization": "Bearer research-test"}
        )
        assert response.status_code == 503
