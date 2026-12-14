"""Revision-bound receipts for the HydroShield thesis equations.

This module turns the pre-training equations into a small, JSON-safe receipt.
It records aggregate counts and diagnostics only; it never stores raw source
rows, identifiers, images, or model inputs.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from hashlib import sha256
from typing import Any

import json
import math

from hydroshield.evaluation.data_quality import (
    data_quality_rates,
    group_split_leakage,
    population_stability_index,
)


SCHEMA_VERSION = 1


def build_pretraining_equation_receipt(
    *,
    candidate_revision: str,
    source_name: str,
    present: Sequence[bool],
    contract_valid: Sequence[bool],
    group_ids: Sequence[str],
    splits: Sequence[str],
    shift_reference: Sequence[float],
    shift_comparison: Sequence[float],
    shift_bin_edges: Sequence[float],
    minimum_completeness: float,
    minimum_contract_validity: float,
) -> dict[str, Any]:
    """Build a deterministic aggregate receipt for pre-training review.

    Quality thresholds are required inputs because they must come from the
    pre-registered source contract. PSI remains diagnostic and cannot change
    the gate result.
    """
    revision = str(candidate_revision).strip()
    normalized_source = str(source_name).strip()
    if not revision:
        raise ValueError("candidate revision is required")
    if not normalized_source:
        raise ValueError("source name is required")
    for name, threshold in (
        ("minimum completeness", minimum_completeness),
        ("minimum contract validity", minimum_contract_validity),
    ):
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
            raise ValueError(f"{name} must be numeric")
        if not math.isfinite(float(threshold)) or not 0.0 <= float(threshold) <= 1.0:
            raise ValueError(f"{name} must be between zero and one")

    quality = data_quality_rates(present, contract_valid)
    leakage = group_split_leakage(group_ids, splits)
    shift = population_stability_index(
        shift_reference,
        shift_comparison,
        bin_edges=shift_bin_edges,
    )
    thresholds = {
        "minimum_completeness": float(minimum_completeness),
        "minimum_contract_validity": float(minimum_contract_validity),
    }
    quality_passes = (
        quality["completeness_rate"] >= thresholds["minimum_completeness"]
        and quality["contract_validity_rate"]
        >= thresholds["minimum_contract_validity"]
    )
    leakage_passes = bool(leakage["passes_zero_leakage_gate"])
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "candidate_revision": revision,
        "source_name": normalized_source,
        "data_quality": quality,
        "quality_thresholds": thresholds,
        "passes_quality_thresholds": quality_passes,
        "split_leakage": leakage,
        "shift_diagnostic": shift,
        "pretraining_math_gate_passes": quality_passes and leakage_passes,
        "decision_note": "PSI is diagnostic only and does not authorize training.",
    }
    return {**payload, "receipt_sha256": _payload_sha256(payload)}


def validate_pretraining_equation_receipt(
    receipt: Mapping[str, Any] | None,
    *,
    candidate_revision: str,
) -> tuple[tuple[str, ...], dict[str, Any]]:
    """Validate a receipt without trusting its derived booleans or digest."""
    if not isinstance(receipt, Mapping):
        return ("EQUATION_RECEIPT_MISSING",), {}

    codes: list[str] = []
    if receipt.get("schema_version") != SCHEMA_VERSION:
        codes.append("EQUATION_RECEIPT_SCHEMA_INVALID")
    if receipt.get("candidate_revision") != candidate_revision:
        codes.append("EQUATION_RECEIPT_REVISION_MISMATCH")
    if not str(receipt.get("source_name", "")).strip():
        codes.append("EQUATION_RECEIPT_SOURCE_MISSING")

    digest = str(receipt.get("receipt_sha256", ""))
    unsigned = {key: value for key, value in receipt.items() if key != "receipt_sha256"}
    if not _is_sha256(digest) or digest != _payload_sha256(unsigned):
        codes.append("EQUATION_RECEIPT_HASH_INVALID")

    quality = receipt.get("data_quality")
    thresholds = receipt.get("quality_thresholds")
    quality_passes = False
    if not isinstance(quality, Mapping) or not isinstance(thresholds, Mapping):
        codes.append("EQUATION_QUALITY_INVALID")
    else:
        quality_passes = _validate_quality(quality, thresholds, codes)

    leakage = receipt.get("split_leakage")
    leakage_passes = False
    if not isinstance(leakage, Mapping):
        codes.append("EQUATION_LEAKAGE_INVALID")
    else:
        leakage_passes = _validate_leakage(leakage, codes)

    shift = receipt.get("shift_diagnostic")
    if not isinstance(shift, Mapping) or shift.get("diagnostic_only") is not True:
        codes.append("EQUATION_SHIFT_DIAGNOSTIC_INVALID")
    elif not _finite_nonnegative(shift.get("psi")):
        codes.append("EQUATION_SHIFT_DIAGNOSTIC_INVALID")
    elif not all(
        isinstance(shift.get(key), int) and shift[key] > 0
        for key in ("reference_count", "comparison_count")
    ):
        codes.append("EQUATION_SHIFT_DIAGNOSTIC_INVALID")

    expected_gate = quality_passes and leakage_passes
    if receipt.get("passes_quality_thresholds") is not quality_passes:
        codes.append("EQUATION_QUALITY_GATE_INCONSISTENT")
    if receipt.get("pretraining_math_gate_passes") is not expected_gate:
        codes.append("EQUATION_GATE_INCONSISTENT")
    if not expected_gate:
        codes.append("PRETRAINING_EQUATION_GATE_FAILED")

    evidence = {
        "source_name": receipt.get("source_name"),
        "expected_count": quality.get("expected_count")
        if isinstance(quality, Mapping)
        else None,
        "completeness_rate": quality.get("completeness_rate")
        if isinstance(quality, Mapping)
        else None,
        "contract_validity_rate": quality.get("contract_validity_rate")
        if isinstance(quality, Mapping)
        else None,
        "leakage_count": leakage.get("leakage_count")
        if isinstance(leakage, Mapping)
        else None,
        "psi": shift.get("psi") if isinstance(shift, Mapping) else None,
        "psi_role": "diagnostic_only",
        "pretraining_math_gate_passes": expected_gate,
    }
    return tuple(dict.fromkeys(codes)), evidence


def _validate_quality(
    quality: Mapping[str, Any],
    thresholds: Mapping[str, Any],
    codes: list[str],
) -> bool:
    count_keys = (
        "expected_count",
        "observed_count",
        "missing_count",
        "contract_valid_count",
    )
    if not all(isinstance(quality.get(key), int) for key in count_keys):
        codes.append("EQUATION_QUALITY_COUNTS_INVALID")
        return False
    expected = quality["expected_count"]
    observed = quality["observed_count"]
    missing = quality["missing_count"]
    valid = quality["contract_valid_count"]
    if expected < 1 or not 0 <= valid <= observed <= expected or missing != expected - observed:
        codes.append("EQUATION_QUALITY_COUNTS_INVALID")
        return False

    completeness = quality.get("completeness_rate")
    validity = quality.get("contract_validity_rate")
    conditional = quality.get("conditional_validity_rate")
    missingness = quality.get("missingness_rate")
    numeric_rates = (completeness, validity, conditional, missingness)
    if not all(_unit_interval(value) for value in numeric_rates):
        codes.append("EQUATION_QUALITY_RATES_INVALID")
        return False
    expected_values = (
        observed / expected,
        valid / expected,
        valid / observed if observed else 0.0,
        missing / expected,
    )
    if any(
        not math.isclose(float(actual), expected_value, rel_tol=0.0, abs_tol=1e-12)
        for actual, expected_value in zip(numeric_rates, expected_values, strict=True)
    ):
        codes.append("EQUATION_QUALITY_RATES_INCONSISTENT")
        return False

    minimum_completeness = thresholds.get("minimum_completeness")
    minimum_validity = thresholds.get("minimum_contract_validity")
    if not _unit_interval(minimum_completeness) or not _unit_interval(minimum_validity):
        codes.append("EQUATION_QUALITY_THRESHOLDS_INVALID")
        return False
    return float(completeness) >= float(minimum_completeness) and float(
        validity
    ) >= float(minimum_validity)


def _validate_leakage(leakage: Mapping[str, Any], codes: list[str]) -> bool:
    group_count = leakage.get("group_count")
    leakage_count = leakage.get("leakage_count")
    leakage_rate = leakage.get("leakage_group_rate")
    leaking_groups = leakage.get("leaking_groups")
    if (
        not isinstance(group_count, int)
        or group_count < 1
        or not isinstance(leakage_count, int)
        or not 0 <= leakage_count <= group_count
        or not _unit_interval(leakage_rate)
        or not isinstance(leaking_groups, list)
        or len(leaking_groups) != leakage_count
    ):
        codes.append("EQUATION_LEAKAGE_INVALID")
        return False
    if not math.isclose(
        float(leakage_rate), leakage_count / group_count, rel_tol=0.0, abs_tol=1e-12
    ):
        codes.append("EQUATION_LEAKAGE_INCONSISTENT")
        return False
    expected_pass = leakage_count == 0
    if leakage.get("passes_zero_leakage_gate") is not expected_pass:
        codes.append("EQUATION_LEAKAGE_GATE_INCONSISTENT")
        return False
    return expected_pass


def _payload_sha256(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    return sha256(encoded).hexdigest()


def _is_sha256(value: str) -> bool:
    return len(value) == 64 and all(character in "0123456789abcdef" for character in value)


def _unit_interval(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
        and 0.0 <= float(value) <= 1.0
    )


def _finite_nonnegative(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
        and float(value) >= 0.0
    )
