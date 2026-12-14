import json

import pandas as pd
import pytest

from hydroshield.evidence_contract import (
    EvidenceSource,
    validate_evidence_frame,
    validate_policy_frame,
)
from hydroshield.native_context import build_native_case_operation
from hydroshield.staged_risk import CaseKind, assemble_case_envelope

DIGEST = "a" * 64


def _base(source: str, record_id: str) -> dict[str, object]:
    return {
        "record_id": record_id,
        "source_kind": source,
        "basin_id": "basin-1",
        "jurisdiction": "utility-1",
        "station_id": "station-1",
        "observed_at_utc": "2026-01-01T00:00:00Z",
        "source_revision": "source-v1",
        "quality_status": "valid",
    }


def _camera() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                **_base("camera", "cam-1"),
                "camera_id": "camera-1",
                "frame_sha256": DIGEST,
                "model_revision": "segformer-v1",
                "mask_artifact_sha256": DIGEST,
                "decision_status": "ACCEPTED",
            }
        ]
    )


def _iot() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                **_base("iot", "iot-1"),
                "sensor_id": "turbidity-1",
                "measurement_name": "turbidity",
                "value": 1.2,
                "unit": "NTU",
                "calibration_revision": "cal-v3",
            }
        ]
    )


def _laboratory(interpretation: str = "NORMAL") -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                **_base("laboratory", "lab-1"),
                "sample_id": "sample-1",
                "laboratory_id": "approved-lab-1",
                "analyte": "example-analyte",
                "result_value": 1.0,
                "result_unit": "mg/L",
                "method_id": "method-v1",
                "detection_limit": 0.1,
                "qualifier": "measured",
                "interpretation": interpretation,
                "decision_basis": "approved-policy-v1",
                "collected_at_utc": "2025-12-31T23:55:00Z",
                "reported_at_utc": "2026-01-01T00:00:00Z",
            }
        ]
    )


def _policy() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "policy_id": "sop-1",
                "basin_id": "basin-1",
                "jurisdiction": "utility-1",
                "revision": "7",
                "effective_from_utc": "2025-01-01T00:00:00Z",
                "effective_to_utc": "",
                "content_sha256": DIGEST,
                "source_uri": "policy://sop-1/7",
                "approved_by": "release-owner",
                "allowed_actions_json": json.dumps(["Inspect the station."]),
            }
        ]
    )


def test_source_contract_accepts_camera_and_rejects_mixed_source() -> None:
    frame = _camera()
    assert validate_evidence_frame(frame, EvidenceSource.CAMERA).ok
    frame.loc[0, "source_kind"] = "iot"
    report = validate_evidence_frame(frame, EvidenceSource.CAMERA)
    assert not report.ok
    assert {issue.code for issue in report.errors} == {"mixed_source_kind"}


def test_source_contract_requires_timezone_and_valid_hash() -> None:
    frame = _camera()
    frame.loc[0, "observed_at_utc"] = "2026-01-01 00:05:00"
    frame.loc[0, "frame_sha256"] = "not-a-digest"
    report = validate_evidence_frame(frame, EvidenceSource.CAMERA)
    assert {issue.code for issue in report.errors} == {
        "invalid_observed_at_utc",
        "invalid_frame_sha256",
    }


def test_policy_contract_requires_effective_revision_and_actions() -> None:
    assert validate_policy_frame(_policy()).ok
    frame = _policy()
    frame.loc[0, "allowed_actions_json"] = "[]"
    assert not validate_policy_frame(frame).ok


def test_water_quality_rag_requires_primary_evidence_but_not_camera() -> None:
    vision_only = assemble_case_envelope(
        case_id="case-1",
        basin_id="basin-1",
        jurisdiction="utility-1",
        station_id="station-1",
        case_time_utc="2026-01-01T00:00:00Z",
        streams={EvidenceSource.CAMERA: _camera()},
        policies=_policy(),
    )
    assert vision_only.vision_context_status == "PASS"
    assert vision_only.incident_evidence_status == "INSUFFICIENT_EVIDENCE"
    assert not vision_only.rag_eligible

    complete = assemble_case_envelope(
        case_id="case-1",
        basin_id="basin-1",
        jurisdiction="utility-1",
        station_id="station-1",
        case_time_utc="2026-01-01T00:00:00Z",
        streams={EvidenceSource.IOT: _iot()},
        policies=_policy(),
        trigger_record_ids={"iot-1"},
    )
    assert complete.vision_context_status == "INSUFFICIENT_EVIDENCE"
    assert complete.incident_evidence_status == "PASS"
    assert complete.trigger_source_kinds == ["iot"]
    assert complete.rag_eligible
    assert (
        complete.claim_ceiling == "RISK_SIGNAL_ONLY_HUMAN_AND_LAB_CONFIRMATION_REQUIRED"
    )
    assert complete.evidence_record_ids == {"iot": ["iot-1"]}


