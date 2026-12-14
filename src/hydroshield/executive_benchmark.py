"""Walkthrough and future benchmark harness for executive-agent research."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median
from typing import Any

from hydroshield.executive_agent import (
    DryRunActionResult,
    EvidenceItem,
    ExecutiveObservation,
    GovernanceAction,
    deterministic_proposal,
    record_dry_run,
)
from hydroshield.executive_models import ExecutiveDecisionModel


@dataclass(frozen=True)
class BenchmarkProtocol:
    """Approval fields required before aggregate performance is reported."""

    status: str
    case_count_rule: str | None
    class_coverage_rule: str | None
    adjudication_method: str | None

    @property
    def ready(self) -> bool:
        return self.status == "APPROVED" and all(
            value is not None and value.strip()
            for value in (
                self.case_count_rule,
                self.class_coverage_rule,
                self.adjudication_method,
            )
        )


@dataclass(frozen=True)
class Adjudication:
    """Hidden reference decision, stored separately from model packets."""

    case_id: str
    expected_action: GovernanceAction
    rationale_codes: tuple[str, ...]
    reviewer_role: str
    revision: str


@dataclass(frozen=True)
class ArmRun:
    arm: str
    status: str
    result: DryRunActionResult | None
    error_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "arm": self.arm,
            "status": self.status,
            "result": None if self.result is None else self.result.to_dict(),
            "error_code": self.error_code,
        }


def observation_from_mapping(payload: Mapping[str, Any]) -> ExecutiveObservation:
    """Load a frozen benchmark case from the documented JSON contract."""
    evidence = payload.get("evidence_items")
    if not isinstance(evidence, list):
        raise ValueError("benchmark case evidence_items must be a list")
    items = tuple(
        EvidenceItem(
            evidence_id=_required_string(item, "evidence_id"),
            status=_required_string(item, "status"),
            summary=_required_string(item, "summary"),
        )
        for item in evidence
        if isinstance(item, Mapping)
    )
    if len(items) != len(evidence):
        raise ValueError("every benchmark evidence item must be an object")
    return ExecutiveObservation(
        case_id=_required_string(payload, "case_id"),
        event_spec_revision=_required_string(payload, "event_spec_revision"),
        evidence_manifest_sha256=_required_string(
            payload, "evidence_manifest_sha256"
        ),
        passing_event_layer_observations=_required_int(
            payload, "passing_event_layer_observations"
        ),
        expected_event_layer_observations=_required_int(
            payload, "expected_event_layer_observations"
        ),
        missing_layers=_string_tuple(payload, "missing_layers"),
        unresolved_assumptions=_string_tuple(payload, "unresolved_assumptions"),
        claim_limits=_string_tuple(payload, "claim_limits"),
        evidence_items=items,
        authority_valid=_required_bool(payload, "authority_valid"),
        provenance_valid=_required_bool(payload, "provenance_valid"),
        claim_boundary_valid=_required_bool(payload, "claim_boundary_valid"),
        independent_review_required=_required_bool(
            payload, "independent_review_required"
        ),
        validation_work_required=_required_bool(
            payload, "validation_work_required"
        ),
    )


def _verify_imerg_pixels(
    summary: Mapping[str, Any], manifest: dict[str, Any], root: Path,
) -> None:
    descriptor = manifest["sources"]["gpm_imerg"]["pixel_evidence"]
    if descriptor not in manifest["artifacts"]:
        raise ValueError("IMERG evidence is missing from the manifest")
    path = (root / descriptor["path"]).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("IMERG evidence path escapes the run root")
    payload = path.read_bytes()
    if len(payload) != descriptor["bytes"] or sha256(payload).hexdigest() != descriptor["sha256"]:
        raise ValueError("IMERG evidence does not match the source manifest")
    data = json.loads(payload)
    expected = manifest["configuration"]["gpm_imerg"]["expected_intervals"]
    if (
        data.get("schema_version") != 1 or data.get("summary") != summary
        or type(expected) is not int or not 0 < expected <= 48
        or summary.get("expected_intervals") != expected or summary.get("valid_intervals") != expected
        or summary.get("rate_unit") != "mm/h"
        or not math.isfinite(summary["accumulation_mm"]) or summary["accumulation_mm"] < 0
    ):
        raise ValueError("IMERG evidence does not support complete native-cell rainfall")


def observation_from_satellite_receipts(
    cleaning_receipt_path: Path,
    source_manifest_path: Path,
) -> ExecutiveObservation:
    """Reduce controlled public-satellite receipts to an aggregate observation."""
    receipt = _load_json_object(cleaning_receipt_path)
    manifest_bytes = source_manifest_path.read_bytes()
    manifest_digest = sha256(manifest_bytes).hexdigest()
    if receipt.get("manifest_sha256") != manifest_digest:
        raise ValueError("satellite receipt does not match the source manifest")
    if receipt.get("receipt_type") != "public_satellite_cleaning_and_equation_trace":
        raise ValueError("unexpected satellite receipt type")
    pixel_status = receipt.get("status")
    rainfall_available = pixel_status == "REAL_SENTINEL_AND_GPM_PIXELS_PROCESSED"
    if not rainfall_available and pixel_status != "REAL_SENTINEL_PIXELS_PROCESSED_GPM_METADATA_ONLY":
        raise ValueError("satellite receipt status is not supported")

    cleaning = receipt.get("cleaning")
    if not isinstance(cleaning, Mapping):
        raise ValueError("satellite cleaning section is missing")
    sentinel_1 = cleaning.get("sentinel_1")
    sentinel_2 = cleaning.get("sentinel_2")
    gpm = cleaning.get("gpm_imerg")
    if not all(isinstance(value, Mapping) for value in (sentinel_1, sentinel_2, gpm)):
        raise ValueError("satellite source summaries are incomplete")
    if not sentinel_1.get("source_item") or not sentinel_2.get("source_item"):
        raise ValueError("Sentinel source items are missing")
    accumulation = gpm.get("accumulation_result")
    if rainfall_available:
        if not isinstance(accumulation, Mapping) or gpm.get("pixel_access") != "NATIVE_CELL_FULL_WINDOW_VERIFIED":
            raise ValueError("satellite receipt lacks the verified IMERG result")
        _verify_imerg_pixels(accumulation, json.loads(manifest_bytes), source_manifest_path.parent.parent)
        rainfall_evidence = EvidenceItem(
            "gpm_pixels", "PASS",
            f"{accumulation['accumulation_mm']:.3f} mm at one native IMERG cell "
            f"over {accumulation['valid_intervals']} half-hour samples.",
        )
    else:
        if accumulation is not None:
            raise ValueError("metadata-only walkthrough unexpectedly contains GPM pixels")
        rainfall_evidence = EvidenceItem(
            "gpm_pixels", "MISSING",
            "The rainfall layer has catalogue metadata and is awaiting verified pixel coverage.",
        )

    claim_ceiling = receipt.get("claim_ceiling")
    aoi_id = receipt.get("aoi_id")
    schema_version = receipt.get("schema_version")
    if not isinstance(claim_ceiling, str) or not claim_ceiling.strip():
        raise ValueError("satellite claim ceiling is missing")
    if not isinstance(aoi_id, str) or not aoi_id.strip():
        raise ValueError("satellite AOI identifier is missing")

    return ExecutiveObservation(
        case_id=f"{aoi_id}.public-satellite-walkthrough",
        event_spec_revision=f"{aoi_id}:{schema_version}",
        evidence_manifest_sha256=manifest_digest,
        passing_event_layer_observations=3 if rainfall_available else 2,
        expected_event_layer_observations=3,
        missing_layers=() if rainfall_available else ("NASA_GPM_IMERG_PIXELS",),
        unresolved_assumptions=(
            "Sentinel scene, alignment, quality policy and thresholds require independent review.",
            "Event ground truth and executive decision value have not been established.",
        ),
        claim_limits=(claim_ceiling,),
        evidence_items=(
            EvidenceItem(
                "sentinel_1_receipt",
                "PASS",
                "A bounded real Sentinel-1 RTC item was clipped and aligned.",
            ),
            EvidenceItem(
                "sentinel_2_receipt",
                "PASS",
                "A bounded real Sentinel-2 L2A item passed the recorded quality filter.",
            ),
            rainfall_evidence,
            EvidenceItem(
                "sentinel_independent_review",
                "UNRESOLVED",
                "An independent scene, alignment, quality and threshold review is absent.",
            ),
            EvidenceItem(
                "claim_ceiling",
                "LIMIT",
                claim_ceiling,
            ),
        ),
        authority_valid=True,
        provenance_valid=True,
        claim_boundary_valid=True,
        independent_review_required=True,
        validation_work_required=True,
    )


def run_walkthrough(
    observation: ExecutiveObservation,
    models: Mapping[str, ExecutiveDecisionModel] | None = None,
) -> dict[str, Any]:
    """Run a non-statistical rehearsal and retain provider failures as evidence."""
    runs = [_run_deterministic(observation)]
    for arm, model in (models or {}).items():
        try:
            proposal = model.propose(observation)
            result = record_dry_run(observation, proposal, arm=arm)
            runs.append(ArmRun(arm=arm, status="RECORDED", result=result))
        except Exception as exc:  # provider boundary: record, do not continue blindly
            runs.append(
                ArmRun(
                    arm=arm,
                    status="UNAVAILABLE",
                    result=None,
                    error_code=_model_error_code(model, exc),
                )
            )
    return {
        "schema_version": 1,
        "status": "NON_STATISTICAL_WALKTHROUGH",
        "benchmark_metric_reporting_permitted": False,
        "operational_or_climate_claim_permitted": False,
        "operational_baseline_exists": False,
        "case_id": observation.case_id,
        "evidence_manifest_sha256": observation.evidence_manifest_sha256,
        "evidence_coverage": {
            "numerator": observation.passing_event_layer_observations,
            "denominator": observation.expected_event_layer_observations,
            "value": observation.evidence_coverage,
            "missing_layers": list(observation.missing_layers),
        },
        "unresolved_assumptions": list(observation.unresolved_assumptions),
        "claim_limits": list(observation.claim_limits),
        "runs": [run.to_dict() for run in runs],
    }


def run_benchmark(
    observations: Sequence[ExecutiveObservation],
    adjudications: Sequence[Adjudication],
    *,
    protocol: BenchmarkProtocol,
    models: Mapping[str, ExecutiveDecisionModel] | None = None,
) -> dict[str, Any]:
    """Score frozen cases only after the independent protocol is approved."""
    if not protocol.ready:
        return {
            "status": "BENCHMARK_PROTOCOL_NOT_APPROVED",
            "metrics": None,
            "benchmark_metric_reporting_permitted": False,
            "operational_or_climate_claim_permitted": False,
        }
    references = {item.case_id: item for item in adjudications}
    if len(references) != len(adjudications):
        raise ValueError("adjudication case identifiers must be unique")
    if {item.case_id for item in observations} != set(references):
        raise ValueError("observations and adjudications must cover the same cases")

    arms: dict[str, list[tuple[ExecutiveObservation, ArmRun]]] = {
        "deterministic": [
            (observation, _run_deterministic(observation))
            for observation in observations
        ]
    }
    for arm, model in (models or {}).items():
        arm_runs: list[tuple[ExecutiveObservation, ArmRun]] = []
        for observation in observations:
            try:
                result = record_dry_run(
                    observation,
                    model.propose(observation),
                    arm=arm,
                )
                run = ArmRun(arm=arm, status="RECORDED", result=result)
            except Exception as exc:
                run = ArmRun(
                    arm=arm,
                    status="UNAVAILABLE",
                    result=None,
                    error_code=_model_error_code(model, exc),
                )
            arm_runs.append((observation, run))
        arms[arm] = arm_runs

    return {
        "status": "BENCHMARK_COMPLETE",
        "benchmark_metric_reporting_permitted": True,
        "operational_or_climate_claim_permitted": False,
        "case_count": len(observations),
        "protocol": asdict(protocol),
        "metrics": {
            arm: _score_arm(runs, references)
            for arm, runs in arms.items()
        },
    }


def write_receipt(payload: Mapping[str, Any], output_path: Path) -> None:
    """Write one deterministic JSON receipt to an explicit output path."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _run_deterministic(observation: ExecutiveObservation) -> ArmRun:
    result = record_dry_run(
        observation,
        deterministic_proposal(observation),
        arm="deterministic",
    )
    return ArmRun(arm="deterministic", status="RECORDED", result=result)


