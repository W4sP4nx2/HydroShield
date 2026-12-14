from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from hydroshield.water_quality import (
    FEATURE_COLUMNS,
    TARGET_COLUMN,
    binary_probability_metrics,
    canonicalize_potability_frame,
    expected_calibration_error,
    profile_table,
)


def _source_frame(rows: int = 20) -> pd.DataFrame:
    target = np.tile([0, 1], rows // 2)
    return pd.DataFrame(
        {
            "ph": np.linspace(6.0, 8.0, rows),
            "Hardness": np.linspace(100, 200, rows),
            "Solids": np.linspace(1_000, 10_000, rows),
            "Chloramines": np.linspace(4, 8, rows),
            "Sulfate": np.linspace(200, 400, rows),
            "Conductivity": np.linspace(300, 500, rows),
            "Organic_carbon": np.linspace(5, 15, rows),
            "Trihalomethanes": np.linspace(40, 80, rows),
            "Turbidity": np.linspace(2, 6, rows),
            "Potability": target,
        }
    )


def test_canonicalization_is_deterministic_and_preserves_missingness() -> None:
    source = _source_frame()
    source.loc[0, "ph"] = np.nan
    first = canonicalize_potability_frame(source, folds=2, seed=7)
    second = canonicalize_potability_frame(source, folds=2, seed=7)
    pd.testing.assert_frame_equal(first, second)
    assert tuple(first.columns[3:12]) == FEATURE_COLUMNS
    assert first.loc[0, "ph"] != first.loc[0, "ph"]
    assert set(first[TARGET_COLUMN]) == {0, 1}
    assert set(first["exploratory_fold"]) == {0, 1}
    assert first["sample_id"].is_unique


def test_canonicalization_rejects_missing_schema_and_nonbinary_target() -> None:
    with pytest.raises(ValueError, match="missing required columns"):
        canonicalize_potability_frame(_source_frame().drop(columns="Sulfate"))
    source = _source_frame()
    source.loc[0, "Potability"] = 2
    with pytest.raises(ValueError, match="binary labels"):
        canonicalize_potability_frame(source)


def test_calibration_error_is_zero_for_perfect_probabilities() -> None:
    assert expected_calibration_error([0, 0, 1, 1], [0.0, 0.0, 1.0, 1.0]) == 0.0
    with pytest.raises(ValueError, match="matching 1-D"):
        expected_calibration_error([0, 1], [0.5])


def test_binary_metrics_report_confusion_derived_rates() -> None:
    metrics = binary_probability_metrics([0, 0, 1, 1], [0.1, 0.8, 0.9, 0.2])
    assert metrics["sensitivity"] == 0.5
    assert metrics["specificity"] == 0.5
    assert metrics["balanced_accuracy"] == 0.5


def test_profile_table_does_not_return_row_values(tmp_path: Path) -> None:
    frame = pd.DataFrame({"a": [1, 1, None], "b": ["x", "x", "z"]})
    report = profile_table(frame)
    assert report["rows"] == 3
    assert report["missing_by_column"] == {"a": 1}
    assert report["duplicate_rows"] == 1
    assert "records" not in report