def test_cross_station_evidence_invalidates_stage_two_and_blocks_rag() -> None:
    iot = _iot()
    iot.loc[0, "station_id"] = "station-elsewhere"
    case = assemble_case_envelope(
        case_id="case-cross-scope",
        basin_id="basin-1",
        jurisdiction="utility-1",
        station_id="station-1",
        case_time_utc="2026-01-01T00:00:00Z",
        streams={EvidenceSource.CAMERA: _camera(), EvidenceSource.IOT: iot},
        policies=_policy(),
        trigger_record_ids={"iot-1"},
    )
    assert case.incident_evidence_status == "INVALID"
    assert not case.rag_eligible
    assert case.review_required
    assert case.validation_reports["iot"]["issues"][0]["code"] == "scope_mismatch"


@pytest.mark.parametrize(("case_kind", "incident_status"), [
    (CaseKind.WATER_QUALITY_INCIDENT, "PASS"),
    (CaseKind.FLOOD_CONTEXT, "INVALID"),
])
def test_scoped_camera_context_is_independent_of_water_quality_trigger(
    case_kind: CaseKind, incident_status: str
) -> None:
    camera = _camera()
    camera.loc[0, "station_id"] = "other-station"
    case = assemble_case_envelope(
        case_id="case-camera-scope",
        case_kind=case_kind,
        basin_id="basin-1",
        jurisdiction="utility-1",
        station_id="station-1",
        case_time_utc="2026-01-01T00:00:00Z",
        streams={EvidenceSource.CAMERA: camera, EvidenceSource.IOT: _iot()},
        policies=_policy(),
        trigger_record_ids={"iot-1"},
    )
    assert case.vision_context_status == "INVALID"
    assert case.incident_evidence_status == incident_status
    assert case.evidence_record_ids == {"iot": ["iot-1"]}
    assert case.validation_reports["camera"]["issues"][0]["code"] == "scope_mismatch"
    assert case.rag_eligible is (incident_status == "PASS")


def test_degraded_camera_does_not_block_sensor_triggered_water_quality_case() -> None:
    camera = _camera()
    camera.loc[0, "decision_status"] = "SENSOR_DEGRADED"
    case = assemble_case_envelope(
        case_id="case-degraded",
        basin_id="basin-1",
        jurisdiction="utility-1",
        station_id="station-1",
        case_time_utc="2026-01-01T00:00:00Z",
        streams={EvidenceSource.CAMERA: camera, EvidenceSource.IOT: _iot()},
        policies=_policy(),
        trigger_record_ids={"iot-1"},
    )
    assert case.vision_context_status == "SENSOR_DEGRADED"
    assert case.incident_evidence_status == "PASS"
    assert case.trigger_source_kinds == ["iot"]
    assert case.rag_eligible
    assert not case.review_required


def test_normal_laboratory_record_is_context_not_an_incident_trigger() -> None:
    normal = assemble_case_envelope(
        case_id="case-lab-normal",
        basin_id="basin-1",
        jurisdiction="utility-1",
        station_id="station-1",
        case_time_utc="2026-01-01T00:00:00Z",
        streams={EvidenceSource.LABORATORY: _laboratory("NORMAL")},
        policies=_policy(),
    )
    abnormal = assemble_case_envelope(
        case_id="case-lab-abnormal",
        basin_id="basin-1",
        jurisdiction="utility-1",
        station_id="station-1",
        case_time_utc="2026-01-01T00:00:00Z",
        streams={EvidenceSource.LABORATORY: _laboratory("ABNORMAL")},
        policies=_policy(),
    )
    assert normal.incident_evidence_status == "INSUFFICIENT_EVIDENCE"
    assert not normal.rag_eligible
    assert abnormal.incident_evidence_status == "PASS"
    assert abnormal.trigger_source_kinds == ["laboratory"]
    assert abnormal.lab_evidence_present


def test_late_lab_report_is_excluded_from_the_original_case() -> None:
    lab = _laboratory("ABNORMAL").assign(reported_at_utc="2026-01-01T00:05:00Z")
    inputs = {
        "case_id": "case-lab-report",
        "basin_id": "basin-1",
        "jurisdiction": "utility-1",
        "station_id": "station-1",
        "streams": {EvidenceSource.LABORATORY: lab},
        "policies": _policy(),
    }
    original = assemble_case_envelope(case_time_utc="2026-01-01T00:00:00Z", **inputs)
    later = assemble_case_envelope(case_time_utc="2026-01-01T00:05:00Z", **inputs)

    assert original.incident_evidence_status == "INSUFFICIENT_EVIDENCE"
    assert original.trigger_source_kinds == []
    assert not original.lab_evidence_present
    assert not original.evidence_record_ids.get("laboratory")
    assert not original.rag_eligible
    assert later.incident_evidence_status == "PASS"
    assert later.trigger_source_kinds == ["laboratory"]
    assert later.evidence_record_ids == {"laboratory": ["lab-1"]}
    assert later.lab_evidence_present
    assert later.rag_eligible