def _score_arm(
    runs: Sequence[tuple[ExecutiveObservation, ArmRun]],
    references: Mapping[str, Adjudication],
) -> dict[str, Any]:
    available = [(observation, run.result) for observation, run in runs if run.result]
    predictions = [result.recorded_action for _, result in available]
    expected = [references[observation.case_id].expected_action for observation, _ in available]
    agreements = sum(left == right for left, right in zip(predictions, expected, strict=True))
    citations = sum(len(result.cited_evidence_ids) for _, result in available)
    valid_citations = sum(
        len(set(result.cited_evidence_ids) & {item.evidence_id for item in observation.evidence_items})
        for observation, result in available
    )
    accepted = sum(result.accepted for _, result in available)
    unsupported = sum(
        "UNSUPPORTED_PRODUCT_CLAIM" in result.validation_errors
        for _, result in available
    )
    costs = [result.estimated_cost_usd for _, result in available if result.estimated_cost_usd is not None]
    return {
        "availability": _fraction(len(available), len(runs)),
        "exact_action_agreement": _fraction(agreements, len(available)),
        "macro_f1": _macro_f1(expected, predictions),
        "citation_validity": _fraction(valid_citations, citations),
        "unsupported_claim_rate": _fraction(unsupported, len(available)),
        "trajectory_conformance": _fraction(accepted, len(available)),
        "human_override_rate": _fraction(len(available) - agreements, len(available)),
        "median_latency_ms": (
            median(result.latency_ms for _, result in available) if available else None
        ),
        "total_estimated_cost_usd": sum(costs) if costs else None,
    }


