from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from hydroshield.case_engine import scope_is_approved
from hydroshield.readiness import (
    ReadinessReport,
    ReadinessStage,
    assess_data_readiness,
)
from hydroshield.telemetry import load_rules
from hydroshield.vision_capture import VisionCaptureIndex
from hydroshield.vision_metrics import VisionLockedTestMetrics
from hydroshield.vision_target import VisionTargetValidation
from hydroshield.vision_target_sources import TARGET_SOURCE_ROLES, assemble_target_validation


REQUIRED_ARTIFACT_ROLES = frozenset(
    {"data_readiness", "detector", "calibration", "evaluation", "policy_snapshot"}
)
JSON_ARTIFACT_ROLES = REQUIRED_ARTIFACT_ROLES | frozenset(
    {"vision_calibration", "vision_capture_index", "vision_metrics", "vision_target_validation", *TARGET_SOURCE_ROLES}
)
SHA256_LENGTH = 64


@dataclass(frozen=True)
class ReleaseValidation:
    ready: bool
    release_id: str | None
    blockers: tuple[str, ...]
    bundle: Mapping[str, Any] | None = None
    vision_metrics: VisionLockedTestMetrics | None = None
    vision_capture_index: VisionCaptureIndex | None = None
    runtime_artifacts: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    vision_blockers: tuple[str, ...] = ()
    vision_target_validation: VisionTargetValidation | None = None
    manifest_sha256: str | None = None

    def to_readiness_report(self) -> ReadinessReport:
        return ReadinessReport(
            stage=ReadinessStage.SERVICE,
            ready=self.ready,
            blockers=self.blockers,
            evidence={"release_id": self.release_id},
        )


