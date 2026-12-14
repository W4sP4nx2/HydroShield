"""Auditable data-engineering equations used by the HydroShield thesis.

The functions in this module operate on frozen counts or arrays and return the
numerators and denominators with every rate. They do not infer expected records,
repair missing data, select thresholds, or authorize a release.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import math
import numpy as np


def data_quality_rates(
    present: Sequence[bool],
    contract_valid: Sequence[bool],
) -> dict[str, int | float]:
    """Calculate missingness, completeness, and contract validity.

    Each position represents one independently defined expected observation.
    ``present`` states whether a record arrived. ``contract_valid`` states
    whether the arrived record passed its source contract. A valid record cannot
    be absent. The caller must construct this expected-observation registry
    before looking at received rows.
    """
    if len(present) != len(contract_valid):
        raise ValueError("present and contract-valid inputs must align")
    if len(present) == 0:
        raise ValueError("at least one expected observation is required")

    boolean_types = (bool, np.bool_)
    if any(not isinstance(value, boolean_types) for value in present):
        raise ValueError("present flags must be booleans")
    if any(not isinstance(value, boolean_types) for value in contract_valid):
        raise ValueError("contract-valid flags must be booleans")
    present_flags = [bool(value) for value in present]
    valid_flags = [bool(value) for value in contract_valid]
    if any(
        valid and not observed
        for observed, valid in zip(present_flags, valid_flags, strict=True)
    ):
        raise ValueError("a contract-valid observation cannot be absent")

    expected_count = len(present_flags)
    observed_count = sum(present_flags)
    valid_count = sum(valid_flags)
    missing_count = expected_count - observed_count
    return {
        "expected_count": expected_count,
        "observed_count": observed_count,
        "missing_count": missing_count,
        "contract_valid_count": valid_count,
        "missingness_rate": missing_count / expected_count,
        "completeness_rate": observed_count / expected_count,
        "contract_validity_rate": valid_count / expected_count,
        "conditional_validity_rate": (
            valid_count / observed_count if observed_count else 0.0
        ),
    }


def group_split_leakage(
    group_ids: Sequence[str],
    splits: Sequence[str],
) -> dict[str, Any]:
    """Count dependency groups assigned to more than one split."""
    if len(group_ids) != len(splits):
        raise ValueError("group and split inputs must align")
    if len(group_ids) == 0:
        raise ValueError("at least one group assignment is required")

    assignments: dict[str, set[str]] = {}
    for group_id, split in zip(group_ids, splits, strict=True):
        normalized_group = str(group_id).strip()
        normalized_split = str(split).strip()
        if not normalized_group or not normalized_split:
            raise ValueError("group IDs and split names must be non-empty")
        assignments.setdefault(normalized_group, set()).add(normalized_split)

    leaking_groups = sorted(
        group for group, assigned_splits in assignments.items() if len(assigned_splits) > 1
    )
    group_count = len(assignments)
    leakage_count = len(leaking_groups)
    return {
        "group_count": group_count,
        "leakage_count": leakage_count,
        "leakage_group_rate": leakage_count / group_count,
        "leaking_groups": leaking_groups,
        "passes_zero_leakage_gate": leakage_count == 0,
    }


def population_stability_index(
    reference: Sequence[float],
    comparison: Sequence[float],
    *,
    bin_edges: Sequence[float],
    epsilon: float = 1e-6,
) -> dict[str, Any]:
    """Calculate PSI using bin edges frozen on reference data.

    The first and last edges must be negative and positive infinity so no value
    disappears from the diagnostic. PSI is returned as a diagnostic only; this
    function intentionally does not attach a universal release threshold.
    """
    reference_values = np.asarray(reference, dtype=np.float64)
    comparison_values = np.asarray(comparison, dtype=np.float64)
    edges = np.asarray(bin_edges, dtype=np.float64)

    if reference_values.ndim != 1 or comparison_values.ndim != 1:
        raise ValueError("reference and comparison values must be one-dimensional")
    if not reference_values.size or not comparison_values.size:
        raise ValueError("reference and comparison values must be non-empty")
    if not np.all(np.isfinite(reference_values)) or not np.all(
        np.isfinite(comparison_values)
    ):
        raise ValueError("reference and comparison values must be finite")
    if edges.ndim != 1 or edges.size < 2 or not np.all(np.diff(edges) > 0):
        raise ValueError("bin edges must be a strictly increasing one-dimensional sequence")
    if not np.isneginf(edges[0]) or not np.isposinf(edges[-1]):
        raise ValueError("bin edges must start at -inf and end at inf")
    if not math.isfinite(epsilon) or epsilon <= 0:
        raise ValueError("epsilon must be finite and positive")

    reference_counts, _ = np.histogram(reference_values, bins=edges)
    comparison_counts, _ = np.histogram(comparison_values, bins=edges)
    reference_proportions = reference_counts / reference_values.size
    comparison_proportions = comparison_counts / comparison_values.size
    terms = (comparison_proportions - reference_proportions) * np.log(
        (comparison_proportions + epsilon) / (reference_proportions + epsilon)
    )
    serialized_edges: list[float | str] = []
    for edge in edges:
        if np.isneginf(edge):
            serialized_edges.append("-inf")
        elif np.isposinf(edge):
            serialized_edges.append("inf")
        else:
            serialized_edges.append(float(edge))
    return {
        "psi": float(np.sum(terms)),
        "bin_edges": serialized_edges,
        "reference_counts": reference_counts.astype(int).tolist(),
        "comparison_counts": comparison_counts.astype(int).tolist(),
        "reference_proportions": reference_proportions.tolist(),
        "comparison_proportions": comparison_proportions.tolist(),
        "bin_terms": terms.tolist(),
        "reference_count": int(reference_values.size),
        "comparison_count": int(comparison_values.size),
        "diagnostic_only": True,
    }


def acknowledgement_time_comparison(
    baseline_minutes: Sequence[float],
    pilot_minutes: Sequence[float],
) -> dict[str, float | int]:
    """Compare acknowledged-case medians using the frozen thesis equation.

    This comparison is never reported alone. The caller must also report
    acknowledgement coverage and unacknowledged counts for both periods.
    """

    def _validated(values: Sequence[float], name: str) -> np.ndarray:
        array = np.asarray(values, dtype=np.float64)
        if array.ndim != 1 or not array.size:
            raise ValueError(
                f"{name} acknowledgement minutes must be one-dimensional and non-empty"
            )
        if not np.all(np.isfinite(array)) or np.any(array < 0):
            raise ValueError(f"{name} acknowledgement minutes must be finite and non-negative")
        return array

    baseline = _validated(baseline_minutes, "baseline")
    pilot = _validated(pilot_minutes, "pilot")
    baseline_median = float(np.median(baseline))
    pilot_median = float(np.median(pilot))
    if baseline_median <= 0:
        raise ValueError("baseline median must be positive for relative change")
    return {
        "baseline_acknowledged_count": int(baseline.size),
        "pilot_acknowledged_count": int(pilot.size),
        "baseline_median_minutes": baseline_median,
        "pilot_median_minutes": pilot_median,
        "relative_median_reduction_percent": (
            100.0 * (baseline_median - pilot_median) / baseline_median
        ),
    }
