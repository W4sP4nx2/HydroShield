from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Mapping

from hydroshield.camera_runtime import collect_runtime_identity, device_label
from hydroshield.release_bundle import (
    ReleaseValidation,
    artifact_path,
    validate_release_bundle,
)
from hydroshield.telemetry import RobustRule, load_rules
from hydroshield.vision_capture import VisionCaptureIndex
from hydroshield.vision_target import VisionTargetValidation


@dataclass(frozen=True, slots=True)
class ReleaseRuntime:
    validation: ReleaseValidation
    bundle_path: Path
    rules: tuple[RobustRule, ...] = ()
    policies: tuple[Mapping[str, Any], ...] = ()
    vision_calibration: Mapping[str, Any] | None = None

    @property
    def ready(self) -> bool:
        return self.validation.ready

    @property
    def release_id(self) -> str | None:
        return self.validation.release_id

    @property
    def blockers(self) -> tuple[str, ...]:
        return self.validation.blockers

    @property
    def vision_blockers(self) -> tuple[str, ...]:
        return self.validation.vision_blockers

    @property
    def vision_use(self) -> str:
        bundle = self.validation.bundle or {}
        return "synthetic_fixture" if bundle.get("vision_use") == "synthetic_fixture" else "target_site"

    @property
    def feature_flags(self) -> Mapping[str, Any]:
        if self.validation.bundle is None:
            return {}
        flags = self.validation.bundle.get("feature_flags", {})
        return flags if isinstance(flags, Mapping) else {}

    @property
    def vision_enabled(self) -> bool:
        return self.feature_flags.get("vision") is True

    @property
    def rag_enabled(self) -> bool:
        return self.feature_flags.get("rag") is True

    @property
    def approved_scopes(self) -> tuple[Mapping[str, Any], ...]:
        if self.validation.bundle is None:
            return ()
        scopes = self.validation.bundle.get("approved_scopes", [])
        return tuple(scopes) if isinstance(scopes, list) else ()

    @property
    def vision_capture_index(self) -> VisionCaptureIndex | None:
        return self.validation.vision_capture_index

    @property
    def vision_model_path(self) -> Path | None:
        if not self.ready or not self.vision_enabled:
            return None
        try:
            return artifact_path(self.validation, self.bundle_path, "vision_model")
        except KeyError:
            return None

    @property
    def vision_model_sha256(self) -> str | None:
        bundle = self.validation.bundle
        if not self.ready or not self.vision_enabled or bundle is None:
            return None
        return next(
            (entry["sha256"] for entry in bundle["artifacts"] if entry["role"] == "vision_model"),
            None,
        )

    @classmethod
    def load(
        cls,
        bundle_path: Path,
        signing_key: bytes | None,
        *,
        allow_synthetic_vision: bool = False,
        vision_runtime: tuple[int, int] | None = None,
    ) -> "ReleaseRuntime":
        validation = validate_release_bundle(
            bundle_path, signing_key, allow_synthetic_vision=allow_synthetic_vision,
        )
        target = validation.vision_target_validation
        if target is not None:
            blocker = _target_runtime_blocker(target, vision_runtime)
            if blocker is not None:
                validation = replace(validation, vision_blockers=(*validation.vision_blockers, blocker))
        if not validation.ready:
            return cls(validation=validation, bundle_path=bundle_path)
        artifacts = validation.runtime_artifacts
        try:
            rules = load_rules(artifacts["detector"])
            policies = _load_policies(artifacts["policy_snapshot"])
        except (KeyError, ValueError):
            failed = ReleaseValidation(
                ready=False,
                release_id=validation.release_id,
                blockers=("RELEASE_ARTIFACT_CONTENT_INVALID",),
                bundle=validation.bundle,
            )
            return cls(validation=failed, bundle_path=bundle_path)
        return cls(
            validation=validation,
            bundle_path=bundle_path,
            rules=rules,
            policies=policies,
            vision_calibration=artifacts.get("vision_calibration"),
        )

    @classmethod
    def unavailable(cls, bundle_path: Path) -> "ReleaseRuntime":
        return cls(
            validation=ReleaseValidation(
                ready=False,
                release_id=None,
                blockers=("RELEASE_BUNDLE_MISSING",),
            ),
            bundle_path=bundle_path,
        )


def _target_runtime_blocker(
    target: VisionTargetValidation, vision_runtime: tuple[int, int] | None,
) -> str | None:
    if vision_runtime != (target.cpu_threads, target.max_concurrent_inferences):
        return "VISION_TARGET_RUNTIME_MISMATCH"
    try:
        if device_label() != target.measured_device:
            return "VISION_TARGET_DEVICE_MISMATCH"
        if collect_runtime_identity() != target.runtime_identity:
            return "VISION_TARGET_RUNTIME_IDENTITY_MISMATCH"
    except (OSError, RuntimeError, ValueError, ImportError):
        return "VISION_TARGET_RUNTIME_IDENTITY_UNAVAILABLE"
    return None


def _load_policies(payload: Mapping[str, Any]) -> tuple[Mapping[str, Any], ...]:
    if payload.get("schema_version") != 1:
        raise ValueError("unsupported policy snapshot schema")
    policies = payload.get("policies")
    if not isinstance(policies, list) or not policies:
        raise ValueError("policy snapshot requires a non-empty policies list")
    required = {
        "policy_id",
        "basin_id",
        "jurisdiction",
        "revision",
        "effective_from_utc",
        "content_sha256",
        "source_uri",
        "approved_by",
        "allowed_actions",
    }
    for policy in policies:
        if not isinstance(policy, Mapping) or not required.issubset(policy):
            raise ValueError("policy snapshot entry is incomplete")
        actions = policy["allowed_actions"]
        if not isinstance(actions, list) or not actions:
            raise ValueError("policy allowed_actions must be a non-empty list")
        if not _sha256_text(policy["content_sha256"]):
            raise ValueError("policy content_sha256 is invalid")
    identifiers = [str(policy["policy_id"]) for policy in policies]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("policy IDs must be unique")
    return tuple(policies)


def _sha256_text(value: Any) -> bool:
    text = str(value or "")
    return len(text) == 64 and all(character in "0123456789abcdef" for character in text)
