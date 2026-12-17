import tempfile
import unittest
import hashlib
import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import Services, create_app
from backend.app.audit import AuditLedger
from backend.app.auth import Role, RoleAuthorizer
from backend.app.schemas import EvidenceMatch, OperatorAlertCard, VisionResult
from backend.app.settings import Settings
from backend.app.vision.preprocess import SensorDegradedError
from hydroshield.telemetry import RobustRule
from hydroshield.vision_capture import VisionCaptureIndex
from hydroshield.research_runs import ResearchRunRegistry, build_research_run_receipt


class FakeSegmenter:
    def analyze_bytes(self, *_):
        return VisionResult(
            water_fraction=0.75,
            water_probability=0.94,
            conformal_set=["water"],
            embedding=[1.0, 0.0],
        )


class DegradedSegmenter:
    def analyze_bytes(self, *_):
        raise SensorDegradedError("pixel variance 0.000 is below 5.000")


class FakeEvidence:
    def close(self):
        return None

    def query_sops(self, *_):
        return [
            EvidenceMatch(
                id="SOP-1",
                score=0.9,
                basin_id="basin-a",
                jurisdiction="city-a",
                payload={
                    "text": "Inspect the gauge.",
                    "allowed_actions": ["Inspect the gauge."],
                },
            )
        ]

    def query_visual_incidents(self, *_):
        return [
            EvidenceMatch(
                id="INC-1",
                score=0.9,
                basin_id="basin-a",
                jurisdiction="city-a",
                payload={"label": "known floodwater"},
            )
        ]


class FakeSynthesizer:
    async def synthesize(self, *_):
        return OperatorAlertCard(
            severity="ADVISORY",
            summary="The observation matches scoped SOP evidence.",
            cited_sop_ids=["SOP-1"],
            recommended_actions=["Inspect the gauge."],
        )


class FakeRelease:
    def __init__(self, *, ready=True, vision_enabled=True):
        self.ready = ready
        self.vision_enabled = vision_enabled
        self.release_id = "release-test-v1" if ready else None
        self.vision_blockers = ()
        self.vision_use = "synthetic_fixture"
        self.vision_capture_index = VisionCaptureIndex.model_validate({
            "schema_version": 1,
            "frames": {"frame.jpg": {
                "record_id": "frame-a", "basin_id": "basin-a", "jurisdiction": "city-a",
                "station_id": "station-a", "camera_id": "camera-a",
                "observed_at_utc": "2026-01-01T00:00:00Z", "source_revision": "source-v1",
                "frame_sha256": hashlib.sha256(b"fake").hexdigest(), "frame_bytes": len(b"fake"),
            }},
        })
        self.blockers = () if ready else ("RELEASE_BUNDLE_MISSING",)
        self.approved_scopes = (
            {
                "jurisdiction": "city-a",
                "basin_id": "basin-a",
                "station_ids": ["station-a"],
            },
        )
        self.rules = (
            RobustRule(
                rule_id="turbidity-high",
                source_kind="iot",
                jurisdiction="city-a",
                basin_id="basin-a",
                station_id="station-a",
                measurement="turbidity",
                unit="NTU",
                baseline_median=1.0,
                baseline_mad=0.1,
                robust_z_threshold=3.0,
            ),
        )
        self.policies = (
            {
                "policy_id": "SOP-1",
                "basin_id": "basin-a",
                "jurisdiction": "city-a",
                "revision": "1",
                "effective_from_utc": "2025-01-01T00:00:00Z",
                "content_sha256": hashlib.sha256(b"Inspect the gauge.").hexdigest(),
                "source_uri": "policy://sop-1/1",
                "approved_by": "policy-owner",
                "allowed_actions": ["Inspect the gauge."],
            },
        )

    @property
    def rag_enabled(self):
        return True


class EdgeApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        (root / "frame.jpg").write_bytes(b"fake")
        settings = Settings(
            model_path=root / "missing.onnx",
            data_root=root,
            qdrant_path=root / "qdrant",
            ollama_url="http://127.0.0.1:11434/api/chat",
            ollama_model="qwen2.5:1.5b",
            conformal_qhat=0.15,
            tau_rag=0.62,
            tau_ood=0.45,
            sop_embedding_model="test",
            api_token=None,
        )
        self.settings = settings
        services = Services(
            settings,
            FakeSegmenter(),
            FakeEvidence(),
            FakeSynthesizer(),
            FakeRelease(),
        )
        self.services = services
        self.client = TestClient(create_app(services))

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_health_does_not_load_model_or_ollama(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["model_configured"])
        self.assertEqual(response.json()["service_status"], "READY")

    def test_research_run_registry_is_read_only_and_hash_verified(self):
        root = Path(self.temp_dir.name) / "research-runs"
        settings = replace(self.settings, research_run_registry_path=root)
        receipt = build_research_run_receipt(
            engine="direct_typed_python",
            candidate_revision="d" * 40,
            evidence_manifest_sha256="a" * 64,
            decision={"status": "HOLD", "blockers": ["TEST_BLOCKER"]},
            started_at_utc=datetime.now(timezone.utc),
        )
        path = ResearchRunRegistry(root).write(receipt)
        services = Services(
            settings,
            FakeSegmenter(),
            FakeEvidence(),
            FakeSynthesizer(),
            FakeRelease(),
        )
        with TestClient(create_app(services)) as client:
            listed = client.get("/v1/research/runs")
            fetched = client.get(f"/v1/research/runs/{receipt.run_id}")
            missing = client.get("/v1/research/runs/agent-missing")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["runs"][0]["run_id"], receipt.run_id)
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(missing.status_code, 404)

        tampered = json.loads(path.read_text(encoding="utf-8"))
        tampered["status"] = "APPROVED_TO_TRAIN"
        path.write_text(json.dumps(tampered), encoding="utf-8")
        with TestClient(create_app(services)) as client:
            rejected = client.get(f"/v1/research/runs/{receipt.run_id}")
        self.assertEqual(rejected.status_code, 503)

    def test_versioned_evidence_search_uses_release_scope(self):
        response = self.client.post(
            "/v1/evidence/search",
            json={
                "query_text": "flood response",
                "basin_id": "basin-a",
                "jurisdiction": "city-a",
                "case_time_utc": "2026-01-01T00:05:00Z",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["matches"][0]["id"], "SOP-1")

    def test_evidence_brief_falls_back_to_evidence_only_when_ollama_disabled(self):
        response = self.client.post(
            "/v1/evidence/brief",
            json={
                "query_text": "procedimento de turbidez",
                "basin_id": "basin-a",
                "jurisdiction": "city-a",
                "case_time_utc": "2026-01-01T00:05:00Z",
                "language": "pt-BR",
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "evidence_only")
        self.assertEqual(body["language"], "pt-BR")
        self.assertIsNone(body["brief_text"])
        self.assertEqual(body["cited_chunk_ids"], [])

    def test_cors_allows_configured_vercel_origin_only(self):
        allowed = self.client.get(
            "/health",
            headers={"Origin": "https://hydroshield-demo.vercel.app"},
        )
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(
            allowed.headers.get("access-control-allow-origin"),
            "https://hydroshield-demo.vercel.app",
        )
        blocked = self.client.get(
            "/health",
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(blocked.status_code, 200)
        self.assertIsNone(blocked.headers.get("access-control-allow-origin"))

    def test_empty_policy_scope_never_queries_the_index(self):
        from unittest.mock import patch

        base = dict(query_text="review", basin_id="basin-a", jurisdiction="city-a",
                    case_time_utc="2026-01-01T00:00:00Z")
        with patch.object(self.services.evidence, "query_sops") as query:
            for change in ({"applicable_policy_ids": []}, {"applicable_policy_ids": ["absent"]},
                           {"case_time_utc": "2024-12-31T23:59:59Z"}):
                response = self.client.post("/v1/evidence/search", json=base | change)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["matches"], [])
            query.assert_not_called()

    def test_ineligible_matches_are_never_returned(self):
        from unittest.mock import patch

        request = dict(query_text="review", basin_id="basin-a", jurisdiction="city-a",
                       case_time_utc="2026-01-01T00:00:00Z")
        eligible = self.services.evidence.query_sops()[0]
        for change in ({"id": "unknown"}, {"basin_id": "other"}, {"jurisdiction": "another"}):
            wrong = eligible.model_copy(update=change)
            with patch.object(self.services.evidence, "query_sops", return_value=[wrong]):
                response = self.client.post("/v1/evidence/search", json=request)
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("matches", response.json())

    def test_governed_review_requires_three_separate_roles(self):
        root = Path(self.temp_dir.name)
        authorizer = RoleAuthorizer.from_plaintext_for_tests(
            [
                ("analyst-token", "analyst-1", [Role.ANALYST]),
                ("approver-token", "approver-1", [Role.APPROVER]),
                ("recorder-token", "recorder-1", [Role.RECORDER]),
            ]
        )
        services = Services(
            self.settings,
            FakeSegmenter(),
            FakeEvidence(),
            FakeSynthesizer(),
            FakeRelease(),
            authorizer=authorizer,
            audit=AuditLedger(root / "review.sqlite3", b"review-test-key"),
        )
        proposal = {
            "review_id": "review-1",
            "basin_id": "basin-a",
            "jurisdiction": "city-a",
            "summary": "Review scoped evidence",
            "proposed_record": {
                "record_type": "EVIDENCE_NOTE",
                "status": "NEEDS_HUMAN_REVIEW",
                "note": "Human review is required.",
                "evidence_ids": ["SOP-1"],
            },
        }
        with TestClient(create_app(services)) as client:
            created = client.post(
                "/v1/reviews",
                headers={"Authorization": "Bearer analyst-token"},
                json=proposal,
            )
            approved = client.post(
                "/v1/reviews/review-1/approve",
                headers={"Authorization": "Bearer approver-token"},
                json={"expires_in_seconds": 900},
            )
            committed = client.post(
                "/v1/reviews/review-1/commit",
                headers={"Authorization": "Bearer recorder-token"},
                json={
                    "approval_receipt": approved.json()["approval_receipt"],
                    "record": proposal["proposed_record"],
                },
            )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(committed.status_code, 200)
        self.assertEqual(committed.json()["committed_by"], "recorder-1")

    def test_analyze_returns_verified_scoped_alert(self):
        response = self.client.post(
            "/analyze",
            json={
                "frame_path": "frame.jpg",
                "basin_id": "basin-a",
                "jurisdiction": "city-a",
                "case_time_utc": "2026-01-01T00:05:00Z",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "VERIFIED_ALERT")
        self.assertEqual(response.json()["alert_card"]["cited_sop_ids"], ["SOP-1"])
        self.assertEqual(response.headers["deprecation"], "true")
        self.assertEqual(response.json()["capture"]["station_id"], "station-a")
        self.assertEqual(response.json()["capture"]["camera_id"], "camera-a")

    def test_vision_routes_reject_unreleased_scope_before_resolving_frame(self):
        from unittest.mock import patch

        with patch("backend.app.api.vision.resolve_frame_path") as resolve_frame:
            for endpoint in ("/v1/vision/analyze", "/analyze"):
                for basin, jurisdiction in (("other-basin", "city-a"), ("basin-a", "other-city")):
                    with self.subTest(endpoint=endpoint, basin=basin, jurisdiction=jurisdiction):
                        response = self.client.post(
                            endpoint,
                            json={
                                "frame_path": "frame.jpg",
                                "basin_id": basin,
                                "jurisdiction": jurisdiction,
                                "case_time_utc": "2026-01-01T00:05:00Z",
                            },
                        )
                        self.assertEqual(response.status_code, 403)
                        self.assertEqual(
                            response.json()["detail"],
                            "Vision scope is not approved by the active release",
                        )
            resolve_frame.assert_not_called()

    def test_case_evaluation_uses_approved_scope_and_trigger_rule(self):
        payload = self._case_payload()
        response = self.client.post("/cases/evaluate", json=payload)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "EVIDENCE_ACCEPTED")
        self.assertEqual(body["case"]["trigger_source_kinds"], ["iot"])
        self.assertTrue(body["case"]["rag_eligible"])

    def test_case_rejects_duplicate_record_ids(self):
        payload = self._case_payload()
        payload["records"].append(dict(payload["records"][0]))
        response = self.client.post("/cases/evaluate", json=payload)
        self.assertEqual(response.status_code, 422)

    def test_normal_laboratory_record_does_not_open_an_incident(self):
        payload = self._case_payload()
        payload["records"] = [
            {
                "record_id": "lab-1",
                "source_kind": "laboratory",
                "basin_id": "basin-a",
                "jurisdiction": "city-a",
                "station_id": "station-a",
                "observed_at_utc": "2026-01-01T00:05:00Z",
                "source_revision": "lab-export-v1",
                "quality_status": "valid",
                "sample_id": "sample-1",
                "laboratory_id": "approved-lab-1",
                "analyte": "example-analyte",
                "result_value": 1.0,
                "result_unit": "mg/L",
                "method_id": "method-v1",
                "detection_limit": 0.1,
                "qualifier": "measured",
                "interpretation": "NORMAL",
                "decision_basis": "approved-policy-v1",
                "collected_at_utc": "2026-01-01T00:00:00Z",
                "reported_at_utc": "2026-01-01T00:05:00Z",
            }
        ]
        response = self.client.post("/cases/evaluate", json=payload)
        self.assertEqual(response.status_code, 200)
        body = response.json()["case"]
        self.assertEqual(body["incident_evidence_status"], "INSUFFICIENT_EVIDENCE")
        self.assertTrue(body["lab_evidence_present"])

    def test_pilot_metrics_use_explicit_eligible_station_days(self):
        response = self.client.post(
            "/metrics/pilot/evaluate",
            json={
                "cases": [
                    {
                        "case_id": "case-1",
                        "station_id": "station-a",
                        "anomaly_onset_utc": "2026-01-01T00:00:00Z",
                        "acknowledged_at_utc": "2026-01-01T00:10:00Z",
                    },
                    {
                        "case_id": "case-2",
                        "station_id": "station-a",
                        "anomaly_onset_utc": "2026-01-02T00:00:00Z",
                        "acknowledged_at_utc": None,
                    },
                ],
                "reviews": [
                    {
                        "review_id": "review-1",
                        "station_id": "station-a",
                        "observed_at_utc": "2026-01-01T00:01:00Z",
                        "reference_requires_review": False,
                    }
                ],
                "eligible_station_days": [
                    {"station_id": "station-a", "date_utc": "2026-01-01"},
                    {"station_id": "station-a", "date_utc": "2026-01-02"},
                ],
                "missed_event_count": 1,
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["acknowledgement"]["acknowledgement_coverage"], 0.5)
        self.assertEqual(
            body["review_burden"]["false_reviews_per_station_day"], 0.5
        )
        self.assertEqual(body["missed_event_count"], 1)

    def test_pilot_metrics_require_frozen_cutoff_and_exclude_immature_cases(self):
        payload = {
            "cases": [{
                "case_id": "case",
                "station_id": "station-a",
                "anomaly_onset_utc": "2026-01-01T00:20:00Z",
                "acknowledged_at_utc": "2026-01-01T00:25:00Z",
            }],
            "reviews": [],
            "eligible_station_days": [{"station_id": "station-a", "date_utc": "2026-01-01"}],
            "acknowledgement_window_minutes": 30,
            "missed_event_count": 0,
        }
        endpoint = "/metrics/pilot/evaluate"
        self.assertEqual(self.client.post(endpoint, json=payload).status_code, 422)
        payload["observation_end_utc"] = "2026-01-01T00:23:00Z"
        self.assertEqual(self.client.post(endpoint, json=payload).status_code, 422)
        payload["observation_end_utc"] = "2026-01-01T00:30:00Z"
        response = self.client.post(endpoint, json=payload)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["metric_contract_version"], "1.1")
        self.assertEqual(body["acknowledgement"]["mature_cases"], 0)
        self.assertEqual(body["acknowledgement"]["pending_followup_cases"], 1)
        self.assertIsNone(body["acknowledgement"]["acknowledgement_coverage"])
        payload["observation_end_utc"] = "2026-01-01T00:50:00Z"
        body = self.client.post(endpoint, json=payload).json()
        self.assertEqual(body["acknowledgement"]["acknowledgement_coverage"], 1)
        self.assertEqual(body["acknowledgement"]["slowest_acknowledgement_minutes"], [5])
        payload.pop("missed_event_count")
        response = self.client.post(endpoint, json=payload)
        self.assertEqual(response.status_code, 422)
        self.assertIn("explicit missed_event_count", response.text)
        payload["missed_event_count"] = False
        self.assertEqual(self.client.post(endpoint, json=payload).status_code, 422)
        payload["missed_event_count"] = 2
        response = self.client.post(endpoint, json=payload)
        self.assertEqual(response.status_code, 422)
        self.assertIn("exceed the mature case cohort", response.text)


    @staticmethod
    def _case_payload():
        return {
            "case_id": "case-1",
            "basin_id": "basin-a",
            "jurisdiction": "city-a",
            "station_id": "station-a",
            "case_time_utc": "2026-01-01T00:05:00Z",
            "records": [
                {
                    "record_id": "iot-1",
                    "source_kind": "iot",
                    "basin_id": "basin-a",
                    "jurisdiction": "city-a",
                    "station_id": "station-a",
                    "observed_at_utc": "2026-01-01T00:05:00Z",
                    "source_revision": "source-v1",
                    "quality_status": "valid",
                    "sensor_id": "sensor-1",
                    "measurement_name": "turbidity",
                    "value": 3.0,
                    "unit": "NTU",
                    "calibration_revision": "cal-v1",
                }
            ],
        }

    def test_health_only_mode_blocks_readiness_and_analysis(self):
        services = Services(
            self.settings,
            FakeSegmenter(),
            FakeEvidence(),
            FakeSynthesizer(),
            FakeRelease(ready=False),
        )
        with TestClient(create_app(services)) as client:
            health = client.get("/health")
            ready = client.get("/ready")
            analyze = client.post(
                "/analyze",
                json={
                    "frame_path": "frame.jpg",
                    "basin_id": "basin-a",
                    "jurisdiction": "city-a",
                    "case_time_utc": "2026-01-01T00:05:00Z",
                },
            )
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["service_status"], "NOT_READY")
        self.assertEqual(ready.status_code, 503)
        self.assertEqual(analyze.status_code, 503)

    def test_path_traversal_is_rejected(self):
        response = self.client.post(
            "/analyze",
            json={
                "frame_path": "../outside.jpg",
                "basin_id": "basin-a",
                "jurisdiction": "city-a",
                "case_time_utc": "2026-01-01T00:05:00Z",
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_missing_basin_id_is_rejected_by_request_schema(self):
        response = self.client.post(
            "/analyze",
            json={
                "frame_path": "frame.jpg",
                "jurisdiction": "city-a",
                "case_time_utc": "2026-01-01T00:05:00Z",
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_sensor_degraded_bypasses_evidence_and_synthesis(self):
        class FailIfCalledEvidence(FakeEvidence):
            def query_sops(self, *_):
                raise AssertionError("evidence must not run")

            def query_visual_incidents(self, *_):
                raise AssertionError("evidence must not run")

        services = Services(
            self.settings,
            DegradedSegmenter(),
            FailIfCalledEvidence(),
            FakeSynthesizer(),
            FakeRelease(),
        )
        with TestClient(create_app(services)) as client:
            response = client.post(
                "/analyze",
                json={
                    "frame_path": "frame.jpg",
                    "basin_id": "basin-a",
                    "jurisdiction": "city-a",
                    "case_time_utc": "2026-01-01T00:05:00Z",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "SENSOR_DEGRADED")
        self.assertIsNone(response.json()["vision"])


if __name__ == "__main__":
    unittest.main()
