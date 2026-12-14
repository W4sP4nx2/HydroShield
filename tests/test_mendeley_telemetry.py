from datetime import datetime, timedelta

import pytest

from hydroshield.evaluation.mendeley_telemetry import TurbiditySeries, window_status


@pytest.mark.parametrize(
    ("offsets", "missing", "expected"),
    [
        ([-30, -25, -20, -15, -10, -5, 0], {0}, "complete"),
        ([-30, -25, -20, -15, -10, -5], {-15}, "incomplete"),
        ([-25, -20, -15, -10, -5], set(), "incomplete"),
        ([-30, -25, -20, -20, -15, -5], set(), "duplicate_timestamp"),
        ([-30, -25, -20, -15, -10, -4], set(), "irregular_spacing"),
        ([0], set(), "no_sample"),
    ],
)
def test_prior_window_checks_spacing_duplicates_and_excludes_the_log_timestamp(
    offsets, missing, expected
):
    visit = datetime(2022, 4, 25, 10, 30)
    readings = TurbiditySeries(
        "fixture",
        "FNU",
        [visit + timedelta(minutes=offset) for offset in offsets],
        [offset not in missing for offset in offsets],
        {},
    )
    assert window_status(readings, visit, 30) == expected
