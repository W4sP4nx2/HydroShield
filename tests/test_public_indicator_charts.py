import json
from pathlib import Path

import pytest

from hydroshield.cli.public_indicator_charts import render_buoy_transfer, render_charts


@pytest.fixture
def replay():
    return {
        "nasa_rainfall": {
            "window_utc": {"start": "2023-10-12T03:00:00Z", "end": "2023-10-13T03:00:00Z"},
            "local_day": "2023-10-12",
            "accumulation_mm": 4.25,
            "half_hour_rates_mm_h": [0, 8.5] + [0] * 46,
        },
        "water_quality": {
            "metrics": {
                "field_only": {"average_precision": 0.3},
                "field_and_imagery": {"average_precision": 0.65},
            },
            "constant_score_ap": 0.5,
            "images_acquired_after_sampling": 3,
            "holdout_count": 12,
            "maximum_acquisition_lag_minutes": 45,
        },
        "flood_model": {
            "events": [{
                "countries": "A & B <test>", "date": "2026-02-03",
                "iou": {"fixed_post": 0.0004, "fixed_transition": 0.65},
            }],
            "event_mean_iou": {"fixed_post": 0.0004, "fixed_transition": 0.65},
        },
    }


def test_charts_preserve_local_half_hours_and_shared_percentage_scale(replay):
    markup = render_charts(replay)
    assert markup.count("<i title=") == 48
    assert "8.50 mm/h at 00:30 local time" in markup
    assert "3 of 12 samples" in markup
    assert markup.count("width:65.000000%") == 2
    assert "A &amp; B &lt;test&gt;" in markup
    assert "&lt;0.1%" in markup


def test_charts_reject_incomplete_day_and_out_of_range_scores(replay):
    replay["nasa_rainfall"]["half_hour_rates_mm_h"].pop()
    with pytest.raises(ValueError, match="full local day"):
        render_charts(replay)
    replay["nasa_rainfall"]["half_hour_rates_mm_h"].append(0)
    replay["water_quality"]["constant_score_ap"] = 1.01
    with pytest.raises(ValueError, match="fraction"):
        render_charts(replay)


def test_buoy_cards_label_training_and_forecast_endpoints():
    study = Path(__file__).resolve().parents[1] / "outputs/HydroShield-public-study.json"
    markup = render_buoy_transfer(json.loads(study.read_text())["buoy_transfer"])
    assert "4.962 FNU below the 9.98515 FNU research threshold" in markup
    assert markup.count("Trained 2026-12-13 UTC") == 2
    assert markup.count("2024-11-01 on the source clock") == 2
    assert "270 windows that ended at or below the threshold" in markup
    assert "257 windows that ended at or below the threshold" in markup
    assert "Multiple windows can count the same episode" in markup
