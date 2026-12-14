from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import hmac
import json
from pathlib import Path
from threading import Event
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.main import build_services, create_app
from hydroshield.case_engine import evaluate_case
from hydroshield.readiness import assess_data_readiness
from hydroshield.release_bundle import canonical_bundle_bytes, sign_bundle, validate_release_bundle
from hydroshield.telemetry import RobustRule, evaluate_rules, load_rules
from backend.app.release import ReleaseRuntime
from backend.app.schemas import EvidenceMatch, OperatorAlertCard
from hydroshield.evaluation.vision_preview import create_fixture
from backend.app.settings import Settings


def _ready_data_receipt() -> dict:
    return {
        "authorization_id": "auth-1",
        "authorized_scope": {
            "jurisdiction": "utility-1",
            "basin_id": "basin-1",
            "station_ids": ["station-1"],
        },
        "source_contract_version": 1,
        "source_reports": {
            "iot": {
                "status": "ready",
                "records_checked": 100,
                "contract_errors": 0,
                "source_sha256": "c" * 64,
                "group_count": 3,
                "timezone_coverage": 1.0,
                "unit_coverage": 1.0,
                "time_start_utc": "2026-01-01T00:00:00Z",
                "time_end_utc": "2026-01-31T23:59:59Z",
            }
        },
        "split_strategy": "facility_then_time_block",
        "outcome_definitions": {
            "anomaly_onset": "v1",
            "operator_acknowledgement": "v1",
            "review_episode": "v1",
            "station_day": "v1",
        },
        "blocking_gaps": [],
    }


def _rule_payload() -> dict:
    return {
        "schema_version": 1,
        "revision": "detector-v1",
        "development_data_sha256": "b" * 64,
        "grouping": "facility_event_time",
        "rules": [
            {
                "rule_id": "turbidity-high",
                "source_kind": "iot",
                "jurisdiction": "utility-1",
                "basin_id": "basin-1",
                "station_id": "station-1",
                "measurement": "turbidity",
                "unit": "NTU",
                "baseline_median": 1.0,
                "baseline_mad": 0.1,
                "robust_z_threshold": 3.0,
                "required_observations": 2,
                "minimum_breaches": 2,
            }
        ],
    }