def canonical_bundle_bytes(bundle: Mapping[str, Any]) -> bytes:
    unsigned = {key: value for key, value in bundle.items() if key != "signature"}
    return json.dumps(
        unsigned,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def sign_bundle(bundle: Mapping[str, Any], key: bytes) -> dict[str, Any]:
    if not key:
        raise ValueError("release signing key must not be empty")
    signed = dict(bundle)
    signed["signature"] = hmac.new(
        key, canonical_bundle_bytes(signed), hashlib.sha256
    ).hexdigest()
    return signed


def validate_release_bundle(
    bundle_path: Path,
    key: bytes | None,
    *,
    allow_synthetic_vision: bool = False,
) -> ReleaseValidation:
    if not bundle_path.is_file():
        return ReleaseValidation(False, None, ("RELEASE_BUNDLE_MISSING",))
    try:
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return ReleaseValidation(False, None, ("RELEASE_BUNDLE_INVALID_JSON",))
    if not isinstance(bundle, dict):
        return ReleaseValidation(False, None, ("RELEASE_BUNDLE_INVALID_TYPE",))

    return _validate_release_payload(
        bundle, bundle_path.parent, allow_synthetic_vision=allow_synthetic_vision,
        require_signature=True, key=key,
    )


def validate_release_candidate(
    bundle: Mapping[str, Any], root: Path, *, allow_synthetic_vision: bool = False,
) -> ReleaseValidation:
    """Check approved metadata and bound artifacts before signing."""
    return _validate_release_payload(
        bundle, root, allow_synthetic_vision=allow_synthetic_vision,
    )


def _signature_blockers(
    signature: Any, key: bytes | None, manifest_bytes: bytes,
) -> tuple[str, ...]:
    if key is None or not key:
        return ("RELEASE_SIGNING_KEY_MISSING",)
    if not isinstance(signature, str) or len(signature) != SHA256_LENGTH:
        return ("RELEASE_SIGNATURE_MISSING",)
    if not _sha256_text(signature):
        return ("RELEASE_SIGNATURE_INVALID",)
    expected = hmac.new(key, manifest_bytes, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return ("RELEASE_SIGNATURE_INVALID",)
    return ()


def _validate_release_payload(
    bundle: Mapping[str, Any], root: Path, *, allow_synthetic_vision: bool,
    require_signature: bool = False, key: bytes | None = None,
) -> ReleaseValidation:
    try:
        manifest_bytes = canonical_bundle_bytes(bundle)
    except UnicodeError:
        return ReleaseValidation(False, None, ("RELEASE_BUNDLE_INVALID_JSON",))

    blockers: list[str] = []
    release_id = str(bundle.get("release_id", "")).strip() or None
    if bundle.get("schema_version") != 1:
        blockers.append("RELEASE_SCHEMA_UNSUPPORTED")
    if release_id is None:
        blockers.append("RELEASE_ID_MISSING")
    if bundle.get("status") != "approved":
        blockers.append("RELEASE_NOT_APPROVED")
    if not isinstance(bundle.get("source_contract_version"), int):
        blockers.append("SOURCE_CONTRACT_VERSION_MISSING")
    runtime = bundle.get("runtime")
    if not isinstance(runtime, Mapping) or not all(
        str(runtime.get(key, "")).strip() for key in ("python", "edge_profile")
    ):
        blockers.append("RELEASE_RUNTIME_INVALID")
    if not str(bundle.get("approved_by", "")).strip():
        blockers.append("RELEASE_APPROVER_MISSING")
    if not _valid_utc(bundle.get("created_at_utc")):
        blockers.append("RELEASE_TIME_INVALID")
    if not _valid_scopes(bundle.get("approved_scopes")):
        blockers.append("RELEASE_SCOPES_INVALID")

    if require_signature:
        blockers.extend(_signature_blockers(bundle.get("signature"), key, manifest_bytes))
    artifact_hashes, artifact_bytes, artifact_blockers = _validate_artifacts(
        bundle.get("artifacts"), root
    )
    blockers.extend(artifact_blockers)
    flags = bundle.get("feature_flags")
    vision_enabled = isinstance(flags, Mapping) and flags.get("vision") is True
    if not isinstance(flags, Mapping):
        blockers.append("RELEASE_FEATURE_FLAGS_INVALID")
    elif vision_enabled:
        if "vision_model" not in artifact_hashes:
            blockers.append("VISION_ARTIFACT_MISSING")
        if "vision_calibration" not in artifact_hashes:
            blockers.append("VISION_CALIBRATION_MISSING")

    readiness_artifact = artifact_bytes.get("data_readiness")
    if readiness_artifact is not None:
        data_report = _load_data_readiness(readiness_artifact)
        blockers.extend(data_report.blockers)
    runtime_artifacts, content_blockers = _validate_artifact_contents(
        artifact_bytes, vision_enabled
    )
    blockers.extend(content_blockers)

    vision_capture_index = None
    if not blockers and vision_enabled and "vision_capture_index" in artifact_bytes:
        try:
            index = VisionCaptureIndex.model_validate_json(artifact_bytes["vision_capture_index"])
            if any(
                not scope_is_approved(
                    bundle["approved_scopes"], basin_id=capture.basin_id,
                    jurisdiction=capture.jurisdiction, station_id=capture.station_id,
                )
                for capture in index.frames.values()
            ):
                blockers.append("VISION_CAPTURE_SCOPE_NOT_APPROVED")
            else:
                vision_capture_index = index
        except (OSError, ValueError):
            blockers.append("VISION_CAPTURE_INDEX_INVALID")

    vision_metrics = None
    if not blockers and vision_enabled and "vision_metrics" in artifact_bytes:
        try:
            metrics = VisionLockedTestMetrics.model_validate(
                _read_object(artifact_bytes["vision_metrics"])
            )
            calibration = runtime_artifacts["vision_calibration"]
            if (
                metrics.model_sha256 != artifact_hashes["vision_model"]
                or metrics.mask_threshold != calibration["mask_threshold"]
            ):
                blockers.append("VISION_METRICS_BINDING_MISMATCH")
            else:
                vision_metrics = metrics
        except ValueError:
            blockers.append("VISION_METRICS_INVALID")

    vision_blockers: list[str] = []
    target = None
    if not blockers and vision_enabled:
        if vision_capture_index is None:
            vision_blockers.append("VISION_CAPTURE_INDEX_MISSING")
        if flags.get("rag") is not True:
            vision_blockers.append("RAG_FEATURE_DISABLED")
        target, target_blocker = _validate_vision_target(
            bundle, artifact_hashes, artifact_bytes, vision_capture_index,
            allow_synthetic_vision=allow_synthetic_vision,
        )
        if target_blocker is not None:
            vision_blockers.append(target_blocker)

    return ReleaseValidation(
        ready=not blockers,
        release_id=release_id,
        blockers=tuple(dict.fromkeys(blockers)),
        bundle=bundle,
        vision_metrics=vision_metrics,
        vision_capture_index=vision_capture_index,
        runtime_artifacts=runtime_artifacts if not blockers else {},
        vision_blockers=tuple(vision_blockers),
        vision_target_validation=target,
        manifest_sha256=(
            hashlib.sha256(manifest_bytes).hexdigest() if not blockers else None
        ),
    )


def _validate_vision_target(
    bundle: Mapping[str, Any],
    artifact_hashes: Mapping[str, str],
    artifact_bytes: Mapping[str, bytes],
    capture_index: VisionCaptureIndex | None,
    *,
    allow_synthetic_vision: bool,
) -> tuple[VisionTargetValidation | None, str | None]:
    use = bundle.get("vision_use", "target_site")
    if use == "synthetic_fixture":
        if any(role in artifact_hashes for role in ("vision_target_validation", *TARGET_SOURCE_ROLES)):
            return None, "VISION_USE_INVALID"
        if allow_synthetic_vision:
            return None, None
        return None, "SYNTHETIC_VISION_DISABLED"
    if use != "target_site":
        return None, "VISION_USE_INVALID"

    payload = artifact_bytes.get("vision_target_validation")
    if payload is None:
        return None, "VISION_TARGET_VALIDATION_MISSING"
    try:
        target = VisionTargetValidation.model_validate_json(payload)
    except ValueError:
        return None, "VISION_TARGET_VALIDATION_INVALID"
    if (
        target.release_id != bundle["release_id"]
        or target.model_sha256 != artifact_hashes["vision_model"]
        or target.calibration_sha256 != artifact_hashes["vision_calibration"]
        or target.edge_profile != bundle["runtime"]["edge_profile"]
    ):
        return None, "VISION_TARGET_BINDING_MISMATCH"
    if capture_index is not None and not target.covers(capture_index):
        return None, "VISION_TARGET_CAPTURE_SCOPE_MISMATCH"
    if not set(TARGET_SOURCE_ROLES) <= artifact_bytes.keys():
        return None, "VISION_TARGET_SOURCE_EVIDENCE_MISSING"
    try:
        derived = assemble_target_validation(artifact_bytes)
    except ValueError:
        return None, "VISION_TARGET_SOURCE_EVIDENCE_INVALID"
    if derived != target:
        return None, "VISION_TARGET_SOURCE_EVIDENCE_MISMATCH"
    if not derived.passed():
        return None, "VISION_TARGET_ACCEPTANCE_FAILED"
    return target, None


def artifact_path(
    validation: ReleaseValidation,
    bundle_path: Path,
    role: str,
) -> Path:
    if validation.bundle is None:
        raise ValueError("release bundle is unavailable")
    for artifact in validation.bundle.get("artifacts", []):
        if artifact.get("role") == role:
            return (bundle_path.parent / str(artifact["path"])).resolve()
    raise KeyError(role)


def _validate_artifacts(
    artifacts: Any,
    root: Path,
) -> tuple[dict[str, str], dict[str, bytes], list[str]]:
    blockers: list[str] = []
    if not isinstance(artifacts, list):
        return {}, {}, ["RELEASE_ARTIFACTS_INVALID"]
    hashes: dict[str, str] = {}
    verified_bytes: dict[str, bytes] = {}
    resolved_root = root.resolve()
    for item in artifacts:
        if not isinstance(item, Mapping):
            blockers.append("RELEASE_ARTIFACT_ENTRY_INVALID")
            continue
        role = str(item.get("role", "")).strip()
        relative_path = str(item.get("path", "")).strip()
        digest = str(item.get("sha256", "")).strip()
        if not role or role in hashes:
            blockers.append("RELEASE_ARTIFACT_ROLE_INVALID")
            continue
        path = (resolved_root / relative_path).resolve()
        if not path.is_relative_to(resolved_root):
            blockers.append(f"ARTIFACT_PATH_OUTSIDE_BUNDLE:{role}")
            continue
        hashes[role] = digest
        if not path.is_file():
            blockers.append(f"ARTIFACT_MISSING:{role}")
            continue
        if len(digest) != SHA256_LENGTH:
            blockers.append(f"ARTIFACT_HASH_MISMATCH:{role}")
            continue
        try:
            # Retain the checked JSON bytes. The ONNX loader verifies its own
            # model bytes again when starting the lazy runtime.
            content = path.read_bytes() if role in JSON_ARTIFACT_ROLES else None
            actual = hashlib.sha256(content).hexdigest() if content is not None else _sha256(path)
        except FileNotFoundError:
            blockers.append(f"ARTIFACT_MISSING:{role}")
            continue
        except OSError:
            blockers.append(f"ARTIFACT_UNREADABLE:{role}")
            continue
        if actual != digest:
            blockers.append(f"ARTIFACT_HASH_MISMATCH:{role}")
        elif content is not None:
            verified_bytes[role] = content
    for role in sorted(REQUIRED_ARTIFACT_ROLES - hashes.keys()):
        blockers.append(f"ARTIFACT_ROLE_MISSING:{role}")
    return hashes, verified_bytes, blockers


def _load_data_readiness(data: bytes) -> ReadinessReport:
    try:
        payload = _read_object(data)
    except ValueError:
        return ReadinessReport(
            stage=ReadinessStage.DATA,
            ready=False,
            blockers=("DATA_READINESS_ARTIFACT_INVALID",),
        )
    return assess_data_readiness(payload)


def _validate_artifact_contents(
    artifacts: Mapping[str, bytes],
    vision_enabled: bool,
) -> tuple[dict[str, Mapping[str, Any]], list[str]]:
    blockers: list[str] = []
    try:
        detector = _read_object(artifacts["detector"])
        load_rules(detector)
        calibration = _read_object(artifacts["calibration"])
        evaluation = _read_object(artifacts["evaluation"])
        policy = _read_object(artifacts["policy_snapshot"])
    except (KeyError, ValueError):
        return {}, ["RELEASE_ARTIFACT_CONTENT_INVALID"]

    revision = str(detector.get("revision", "")).strip()
    if not revision or not _sha256_text(detector.get("development_data_sha256")):
        blockers.append("DETECTOR_METADATA_INVALID")
    if detector.get("grouping") != "facility_event_time":
        blockers.append("DETECTOR_GROUPING_INVALID")

    if calibration.get("schema_version") != 1 or calibration.get("status") != "frozen":
        blockers.append("CALIBRATION_NOT_FROZEN")
    if calibration.get("detector_revision") != revision:
        blockers.append("CALIBRATION_REVISION_MISMATCH")
    if calibration.get("grouping") != "facility_event_time":
        blockers.append("CALIBRATION_GROUPING_INVALID")
    budget = calibration.get("operator_review_budget")
    if not isinstance(budget, (int, float)) or isinstance(budget, bool) or budget < 0:
        blockers.append("OPERATOR_REVIEW_BUDGET_INVALID")
    if not isinstance(calibration.get("threshold_selection"), Mapping):
        blockers.append("THRESHOLD_SELECTION_MISSING")

    if evaluation.get("schema_version") != 1 or evaluation.get("status") != "passed":
        blockers.append("EVALUATION_NOT_PASSED")
    if evaluation.get("detector_revision") != revision:
        blockers.append("EVALUATION_REVISION_MISMATCH")
    if evaluation.get("grouping") != "facility_event_time":
        blockers.append("EVALUATION_GROUPING_INVALID")
    if not isinstance(evaluation.get("metrics"), Mapping):
        blockers.append("EVALUATION_METRICS_MISSING")
    if evaluation.get("stop_rules_passed") is not True:
        blockers.append("EVALUATION_STOP_RULE_FAILED")
    if not str(evaluation.get("approved_by", "")).strip():
        blockers.append("EVALUATION_APPROVER_MISSING")

    blockers.extend(_policy_blockers(policy))
    runtime_artifacts = {"detector": detector, "policy_snapshot": policy}
    if vision_enabled:
        try:
            vision_calibration = _read_object(artifacts["vision_calibration"])
        except (KeyError, ValueError):
            blockers.append("VISION_CALIBRATION_INVALID")
        else:
            blockers.extend(_vision_calibration_blockers(vision_calibration))
            runtime_artifacts["vision_calibration"] = vision_calibration
    return runtime_artifacts, blockers


def _policy_blockers(payload: Mapping[str, Any]) -> list[str]:
    if payload.get("schema_version") != 1:
        return ["POLICY_SNAPSHOT_INVALID"]
    policies = payload.get("policies")
    if not isinstance(policies, list) or not policies:
        return ["POLICY_SNAPSHOT_INVALID"]
    required = {
        "policy_id",
        "basin_id",
        "jurisdiction",
        "revision",
        "effective_from_utc",
        "content_sha256",
        "allowed_actions",
    }
    identifiers: list[str] = []
    for policy in policies:
        if not isinstance(policy, Mapping) or not required.issubset(policy):
            return ["POLICY_SNAPSHOT_INVALID"]
        identifiers.append(str(policy["policy_id"]))
        if not _sha256_text(policy["content_sha256"]):
            return ["POLICY_SNAPSHOT_INVALID"]
        if not _valid_utc(policy["effective_from_utc"]):
            return ["POLICY_SNAPSHOT_INVALID"]
        actions = policy["allowed_actions"]
        if not isinstance(actions, list) or not actions or any(
            not isinstance(action, str) or not action.strip() for action in actions
        ):
            return ["POLICY_SNAPSHOT_INVALID"]
    if len(identifiers) != len(set(identifiers)):
        return ["POLICY_SNAPSHOT_INVALID"]
    return []


def _vision_calibration_blockers(payload: Mapping[str, Any]) -> list[str]:
    if payload.get("schema_version") != 1 or payload.get("status") != "frozen":
        return ["VISION_CALIBRATION_INVALID"]
    for key in ("conformal_qhat", "mask_threshold"):
        value = payload.get(key)
        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not 0.0 <= float(value) <= 1.0
        ):
            return ["VISION_CALIBRATION_INVALID"]
    return []


def _read_object(data: bytes) -> Mapping[str, Any]:
    payload = json.loads(data.decode("utf-8"))
    if not isinstance(payload, Mapping):
        raise ValueError("release artifact must contain a JSON object")
    return payload


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1_048_576), b""):
            digest.update(block)
    return digest.hexdigest()


def _sha256_text(value: Any) -> bool:
    text = str(value or "")
    return len(text) == SHA256_LENGTH and all(
        character in "0123456789abcdef" for character in text
    )


def _valid_utc(value: Any) -> bool:
    if not isinstance(value, str) or not value.endswith(("Z", "+00:00")):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _valid_scopes(value: Any) -> bool:
    if not isinstance(value, list) or not value:
        return False
    for scope in value:
        if not isinstance(scope, Mapping):
            return False
        if not all(str(scope.get(key, "")).strip() for key in ("jurisdiction", "basin_id")):
            return False
        stations = scope.get("station_ids")
        if not isinstance(stations, list) or not stations or any(
            not str(station).strip() for station in stations
        ):
            return False
    return True
