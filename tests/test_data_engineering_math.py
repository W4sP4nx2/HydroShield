import json
import math

import pytest

from hydroshield.evaluation.data_quality import (
    acknowledgement_time_comparison,
    data_quality_rates,
    group_split_leakage,
    population_stability_index,
)


def test_data_quality_rates_preserve_expected_denominator() -> None:
    result = data_quality_rates(
        present=[True, True, False, True],
        contract_valid=[True, False, False, True],
    )
    assert result == {
        "expected_count": 4,
        "observed_count": 3,
        "missing_count": 1,
        "contract_valid_count": 2,
        "missingness_rate": 0.25,
        "completeness_rate": 0.75,
        "contract_validity_rate": 0.5,
        "conditional_validity_rate": 2 / 3,
    }


def test_data_quality_rejects_valid_but_absent_record() -> None:
    with pytest.raises(ValueError, match="cannot be absent"):
        data_quality_rates([False], [True])


def test_data_quality_rejects_string_boolean_flags() -> None:
    with pytest.raises(ValueError, match="must be booleans"):
        data_quality_rates(["False"], [False])  # type: ignore[list-item]


def test_group_split_leakage_reports_exact_groups() -> None:
    result = group_split_leakage(
        group_ids=["station-a", "station-a", "station-b"],
        splits=["train", "test", "test"],
    )
    assert result["leakage_count"] == 1
    assert result["leaking_groups"] == ["station-a"]
    assert result["leakage_group_rate"] == 0.5
    assert result["passes_zero_leakage_gate"] is False


def test_population_stability_index_is_zero_for_equal_distributions() -> None:
    result = population_stability_index(
        [0.0, 1.0, 2.0, 3.0],
        [0.0, 1.0, 2.0, 3.0],
        bin_edges=[-math.inf, 1.5, math.inf],
    )
    assert result["psi"] == pytest.approx(0.0)
    assert sum(result["reference_counts"]) == 4
    assert sum(result["comparison_counts"]) == 4
    assert result["diagnostic_only"] is True
    json.dumps(result, allow_nan=False)


def test_population_stability_index_rejects_unbounded_edges() -> None:
    with pytest.raises(ValueError, match="start at -inf"):
        population_stability_index(
            [0.0, 1.0],
            [0.0, 1.0],
            bin_edges=[0.0, 1.0],
        )


def test_acknowledgement_time_comparison_implements_relative_reduction() -> None:
    result = acknowledgement_time_comparison(
        baseline_minutes=[20.0, 40.0, 60.0],
        pilot_minutes=[10.0, 20.0, 30.0],
    )
    assert result["baseline_median_minutes"] == 40.0
    assert result["pilot_median_minutes"] == 20.0
    assert result["relative_median_reduction_percent"] == 50.0


def test_acknowledgement_comparison_rejects_zero_baseline() -> None:
    with pytest.raises(ValueError, match="baseline median must be positive"):
        acknowledgement_time_comparison([0.0], [0.0])