def _record(record_id: str, value: float) -> dict:
    return {
        "record_id": record_id,
        "source_kind": "iot",
        "basin_id": "basin-1",
        "jurisdiction": "utility-1",
        "station_id": "station-1",
        "observed_at_utc": "2026-01-01T00:05:00Z",
        "source_revision": "source-v1",
        "quality_status": "valid",
        "sensor_id": "sensor-1",
        "measurement_name": "turbidity",
        "value": value,
        "unit": "NTU",
        "calibration_revision": "cal-v1",
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_data_readiness_is_a_hard_gate() -> None:
    ready = assess_data_readiness(_ready_data_receipt())
    assert ready.ready
    payload = _ready_data_receipt()
    payload["blocking_gaps"] = ["site groups absent"]
    blocked = assess_data_readiness(payload)
    assert not blocked.ready
    assert "DECLARED_DATA_GAPS_REMAIN" in blocked.blockers


def test_robust_rule_requires_persistence() -> None:
    rule = load_rules(_rule_payload())[0]
    one_breach = evaluate_rules([_record("a", 3.0)], [rule])[0]
    two_breaches = evaluate_rules(
        [_record("a", 3.0), _record("b", 3.1)], [rule]
    )[0]
    assert not one_breach.triggered
    assert two_breaches.triggered
    assert two_breaches.trigger_record_ids == ("a", "b")


def test_zero_mad_requires_physical_fallback() -> None:
    payload = _rule_payload()["rules"][0]
    payload.update(
        {
            "baseline_mad": 0.0,
            "required_observations": 1,
            "minimum_breaches": 1,
        }
    )
    try:
        RobustRule.from_mapping(payload)
    except ValueError as exc:
        assert "zero-MAD" in str(exc)
    else:
        raise AssertionError("zero-MAD rule must require a physical fallback")


def test_case_requires_trigger_and_uses_active_policy() -> None:
    rules = load_rules(_rule_payload())
    policies = [
        {
            "policy_id": "sop-1",
            "basin_id": "basin-1",
            "jurisdiction": "utility-1",
            "effective_from_utc": "2025-01-01T00:00:00Z",
        }
    ]
    case = evaluate_case(
        case_id="case-1",
        case_kind="WATER_QUALITY_INCIDENT",
        basin_id="basin-1",
        jurisdiction="utility-1",
        station_id="station-1",
        case_time_utc="2026-01-01T00:05:00Z",
        records=[_record("a", 3.0), _record("b", 3.1)],
        rules=rules,
        policies=policies,
    )
    assert case["status"] == "EVIDENCE_ACCEPTED"
    assert case["trigger_source_kinds"] == ["iot"]
    assert case["rag_eligible"]
    assert case["vision_context_status"] == "INSUFFICIENT_EVIDENCE"


def _write_test_bundle(tmp_path: Path) -> tuple[dict, Path, bytes]:
    payloads = {
        "data_readiness": _ready_data_receipt(),
        "detector": _rule_payload(),
        "calibration": {
            "schema_version": 1,
            "status": "frozen",
            "detector_revision": "detector-v1",
            "grouping": "facility_event_time",
            "operator_review_budget": 0.5,
            "threshold_selection": {
                "objective": "maximize_event_recall_subject_to_review_budget"
            },
        },
        "evaluation": {
            "schema_version": 1,
            "status": "passed",
            "detector_revision": "detector-v1",
            "grouping": "facility_event_time",
            "metrics": {"event_recall": 0.8},
            "stop_rules_passed": True,
            "approved_by": "evaluation-owner",
        },
        "policy_snapshot": {
            "schema_version": 1,
            "policies": [
                {
                    "policy_id": "sop-1",
                    "basin_id": "basin-1",
                    "jurisdiction": "utility-1",
                    "revision": "1",
                    "effective_from_utc": "2025-01-01T00:00:00Z",
                    "content_sha256": "a" * 64,
                    "source_uri": "policy://sop-1/1",
                    "approved_by": "policy-owner",
                    "allowed_actions": ["Inspect the station."],
                }
            ],
        },
    }
    artifacts = []
    for role, content in payloads.items():
        path = tmp_path / f"{role}.json"
        path.write_text(json.dumps(content), encoding="utf-8")
        artifacts.append({"role": role, "path": path.name, "sha256": _sha256(path)})
    unsigned = {
        "schema_version": 1,
        "release_id": "release-1",
        "created_at_utc": "2026-11-27T00:00:00Z",
        "status": "approved",
        "approved_by": "release-owner",
        "source_contract_version": 1,
        "runtime": {"python": "3.12", "edge_profile": "test"},
        "approved_scopes": [
            {
                "jurisdiction": "utility-1",
                "basin_id": "basin-1",
                "station_ids": ["station-1"],
            }
        ],
        "feature_flags": {"vision": False, "rag": False},
        "artifacts": artifacts,
    }
    key = b"test-release-key"
    bundle_path = tmp_path / "release_bundle.json"
    bundle_path.write_text(json.dumps(sign_bundle(unsigned, key)), encoding="utf-8")
    return unsigned, bundle_path, key


def test_release_bundle_verifies_signature_hashes_and_data_gate(tmp_path: Path) -> None:
    _, bundle_path, key = _write_test_bundle(tmp_path)
    assert validate_release_bundle(bundle_path, key).ready
    assert ReleaseRuntime.load(bundle_path, key).ready

    settings = _test_settings(tmp_path, bundle_path, key)
    with TestClient(create_app(build_services(settings))) as client:
        assert client.get("/health").json()["service_status"] == "READY"
        assert client.get("/ready").status_code == 200
        assert client.get("/v1/vision/metrics").status_code == 404
        response = client.post(
            "/cases/evaluate",
            json={
                "case_id": "case-release-integration",
                "basin_id": "basin-1",
                "jurisdiction": "utility-1",
                "station_id": "station-1",
                "case_time_utc": "2026-01-01T00:05:00Z",
                "records": [_record("a", 3.0), _record("b", 3.1)],
            },
        )
    assert response.status_code == 200
    assert response.json()["case"]["trigger_source_kinds"] == ["iot"]

    (tmp_path / "detector.json").write_text("{}", encoding="utf-8")
    tampered = validate_release_bundle(bundle_path, key)
    assert not tampered.ready
    assert "ARTIFACT_HASH_MISMATCH:detector" in tampered.blockers


@pytest.mark.parametrize(
    ("damage", "blocker"),
    [
        pytest.param(b"\xff", "RELEASE_BUNDLE_INVALID_JSON", id="invalid-utf8"),
        pytest.param(b"{", "RELEASE_BUNDLE_INVALID_JSON", id="broken-json"),
        pytest.param(
            {"approved_by": "\ud800"}, "RELEASE_BUNDLE_INVALID_JSON", id="unpaired-surrogate",
        ),
        pytest.param(
            {"signature": "é" * 64}, "RELEASE_SIGNATURE_INVALID", id="non-ascii-signature",
        ),
    ],
)
def test_damaged_release_manifest_keeps_status_routes_available(tmp_path: Path, damage, blocker):
    _, bundle_path, key = _write_test_bundle(tmp_path)
    if isinstance(damage, dict):
        signed = json.loads(bundle_path.read_bytes())
        damage = json.dumps(signed | damage).encode("utf-8")
    bundle_path.write_bytes(damage)

    settings = _test_settings(tmp_path, bundle_path, key)
    with TestClient(
        create_app(build_services(settings)),
        base_url="http://127.0.0.1:8765",
        client=("127.0.0.1", 50000),
    ) as client:
        for route in ("/health", "/v1/vision/readiness"):
            response = client.get(route)
            assert response.status_code == 200
            assert response.json()["service_status"] == "NOT_READY"
            assert response.json()["analysis_enabled"] is False
            assert response.json()["blockers"] == [blocker]
        readiness = client.get("/ready")
        assert readiness.status_code == 503
        assert readiness.json()["detail"]["blockers"] == [blocker]
        agent = client.post(
            "/a2a/v1/message:send",
            headers={"A2A-Version": "1.0", "Content-Type": "application/a2a+json"},
            json={"message": {
                "messageId": "release-status",
                "role": "ROLE_USER",
                "parts": [{"text": "vision-readiness"}],
            }},
        )
        assert agent.status_code == 200
        vision_status = client.get("/v1/vision/readiness").json()
        assert agent.json()["message"]["parts"][0]["data"] == vision_status


def test_signed_manifest_preserves_canonical_utf8_approver_name(tmp_path: Path):
    bundle, bundle_path, key = _write_test_bundle(tmp_path)
    bundle["approved_by"] = "Réviseur de São Paulo"
    canonical = json.dumps(
        bundle, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")
    expected_signature = hmac.new(key, canonical, hashlib.sha256).hexdigest()
    signed = sign_bundle(bundle, key)
    assert signed["signature"] == expected_signature
    bundle_path.write_text(json.dumps(signed, indent=2), encoding="utf-8")

    result = validate_release_bundle(bundle_path, key)
    assert result.ready
    assert result.manifest_sha256 == hashlib.sha256(canonical).hexdigest()


def test_optional_camera_scope_rejection_preserves_qualified_sensor_case(tmp_path: Path) -> None:
    _, bundle_path, key = _write_test_bundle(tmp_path)
    camera = _record("foreign-camera", 3.0)
    for field in ("sensor_id", "measurement_name", "value", "unit", "calibration_revision"):
        camera.pop(field)
    camera.update(
        source_kind="camera",
        station_id="other-station",
        camera_id="camera-1",
        frame_sha256="a" * 64,
        model_revision="fixture",
        mask_artifact_sha256="b" * 64,
        decision_status="ACCEPTED",
    )
    request = {
        "case_id": "case-with-rejected-camera",
        "basin_id": "basin-1",
        "jurisdiction": "utility-1",
        "station_id": "station-1",
        "case_time_utc": "2026-01-01T00:05:00Z",
    }
    settings = _test_settings(tmp_path, bundle_path, key)
    sensors = [_record("a", 3.0), _record("b", 3.1)]
    with TestClient(create_app(build_services(settings))) as client:
        def evaluate(records, case_kind="WATER_QUALITY_INCIDENT"):
            response = client.post(
                "/v1/cases/evaluate",
                json=request | {"records": records, "case_kind": case_kind},
            )
            assert response.status_code == 200, response.text
            return response.json()["case"]

        case = evaluate([camera, *sensors])
        assert case["incident_evidence_status"] == "PASS"
        assert case["trigger_record_ids"] == ["a", "b"]
        assert case["vision_context_status"] == "INVALID"
        assert case["evidence_record_ids"] == {"iot": ["a", "b"]}
        assert case["rag_eligible"]
        assert case["validation_errors"] == [{
            "record_id": "foreign-camera", "code": "EVIDENCE_SCOPE_MISMATCH"
        }]
        assert evaluate([camera])["incident_evidence_status"] == "INSUFFICIENT_EVIDENCE"
        assert evaluate([camera], "FLOOD_CONTEXT")["incident_evidence_status"] == "INVALID"
        unapproved_sensor = _record("wrong-sensor", 3.4) | {"station_id": "other-station"}
        assert evaluate([*sensors, unapproved_sensor])["incident_evidence_status"] == "INVALID"


@pytest.mark.parametrize("route", ["/v1/cases/evaluate", "/cases/evaluate"])
def test_case_uses_only_evidence_available_at_case_time(tmp_path: Path, route: str) -> None:
    _, bundle_path, key = _write_test_bundle(tmp_path)
    settings = _test_settings(tmp_path, bundle_path, key)
    scope = {"basin_id": "basin-1", "jurisdiction": "utility-1", "station_id": "station-1"}
    case_time = "2026-01-01T00:05:00Z"
    future_time = "2026-01-01T00:06:00Z"
    future_sensor = _record("future-sensor", 3.0) | {"observed_at_utc": future_time}
    later_sensor = _record("later-sensor", 3.1) | {
        "observed_at_utc": "2026-01-01T00:07:00Z",
    }
    current_sensor = _record("current", 3.0)
    earliest_sensor = _record("earliest", 3.1) | {
        "observed_at_utc": "2025-12-31T23:35:00Z",
    }
    common = {
        **scope,
        "source_revision": "fixture-v1",
        "quality_status": "valid",
    }
    future_camera = {
        **common,
        "record_id": "future-camera",
        "source_kind": "camera",
        "observed_at_utc": future_time,
        "camera_id": "camera-1",
        "frame_sha256": "a" * 64,
        "model_revision": "fixture",
        "mask_artifact_sha256": "b" * 64,
        "decision_status": "ACCEPTED",
    }
    lab = {
        **common,
        "record_id": "lab-1",
        "source_kind": "laboratory",
        "observed_at_utc": "2026-01-01T00:00:00Z",
        "sample_id": "sample-1",
        "laboratory_id": "fixture-lab",
        "analyte": "fixture-analyte",
        "result_value": 3.0,
        "result_unit": "mg/L",
        "method_id": "fixture-method",
        "detection_limit": 0.1,
        "qualifier": "reported",
        "interpretation": "ABNORMAL",
        "decision_basis": "fixture-policy",
        "collected_at_utc": "2026-01-01T00:00:00Z",
        "reported_at_utc": future_time,
    }

    with TestClient(create_app(build_services(settings))) as client:
        def evaluate(records):
            response = client.post(
                route,
                json={
                    **scope,
                    "case_id": "causal-case",
                    "case_time_utc": case_time,
                    "window_minutes": 30,
                    "records": records,
                },
            )
            assert response.status_code == 200, response.text
            return response.json()["case"]

        future_only = evaluate([future_sensor, later_sensor])
        assert future_only["incident_evidence_status"] == "INSUFFICIENT_EVIDENCE"
        assert future_only["evidence_record_ids"] == {}

        insufficient = evaluate([current_sensor, future_sensor, lab])
        assert insufficient["incident_evidence_status"] == "INSUFFICIENT_EVIDENCE"
        assert insufficient["evidence_record_ids"] == {"iot": ["current"]}
        assert not insufficient["lab_evidence_present"]

        qualified = evaluate([current_sensor, earliest_sensor, future_camera, lab])
        assert qualified["incident_evidence_status"] == "PASS"
        assert qualified["trigger_record_ids"] == ["current", "earliest"]
        assert qualified["vision_context_status"] == "INSUFFICIENT_EVIDENCE"
        assert qualified["evidence_record_ids"] == {"iot": ["current", "earliest"]}

        available_lab = evaluate([lab | {"reported_at_utc": case_time}])
        assert available_lab["incident_evidence_status"] == "PASS"
        assert available_lab["trigger_source_kinds"] == ["laboratory"]
        assert available_lab["lab_evidence_present"]


def _test_settings(tmp_path: Path, bundle_path: Path, key: bytes) -> Settings:
    return Settings(
        model_path=tmp_path / "unused.onnx",
        data_root=tmp_path,
        qdrant_path=tmp_path / "qdrant",
        ollama_url="http://127.0.0.1:11434/api/chat",
        ollama_model="qwen2.5:1.5b",
        conformal_qhat=0.15,
        tau_rag=0.62,
        tau_ood=0.45,
        sop_embedding_model="test",
        api_token=None,
        release_bundle_path=bundle_path,
        release_hmac_key=key,
        allow_synthetic_vision=True,
    )


def _add_capture_index(bundle: dict, directory: Path, *frames: Path) -> Path:
    index_path = directory / "vision_capture_index.json"
    payload = {"schema_version": 1, "frames": {
        frame.name: {
            "record_id": f"capture-{i}", "station_id": "station-1", "camera_id": "camera-1",
            "basin_id": "basin-1", "jurisdiction": "utility-1",
            "observed_at_utc": "2024-12-30T23:59:00Z", "source_revision": "fixture-v1",
            "frame_bytes": frame.stat().st_size, "frame_sha256": _sha256(frame),
        }
        for i, frame in enumerate(frames, 1)
    }}
    index_path.write_text(json.dumps(payload))
    bundle["artifacts"].append({
        "role": "vision_capture_index", "path": index_path.name, "sha256": _sha256(index_path),
    })
    return index_path


def test_vision_metrics_are_bound_to_signed_model_and_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle, bundle_path, key = _write_test_bundle(tmp_path)
    segmenter, image, _ = create_fixture(tmp_path)
    bundle["feature_flags"].update(vision=True, rag=True)
    bundle["vision_use"] = "synthetic_fixture"

    def add_artifact(role: str, path: Path) -> None:
        bundle["artifacts"].append({"role": role, "path": path.name, "sha256": _sha256(path)})

    def sign() -> None:
        bundle_path.write_text(json.dumps(sign_bundle(bundle, key)), encoding="utf-8")

    model_sha256 = _sha256(segmenter.model_path)
    add_artifact("vision_model", segmenter.model_path)
    calibration = tmp_path / "vision_calibration.json"
    calibration.write_text(json.dumps({
        "schema_version": 1, "status": "frozen", "conformal_qhat": 0.15, "mask_threshold": 0.5,
    }))
    add_artifact("vision_calibration", calibration)
    _add_capture_index(bundle, tmp_path, image)
    settings = _test_settings(tmp_path, bundle_path, key)
    sign()
    with TestClient(create_app(build_services(settings))) as client:
        assert client.get("/v1/vision/metrics").status_code == 404

    metrics = {
        "schema_version": 1,
        "evaluation_scope": "public_camera_grouped_onnx_test",
        "model_sha256": model_sha256,
        "checkpoint_sha256": "a" * 64,
        "source_manifest_sha256": "b" * 64,
        "locked_report_sha256": "c" * 64,
        "mask_threshold": 0.5,
        "test_samples": 10,
        "test_groups": 2,
        "water_iou": 0.84,
        "water_dice": 0.91,
        "water_precision": 0.94,
        "water_recall": 0.89,
        "mean_boundary_f1": 0.85,
        "mean_expected_calibration_error": 0.06,
        "mean_brier_score": 0.07,
    }
    metrics_path = tmp_path / "vision_metrics.json"
    metrics_path.write_text(json.dumps(metrics))
    add_artifact("vision_metrics", metrics_path)
    sign()
    metadata_files = {
        tmp_path / artifact["path"] for artifact in bundle["artifacts"]
        if artifact["path"].endswith(".json")
    }
    reads: Counter[Path] = Counter()
    open_path = Path.open

    def track_reads(path: Path, mode: str = "r", *args, **kwargs):
        if path in metadata_files and mode in ("r", "rb"):
            reads[path] += 1
        return open_path(path, mode, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", track_reads)
        services = build_services(settings)
    assert reads == {path: 1 for path in metadata_files}
    assert services.segmenter.mask_threshold == metrics["mask_threshold"]
    assert not services.segmenter.loaded
    first_revision = hashlib.sha256(canonical_bundle_bytes(bundle)).hexdigest()
    with TestClient(create_app(services)) as client:
        response = client.get("/v1/vision/metrics")
        assert response.status_code == 200
        assert response.json() == {
            "release_id": "release-1",
            "release_manifest_sha256": first_revision,
            "metrics": {**metrics, "training_receipt_generated_at_utc": None},
        }
        assert not services.segmenter.loaded
        frame = services.segmenter.analyze(image)
        assert frame.confidence is not None
        assert frame.confidence.conformal_status == "singleton"
        assert frame.conformal_set == ["water"]
        current = client.get("/v1/vision/readiness").json()
        assert current["analysis_enabled"] is True
        assert current["release_manifest_sha256"] == first_revision

    trained_metrics = {**metrics, "training_receipt_generated_at_utc": "2026-11-26T04:23:00Z"}
    metrics_path.write_text(json.dumps(trained_metrics))
    bundle["artifacts"][-1]["sha256"] = _sha256(metrics_path)
    sign()
    second_revision = hashlib.sha256(canonical_bundle_bytes(bundle)).hexdigest()
    assert second_revision != first_revision
    with TestClient(create_app(build_services(settings))) as client:
        current = client.get("/v1/vision/readiness").json()
        assert current["analysis_enabled"] is True
        assert current["release_manifest_sha256"] == second_revision
        assert client.get("/v1/vision/metrics").json() == {
            "release_id": "release-1",
            "release_manifest_sha256": second_revision,
            "metrics": trained_metrics,
        }

    metrics_path.write_text(json.dumps(trained_metrics | {"water_iou": 0.99}))
    with TestClient(create_app(build_services(settings))) as client:
        response = client.get("/v1/vision/metrics")
        assert response.status_code == 503
        assert response.json()["detail"]["blockers"] == ["ARTIFACT_HASH_MISMATCH:vision_metrics"]

    for mismatched in ({"model_sha256": "d" * 64}, {"mask_threshold": 0.55}):
        metrics_path.write_text(json.dumps(metrics | mismatched))
        bundle["artifacts"][-1]["sha256"] = _sha256(metrics_path)
        sign()
        assert validate_release_bundle(bundle_path, key).blockers == (
            "VISION_METRICS_BINDING_MISMATCH",
        )
        with TestClient(create_app(build_services(settings))) as client:
            response = client.get("/v1/vision/metrics")
            assert response.status_code == 503
            assert response.json()["detail"]["blockers"] == ["VISION_METRICS_BINDING_MISMATCH"]


def test_signed_vision_smoke_runs_real_onnx_and_holds_for_unusable_artifacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle, bundle_path, key = _write_test_bundle(tmp_path)
    fixture, frame, _ = create_fixture(tmp_path)
    calibration = tmp_path / "vision_calibration.json"
    calibration.write_text(json.dumps({
        "schema_version": 1,
        "status": "frozen",
        "conformal_qhat": 0.15,
        "mask_threshold": 0.5,
    }), encoding="utf-8")
    bundle["feature_flags"] = {"vision": True, "rag": True}
    bundle["vision_use"] = "synthetic_fixture"
    for role, path in (
        ("vision_model", fixture.model_path),
        ("vision_calibration", calibration),
    ):
        bundle["artifacts"].append({
            "role": role, "path": path.name, "sha256": _sha256(path),
        })
    blank = tmp_path / "degraded.png"
    Image.new("RGB", (128, 128)).save(blank)
    _add_capture_index(bundle, tmp_path, frame, blank)
    bundle_path.write_text(json.dumps(sign_bundle(bundle, key)), encoding="utf-8")
    settings = replace(_test_settings(tmp_path, bundle_path, key), vision_max_inferences=1)
    services = build_services(settings)
    request = {
        "frame_path": frame.name,
        "basin_id": "basin-1",
        "jurisdiction": "utility-1",
        "case_time_utc": "2024-12-31T00:00:00Z",
        "reference_line_y_px": 90,
        "meters_per_pixel": 0.01,
    }

    with TestClient(create_app(services)) as client:
        assert client.get("/health").json()["service_status"] == "READY"
        original_frame = frame.read_bytes()
        (tmp_path / "unregistered.png").write_bytes(original_frame)
        for endpoint in ("/v1/vision/analyze", "/analyze"):
            for fields in (
                {"frame_path": "unregistered.png"},
                {"station_id": "other-station"},
            ):
                forbidden = client.post(endpoint, json=request | fields)
                assert forbidden.status_code == 403
                assert forbidden.json()["detail"] == "Vision capture is not approved for the requested scope"
            future_capture = client.post(
                endpoint, json=request | {"case_time_utc": "2024-12-30T23:58:00Z"},
            )
            assert future_capture.status_code == 422
            for field in ("reference_line_y_px", "meters_per_pixel"):
                for value in ("NaN", "Infinity"):
                    invalid_hint = client.post(endpoint, json=request | {field: value})
                    assert invalid_hint.status_code == 422
                    assert invalid_hint.json()["detail"][0]["loc"] == ["body", field]
                payload = json.dumps(request | {field: "1e999"}).replace('"1e999"', "1e999")
                invalid_hint = client.post(
                    endpoint, content=payload, headers={"Content-Type": "application/json"},
                )
                assert invalid_hint.status_code == 422
                assert invalid_hint.json()["detail"][0]["loc"] == ["body", field]
        assert not services.segmenter.loaded
        frame.write_bytes(bytes([original_frame[0] ^ 1]) + original_frame[1:])
        try:
            changed = client.post("/v1/vision/analyze", json=request)
            assert changed.status_code == 409
            assert changed.json()["detail"] == "Vision frame differs from its signed capture record"
            assert not services.segmenter.loaded
        finally:
            frame.write_bytes(original_frame)

        degraded = client.post("/v1/vision/analyze", json=request | {"frame_path": blank.name})
        assert degraded.status_code == 200
        assert degraded.json()["status"] == "SENSOR_DEGRADED"
        assert degraded.json()["vision"] is None
        assert not services.segmenter.loaded

        assert client.get("/ready").json() == {"status": "READY", "release_id": "release-1"}
        assert services.segmenter.loaded
        assert client.get("/v1/vision/readiness").json() == {
            "service_status": "READY", "analysis_enabled": True,
            "release_id": "release-1", "blockers": [], "model_configured": True,
            "evidence_basis": "synthetic_fixture",
            "release_manifest_sha256": hashlib.sha256(canonical_bundle_bytes(bundle)).hexdigest(),
        }

        result = client.post("/v1/vision/analyze", json=request)
        assert result.status_code == 200
        assert result.headers["cache-control"] == "no-store"
        body = result.json()
        assert services.segmenter.loaded
        assert body["status"] == "NEEDS_HUMAN_REVIEW"
        assert body["alert_card"] is None
        assert body["sop_evidence"] == []
        assert body["capture"]["frame_sha256"] == _sha256(frame)
        assert body["capture"]["station_id"] == "station-1"
        vision = body["vision"]
        assert vision["water_fraction"] == pytest.approx(0.47, abs=0.03)
        assert vision["conformal_set"] == ["water"]
        assert vision["confidence"]["conformal_status"] == "singleton"
        assert vision["shoreline_points"]
        assert all(0 <= x < 128 and 0 <= y < 128 for x, y in vision["shoreline_points"])
        assert vision["water_level_delta_m"] == pytest.approx(0.22)
        assert vision["water_level_delta_basis"] == "synthetic_fixture"
        assert "embedding" not in vision
        overflow = client.post("/v1/vision/analyze", json=request | {
            "reference_line_y_px": 1e308, "meters_per_pixel": 2.0,
        })
        assert overflow.status_code == 200, overflow.text
        overflow_vision = overflow.json()["vision"]
        assert overflow_vision["waterline_y_px"] == vision["waterline_y_px"]
        assert overflow_vision["water_level_delta_m"] is None
        assert overflow_vision["water_level_delta_basis"] is None

        from backend.app.vision import preprocess

        normalized_shapes = []
        normalize_rgb = preprocess.normalize_rgb

        def counted_normalization(image):
            normalized_shapes.append(image.shape)
            return normalize_rgb(image)

        entered, release = Event(), Event()
        run_outputs = services.segmenter._run_outputs

        def held_inference(session, tensor):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("The test did not release the inference")
            return run_outputs(session, tensor)

        with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=1) as pool:
            patch.setattr(services.segmenter, "_run_outputs", held_inference)
            patch.setattr(preprocess, "normalize_rgb", counted_normalization)
            pending = pool.submit(client.post, "/v1/vision/analyze", json=request)
            try:
                assert entered.wait(5)
                busy = client.post("/v1/vision/analyze", json=request)
                assert busy.status_code == 503
                assert busy.headers["retry-after"] == "1"
                assert busy.headers["cache-control"] == "no-store"
                assert busy.json()["detail"]["code"] == "VISION_INFERENCE_BUSY"

                assert client.get("/ready").status_code == 200
                wrong_scope = client.post("/v1/vision/analyze", json=request | {"station_id": "other"})
                assert wrong_scope.status_code == 403
                degraded = client.post("/v1/vision/analyze", json=request | {"frame_path": blank.name})
                assert degraded.json()["status"] == "SENSOR_DEGRADED"
                frame.write_bytes(bytes([original_frame[0] ^ 1]) + original_frame[1:])
                try:
                    assert client.post("/v1/vision/analyze", json=request).status_code == 409
                finally:
                    frame.write_bytes(original_frame)
            finally:
                release.set()
            assert pending.result(timeout=5).status_code == 200
            assert normalized_shapes == [(512, 512, 3)]

        def failed_inference(_session, _tensor):
            raise ValueError("Synthetic inference failure")

        with monkeypatch.context() as patch:
            patch.setattr(services.segmenter, "_run_outputs", failed_inference)
            failed = client.post("/v1/vision/analyze", json=request)
            assert failed.json()["detail"] == "Vision model is unavailable or incompatible"
        assert client.post("/v1/vision/analyze", json=request).status_code == 200

    approved_bytes = fixture.model_path.read_bytes()
    fixture.model_path.unlink()
    restarted = build_services(settings)
    with TestClient(create_app(restarted)) as client:
        assert client.get("/health").json()["service_status"] == "NOT_READY"
        blocked = client.post("/v1/vision/analyze", json=request)
        assert blocked.status_code == 503
        assert blocked.json()["detail"]["code"] == "SERVICE_NOT_READY"
        assert not restarted.segmenter.loaded

    # A second valid graph at the same path cannot inherit the first digest.
    import onnx

    fixture.model_path.write_bytes(approved_bytes)
    drifted = build_services(settings)
    assert drifted.release.ready
    replacement = onnx.load_model_from_string(approved_bytes)
    replacement.graph.name = "replacement-after-release-validation"
    onnx.checker.check_model(replacement)
    onnx.save_model(replacement, fixture.model_path)
    with TestClient(create_app(drifted)) as client:
        assert client.get("/ready").status_code == 503
        assert not drifted.segmenter.loaded

    # Integrity alone cannot guarantee that the signed artifact is loadable.
    fixture.model_path.write_bytes(b"invalid ONNX fixture")
    vision_artifact = next(item for item in bundle["artifacts"] if item["role"] == "vision_model")
    vision_artifact["sha256"] = _sha256(fixture.model_path)
    bundle_path.write_text(json.dumps(sign_bundle(bundle, key)), encoding="utf-8")
    incompatible = build_services(settings)
    with TestClient(create_app(incompatible), raise_server_exceptions=False) as client:
        assert client.get("/health").json()["service_status"] == "READY"
        probe = client.get("/ready")
        assert probe.status_code == 503
        assert probe.json()["detail"]["code"] == "VISION_RUNTIME_NOT_READY"
        readiness = client.get("/v1/vision/readiness").json()
        assert readiness["service_status"] == "NOT_READY"
        assert not readiness["analysis_enabled"]
        assert readiness["blockers"] == ["VISION_RUNTIME_NOT_READY"]
        rejected = client.post("/v1/vision/analyze", json=request)
        assert rejected.status_code == 503
        assert rejected.json()["detail"] == "Vision model is unavailable or incompatible"
        assert not incompatible.segmenter.loaded


def test_capture_index_is_signed_and_approved_for_vision(tmp_path: Path) -> None:
    bundle, bundle_path, key = _write_test_bundle(tmp_path)
    segmenter, frame, _ = create_fixture(tmp_path)
    calibration = tmp_path / "vision_calibration.json"
    calibration.write_text(json.dumps({
        "schema_version": 1, "status": "frozen", "conformal_qhat": 0.15, "mask_threshold": 0.5,
    }))
    bundle["feature_flags"] = {"vision": True, "rag": True}
    bundle["vision_use"] = "synthetic_fixture"
    for role, artifact in (("vision_model", segmenter.model_path), ("vision_calibration", calibration)):
        bundle["artifacts"].append({"role": role, "path": artifact.name, "sha256": _sha256(artifact)})

    settings = _test_settings(tmp_path, bundle_path, key)
    bundle_path.write_text(json.dumps(sign_bundle(bundle, key)))
    request = {
        "frame_path": frame.name, "station_id": "station-1", "basin_id": "basin-1",
        "jurisdiction": "utility-1", "case_time_utc": "2024-12-31T00:00:00Z",
    }
    with TestClient(create_app(build_services(settings))) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/v1/vision/readiness").json()["blockers"] == ["VISION_CAPTURE_INDEX_MISSING"]
        denied = client.post("/v1/vision/analyze", json=request)
        assert denied.status_code == 503
        assert denied.json()["detail"]["code"] == "VISION_CAPTURE_INDEX_MISSING"

    index_path = _add_capture_index(bundle, tmp_path, frame)
    bundle_path.write_text(json.dumps(sign_bundle(bundle, key)))
    assert validate_release_bundle(bundle_path, key).ready
    payload = json.loads(index_path.read_bytes())
    payload["frames"][frame.name]["station_id"] = "station-outside-release"
    index_path.write_text(json.dumps(payload))
    assert validate_release_bundle(bundle_path, key).blockers == (
        "ARTIFACT_HASH_MISMATCH:vision_capture_index",
    )

    bundle["artifacts"][-1]["sha256"] = _sha256(index_path)
    bundle_path.write_text(json.dumps(sign_bundle(bundle, key)))
    assert validate_release_bundle(bundle_path, key).blockers == ("VISION_CAPTURE_SCOPE_NOT_APPROVED",)


def _assert_uncalibrated_target_analysis(client: TestClient, services, request: dict, monkeypatch) -> None:
    scope = {key: request[key] for key in ("basin_id", "jurisdiction")}
    # The approved policy becomes effective after the original capture time.
    request = request | {"case_time_utc": "2025-01-01T00:00:00Z"}
    action = "Inspect the station."
    sop = EvidenceMatch(id="sop-1", score=0.9, **scope, payload={"allowed_actions": [action]})
    precedent = EvidenceMatch(id="INC-1", score=0.9, **scope)
    synthesize = AsyncMock(return_value=OperatorAlertCard(
        severity="ADVISORY",
        summary="The observation matches scoped SOP evidence.",
        cited_sop_ids=[sop.id],
        recommended_actions=[action],
    ))
    queries = []

    def query_sops(text, *_):
        queries.append(text)
        return [sop]

    pixel_only = {
        key: value for key, value in request.items()
        if key not in {"reference_line_y_px", "meters_per_pixel"}
    }
    replies = []
    with monkeypatch.context() as scoped:
        scoped.setattr(services.evidence, "query_sops", query_sops)
        scoped.setattr(services.evidence, "query_visual_incidents", lambda *_: [precedent])
        scoped.setattr(services.synthesizer, "synthesize", synthesize)
        for route in ("/v1/vision/analyze", "/analyze"):
            for payload in (
                pixel_only,
                request,
                pixel_only | {"reference_line_y_px": 80, "meters_per_pixel": 0.02},
            ):
                response = client.post(route, json=payload)
                assert response.status_code == 200, response.text
                replies.append(response.json())

    body, *other_replies = replies
    assert all(reply == body for reply in other_replies)
    assert len(queries) == len(replies)
    assert len(set(queries)) == 1
    assert "shoreline row 68 px" in queries[0]
    assert "meters" not in queries[0] and "None" not in queries[0]
    assert body["status"] == "NEEDS_HUMAN_REVIEW"
    assert body["reason"] == "Camera confidence has no validated calibration for this release"
    assert body["alert_card"] is None
    assert body["sop_evidence"] == [sop.model_dump(mode="json")]
    assert body["nearest_visual_precedents"] == [precedent.model_dump(mode="json")]
    assert body["vision"]["water_fraction"] == pytest.approx(0.46875)
    assert body["vision"]["shoreline_points"]
    assert body["vision"]["waterline_y_px"] == 68
    assert body["vision"]["water_level_delta_m"] is None
    assert body["vision"]["water_level_delta_basis"] is None
    assert body["vision"]["conformal_set"] == []
    assert body["vision"]["confidence"] == {
        "score_method": "mean_top_pixel_decile",
        "mask_threshold": 0.5,
        "conformal_status": "uncalibrated",
        "conformal_qhat": None,
    }
    synthesize.assert_not_called()


def test_target_vision_requires_passing_bound_evidence(tmp_path: Path, monkeypatch) -> None:
    import sys

    from backend.app import release as release_runtime
    from hydroshield.camera_runtime import collect_runtime_identity, device_label
    from hydroshield.cli.release import main as release_cli
    from hydroshield.vision_target_sources import TARGET_SOURCE_ROLES
    from run_signed_vision_rehearsal import REQUEST, write_revision

    release_dir = tmp_path / "target-contract-test"
    _, key = write_revision(release_dir, "target-contract-test")
    bundle_path = release_dir / "release_bundle.json"
    bundle = json.loads(bundle_path.read_bytes())
    bundle.pop("vision_use")
    bundle["runtime"]["edge_profile"] = "single-site-pilot"
    settings = replace(_test_settings(release_dir, bundle_path, key), allow_synthetic_vision=False)
    receipt_path = release_dir / "vision_target_validation.json"

    def set_artifact(role, payload):
        artifact = release_dir / f"{role}.json"
        artifact.write_text(json.dumps(payload))
        bundle["artifacts"] = [item for item in bundle["artifacts"] if item["role"] != role]
        bundle["artifacts"].append({"role": role, "path": artifact.name, "sha256": _sha256(artifact)})
        return artifact

    def write_signed_bundle(receipt=None):
        if receipt is not None:
            set_artifact("vision_target_validation", receipt)
        bundle_path.write_text(json.dumps(sign_bundle(bundle, key)))

    def assert_vision_hold(code, *, runtime_settings=settings):
        services = build_services(runtime_settings)
        with TestClient(
            create_app(services), base_url="http://127.0.0.1", client=("127.0.0.1", 50000),
        ) as client:
            assert client.get("/health").json()["service_status"] == "READY"
            readiness = client.get("/v1/vision/readiness").json()
            assert not readiness["analysis_enabled"]
            assert readiness["blockers"] == [code]
            if code in {"VISION_TARGET_DEVICE_MISMATCH", "VISION_TARGET_RUNTIME_IDENTITY_MISMATCH"}:
                response = client.post(
                    "/a2a/v1/message:send", headers={"A2A-Version": "1.0"},
                    json={"message": {"role": "ROLE_USER", "messageId": "target-identity-review",
                                      "parts": [{"text": "vision-readiness"}]}},
                )
                assert response.status_code == 200, response.text
                assert response.json()["message"]["parts"][0]["data"] == readiness
            assert client.get("/ready").json()["detail"]["code"] == code
            target_metrics = client.get("/v1/vision/target-metrics")
            if services.release.vision_use == "synthetic_fixture":
                assert target_metrics.status_code == 404
            else:
                assert target_metrics.status_code == 503
                assert target_metrics.json()["detail"]["code"] == code
            assert "measurements" not in target_metrics.json()
            for route in ("/v1/vision/analyze", "/analyze"):
                response = client.post(route, json=REQUEST)
                assert response.status_code == 503
                assert response.json()["detail"]["code"] == code
            assert not services.segmenter.loaded
            case = client.post("/v1/cases/evaluate", json={
                "case_id": "telemetry-remains-available", "basin_id": "basin-1",
                "jurisdiction": "utility-1", "station_id": "station-1",
                "case_time_utc": "2026-01-01T00:05:00Z", "records": [_record("a", 3.0), _record("b", 3.1)],
            })
            assert case.status_code == 200
            assert case.json()["case"]["incident_evidence_status"] == "PASS"

    write_signed_bundle()
    assert_vision_hold("VISION_TARGET_VALIDATION_MISSING")

    hashes = {item["role"]: item["sha256"] for item in bundle["artifacts"]}
    model_binding = {
        "schema_version": 1, "model_sha256": hashes["vision_model"],
        "calibration_sha256": hashes["vision_calibration"],
    }
    profile = {
        "edge_profile": "single-site-pilot", "measured_device": device_label(),
        "cpu_threads": 4, "max_concurrent_inferences": 2,
    }
    parity = {
        "schema_version": 1, "phase": "before_locked_test", "status": "PASS",
        "artifact_manifest_sha256": "1" * 64, "checkpoint_sha256": "2" * 64,
        "source_manifest_sha256": "3" * 64,
        "onnx_sha256": hashes["vision_model"], "mask_threshold": 0.5,
        "mask_disagreement_fraction_limit": 0.001, "calibration_sample_count": 1,
        "samples": [{
            "image_sha256": "f" * 64, "sample_id": "probe-1", "group_id": "fixture-calibration",
            "pixel_count": 10000, "different_mask_pixels": 10, "mask_disagreement_fraction": 0.001,
            "output_parity": {
                "passed": True, "absolute_tolerance": 1e-4, "relative_tolerance": 1e-3,
                "outputs": [
                    {"name": "logits", "shape": [1, 2, 4, 4], "allclose": True,
                     "max_absolute_delta": 0.0, "mean_absolute_delta": 0.0},
                    {"name": "embedding", "shape": [1, 256], "allclose": True,
                     "max_absolute_delta": 0.0, "mean_absolute_delta": 0.0},
                ],
            },
            "passed": True,
        }],
    }
    parity_path = set_artifact("vision_onnx_parity", parity)
    approval = {
        **model_binding, **profile, "schema_version": 2, "evidence_class": "target_vision_acceptance_contract",
        "release_id": bundle["release_id"], "authority_reference": "test-only",
        "jurisdiction": "utility-1", "basin_id": "basin-1", "station_id": "station-1",
        "camera_ids": ["camera-1"], "holdout_sha256": "a" * 64,
        "benchmark_capture_index_sha256": hashes["vision_capture_index"],
        "onnx_parity_sha256": _sha256(parity_path),
        "limits": {
            "min_dry_frames": 1, "max_dry_frame_false_positive_rate": 0.25,
            "boundary_tolerance_px": 3, "min_boundary_f1": 0.8, "max_mask_disagreement": 0.001,
            "max_p95_ms": 60.0, "max_peak_rss_bytes": 300000000,
        },
    }
    acceptance_path = set_artifact("vision_target_acceptance_contract", approval)
    approved = model_binding | {"acceptance_contract_sha256": _sha256(acceptance_path)}
    evaluation = {
        **approved, "schema_version": 2,
        "evidence_class": "target_site_grouped_onnx_test", "holdout_sha256": "a" * 64,
        "development_inventory_sha256": "b" * 64, "development_inventory_schema_version": 2,
        "evaluated_frames": 40, "evaluated_groups": 6, "boundary_tolerance_px": 3,
        "boundary_f1": 0.85, "evaluated_dry_frames": 4, "dry_false_positive_frames": 1,
    }
    actual_identity = collect_runtime_identity()
    benchmark = {
        **approved, **profile, "schema_version": 2, "evidence_class": "target_camera_inference_runtime",
        "runtime_identity": actual_identity.model_dump(mode="json"),
        "capture_index_sha256": approval["benchmark_capture_index_sha256"],
        "inference_requests": 120, "p95_ms": 50.0, "peak_rss_bytes": 270000000,
    }
    evaluation_path = set_artifact("vision_target_evaluation", evaluation)
    benchmark_path = set_artifact("vision_target_runtime_benchmark", benchmark)

    def build_summary(output):
        monkeypatch.setattr(sys, "argv", [
            "hydroshield-release", "build-vision-target", "--acceptance", str(acceptance_path),
            "--evaluation", str(evaluation_path), "--parity", str(parity_path),
            "--benchmark", str(benchmark_path), "--calibration", str(release_dir / "vision_calibration.json"),
            "--output", str(output),
        ])
        release_cli()
        return json.loads(output.read_bytes())

    receipt = build_summary(receipt_path)
    assert receipt["measurements"]["boundary_f1"] == evaluation["boundary_f1"]
    assert receipt["measurements"]["mask_disagreement"] == 0.001
    assert receipt["measurements"]["p95_ms"] == benchmark["p95_ms"]
    write_signed_bundle(receipt)
    full_inventory = bundle["artifacts"]
    for missing in TARGET_SOURCE_ROLES:
        bundle["artifacts"] = [item for item in full_inventory if item["role"] != missing]
        write_signed_bundle()
        assert_vision_hold("VISION_TARGET_SOURCE_EVIDENCE_MISSING")
    bundle["artifacts"] = full_inventory

    for change, blocker in (
        ({"evidence_class": "public_camera_grouped_onnx_test"}, "VISION_TARGET_VALIDATION_INVALID"),
        ({"model_sha256": "f" * 64}, "VISION_TARGET_BINDING_MISMATCH"),
        ({"calibration_sha256": "f" * 64}, "VISION_TARGET_BINDING_MISMATCH"),
        ({"camera_ids": ["unvalidated-camera"]}, "VISION_TARGET_CAPTURE_SCOPE_MISMATCH"),
        ({"limits": receipt["limits"] | {"min_boundary_f1": 0.5}}, "VISION_TARGET_SOURCE_EVIDENCE_MISMATCH"),
        ({"measurements": receipt["measurements"] | {"p95_ms": 45.0}}, "VISION_TARGET_SOURCE_EVIDENCE_MISMATCH"),
    ):
        write_signed_bundle(receipt | change)
        assert_vision_hold(blocker)

    set_artifact("vision_target_evaluation", evaluation | {"schema_version": 1})
    write_signed_bundle(receipt)
    assert_vision_hold("VISION_TARGET_SOURCE_EVIDENCE_INVALID")

    set_artifact("vision_target_evaluation", evaluation | {"boundary_f1": 0.79})
    write_signed_bundle(receipt)
    assert_vision_hold("VISION_TARGET_SOURCE_EVIDENCE_MISMATCH")

    failed_receipt = build_summary(release_dir / "derived-failure.json")
    write_signed_bundle(failed_receipt)
    assert_vision_hold("VISION_TARGET_ACCEPTANCE_FAILED")
    set_artifact("vision_target_evaluation", evaluation | {"dry_false_positive_frames": 2})
    failed_dry_receipt = build_summary(release_dir / "derived-dry-failure.json")
    write_signed_bundle(failed_dry_receipt)
    assert_vision_hold("VISION_TARGET_ACCEPTANCE_FAILED")
    set_artifact("vision_target_evaluation", evaluation)

    set_artifact("vision_target_runtime_benchmark", benchmark | {"cpu_threads": 7})
    write_signed_bundle(receipt)
    assert_vision_hold("VISION_TARGET_SOURCE_EVIDENCE_INVALID")
    set_artifact("vision_target_runtime_benchmark", benchmark)

    # Re-signing the outer inventory cannot substitute a different parity
    # report for the one recorded in the approved acceptance contract.
    set_artifact("vision_onnx_parity", parity | {"checkpoint_sha256": "f" * 64})
    write_signed_bundle(receipt)
    assert_vision_hold("VISION_TARGET_SOURCE_EVIDENCE_INVALID")
    set_artifact("vision_onnx_parity", parity)

    write_signed_bundle(receipt)
    assert_vision_hold("VISION_TARGET_RUNTIME_MISMATCH", runtime_settings=replace(settings, vision_cpu_threads=2))
    with monkeypatch.context() as probe:
        probe.setattr(release_runtime, "device_label", lambda: "Different benchmark device")
        assert_vision_hold("VISION_TARGET_DEVICE_MISMATCH")
    with monkeypatch.context() as probe:
        changed_runtime = actual_identity.model_copy(update={"onnxruntime_version": "different-version"})
        probe.setattr(release_runtime, "collect_runtime_identity", lambda: changed_runtime)
        assert_vision_hold("VISION_TARGET_RUNTIME_IDENTITY_MISMATCH")
    with monkeypatch.context() as probe:
        def fail_probe():
            raise RuntimeError("identity probe unavailable")

        probe.setattr(release_runtime, "device_label", fail_probe)
        assert_vision_hold("VISION_TARGET_RUNTIME_IDENTITY_UNAVAILABLE")
    services = build_services(settings)
    assert not services.segmenter.loaded
    with TestClient(create_app(services)) as client:
        target_metrics = client.get("/v1/vision/target-metrics")
        assert target_metrics.status_code == 200, target_metrics.text
        assert services.segmenter.loaded
        assert client.get("/v1/vision/metrics").status_code == 404
        assert client.get("/ready").status_code == 200
        readiness = client.get("/v1/vision/readiness").json()
        assert readiness["analysis_enabled"]
        assert readiness["evidence_basis"] == "target_site"
        assert target_metrics.json() == {
            "release_id": readiness["release_id"],
            "release_manifest_sha256": readiness["release_manifest_sha256"],
            "measurements": receipt["measurements"],
            "limits": receipt["limits"],
        }
        _assert_uncalibrated_target_analysis(client, services, REQUEST, monkeypatch)

    authenticated = build_services(replace(settings, api_token="fixture-case-evaluator"))
    with TestClient(create_app(authenticated)) as client:
        assert client.get("/v1/vision/target-metrics").status_code == 401
        assert not authenticated.segmenter.loaded

        def startup_failed():
            raise ValueError("synthetic ONNX startup failure")

        with monkeypatch.context() as startup:
            startup.setattr(authenticated.segmenter, "ensure_ready", startup_failed)
            unavailable_metrics = client.get(
                "/v1/vision/target-metrics",
                headers={"Authorization": "Bearer fixture-case-evaluator"},
            )
        assert unavailable_metrics.status_code == 503
        assert unavailable_metrics.json() == {"detail": {"code": "VISION_RUNTIME_NOT_READY"}}

    evaluation_path.write_bytes(evaluation_path.read_bytes() + b" ")
    assert "ARTIFACT_HASH_MISMATCH:vision_target_evaluation" in validate_release_bundle(bundle_path, key).blockers
    set_artifact("vision_target_evaluation", evaluation)

    bundle["vision_use"] = "synthetic_fixture"
    write_signed_bundle(receipt)
    fixture_settings = replace(settings, allow_synthetic_vision=True)
    assert_vision_hold("VISION_USE_INVALID", runtime_settings=fixture_settings)
    bundle["artifacts"] = [
        item for item in bundle["artifacts"] if item["role"] not in ("vision_target_validation", *TARGET_SOURCE_ROLES)
    ]
    write_signed_bundle()
    assert_vision_hold("SYNTHETIC_VISION_DISABLED")