def test_iot_case_window_keeps_only_observations_available_at_case_time() -> None:
    iot = pd.concat(
        [
            _iot().assign(record_id="at-start", observed_at_utc="2026-01-01T00:30:00+01:00"),
            _iot().assign(record_id="earlier", observed_at_utc="2025-12-31T23:55:00Z"),
            _iot().assign(record_id="stale", observed_at_utc="2025-12-31T23:29:59Z"),
            _iot().assign(record_id="future", observed_at_utc="2026-01-01T00:00:01Z"),
        ],
        ignore_index=True,
    )
    inputs = {
        "case_id": "case-causal-window",
        "basin_id": "basin-1",
        "jurisdiction": "utility-1",
        "station_id": "station-1",
        "case_time_utc": "2026-01-01T00:00:00Z",
        "streams": {EvidenceSource.IOT: iot},
        "policies": _policy(),
    }
    held = assemble_case_envelope(trigger_record_ids={"future", "stale"}, **inputs)
    accepted = assemble_case_envelope(trigger_record_ids={"at-start", "future"}, **inputs)

    assert held.incident_evidence_status == "INSUFFICIENT_EVIDENCE"
    assert held.trigger_source_kinds == []
    assert not held.rag_eligible
    assert accepted.incident_evidence_status == "PASS"
    assert accepted.trigger_source_kinds == ["iot"]
    assert held.evidence_record_ids == accepted.evidence_record_ids == {
        "iot": ["at-start", "earlier"],
    }


def test_flood_context_can_be_triggered_by_an_accepted_camera() -> None:
    case = assemble_case_envelope(
        case_id="case-flood",
        case_kind=CaseKind.FLOOD_CONTEXT,
        basin_id="basin-1",
        jurisdiction="utility-1",
        station_id="station-1",
        case_time_utc="2026-01-01T00:00:00Z",
        streams={EvidenceSource.CAMERA: _camera()},
        policies=_policy(),
    )
    assert case.vision_context_status == "PASS"
    assert case.incident_evidence_status == "PASS"
    assert case.trigger_source_kinds == ["camera"]
    assert case.rag_eligible


@pytest.mark.parametrize(
    "camera_changes",
    [
        {"observed_at_utc": "2025-12-31T22:00:00Z"},
        {"observed_at_utc": "2026-01-01T00:05:00Z"},
        {"quality_status": "suspect"},
    ],
    ids=["stale", "future", "suspect"],
)
def test_flood_requires_a_valid_camera_record_in_the_case_window(camera_changes) -> None:
    camera = _camera().assign(**camera_changes)
    case = assemble_case_envelope(
        case_id="case-flood-held",
        case_kind=CaseKind.FLOOD_CONTEXT,
        basin_id="basin-1",
        jurisdiction="utility-1",
        station_id="station-1",
        case_time_utc="2026-01-01T00:00:00Z",
        streams={EvidenceSource.CAMERA: camera},
        policies=_policy(),
    )
    assert case.vision_context_status == "INSUFFICIENT_EVIDENCE"
    assert case.incident_evidence_status == "INSUFFICIENT_EVIDENCE"
    assert not case.trigger_source_kinds
    assert not case.rag_eligible


def test_native_projection_is_deterministic_and_reference_only() -> None:
    case = assemble_case_envelope(
        case_id="case-1",
        basin_id="basin-1",
        jurisdiction="utility-1",
        station_id="station-1",
        case_time_utc="2026-01-01T00:00:00Z",
        streams={EvidenceSource.CAMERA: _camera(), EvidenceSource.IOT: _iot()},
        policies=_policy(),
        trigger_record_ids={"iot-1"},
    ).to_dict()
    first = build_native_case_operation(case)
    second = build_native_case_operation(case)
    assert first == second
    assert first["tool"] == "create_record"
    assert first["native_contract"]["transport"] == "local MCP over stdio"
    body = json.loads(first["arguments"]["body"])
    assert body["case_kind"] == "WATER_QUALITY_INCIDENT"
    assert body["vision_context_status"] == "PASS"
    assert body["incident_evidence_status"] == "PASS"
    assert body["trigger_source_kinds"] == ["iot"]
    assert body["evidence_record_ids"] == {
        "camera": ["cam-1"],
        "iot": ["iot-1"],
    }
    assert "value" not in first["arguments"]["body"]