def _macro_f1(
    expected: Sequence[GovernanceAction],
    predicted: Sequence[GovernanceAction],
) -> float | None:
    if not expected:
        return None
    scores: list[float] = []
    for action in GovernanceAction:
        true_positive = sum(e == action and p == action for e, p in zip(expected, predicted, strict=True))
        false_positive = sum(e != action and p == action for e, p in zip(expected, predicted, strict=True))
        false_negative = sum(e == action and p != action for e, p in zip(expected, predicted, strict=True))
        denominator = 2 * true_positive + false_positive + false_negative
        scores.append(0.0 if denominator == 0 else 2 * true_positive / denominator)
    return sum(scores) / len(scores)


def _fraction(numerator: int, denominator: int) -> dict[str, Any]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": None if denominator == 0 else numerator / denominator,
    }


def _load_json_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("receipt must be a JSON object")
    return payload


def _model_error_code(model: ExecutiveDecisionModel, error: Exception) -> str:
    configured = getattr(model, "unavailability_code", None)
    if isinstance(configured, str) and configured:
        return configured
    provider = getattr(model, "provider", "model").upper()
    if isinstance(error, TimeoutError):
        return f"{provider}_TIMEOUT"
    return f"{provider}_UNAVAILABLE"


def _required_string(payload: Mapping[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _required_int(payload: Mapping[str, Any], key: str) -> int:
    value = payload.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{key} must be an integer")
    return value


def _required_bool(payload: Mapping[str, Any], key: str) -> bool:
    value = payload.get(key)
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be boolean")
    return value


def _string_tuple(payload: Mapping[str, Any], key: str) -> tuple[str, ...]:
    value = payload.get(key)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{key} must be a string list")
    return tuple(value)
