import pytest

from hydroshield.cli.rise_cards import render_rise_cards


@pytest.fixture
def study():
    forecasts = {}
    for minutes, eligible in (("30", 10), ("120", 16)):
        methods = {}
        for key, hits in (("current", 4), ("slope", 0), ("logistic", 3), ("base", 5), ("lora", 6)):
            methods[key] = {
                "trigger": 0.35, "detected": hits, "reviews": hits + 5,
                "false": 3, "unknown": 2, "ap": None,
            }
        forecasts[minutes] = {
            "eligible_crossings": eligible, "trained_at_utc": "2026-12-10T00:10:00+01:00",
            "example": {"at": "2025-07-02T13:30:00Z", "current_fnu": 7.25, "score": .21},
            "methods": methods,
        }
    return {
        "first_utc": "2025-03-01T11:00:00Z", "last_utc": "2025-07-02T13:30:00Z",
        "approved": 5290, "cutoff_fnu": 9.5, "observed_crossings": 20, "forecasts": forecasts,
    }


def test_cards_show_actual_daily_workload_and_same_scale_for_both_horizons(study):
    html = render_rise_cards(study)
    assert "2025-03-01 to 2025-07-02 UTC" in html
    assert "5,290 approved readings" in html
    assert "20 observed crossings above 9.5 FNU" in html
    assert "up to one simulated review per UTC day" in html
    assert html.count("<details>") == html.count("<summary>") == 2
    assert "<script" not in html
    assert html.count("scale 0–20") == 2
    assert html.count("width:30.000000%") == 2
    assert html.count("width:0.000000%") == 2
    assert html.count('class="track"') == 10
    for name in ("Base model", "Logistic regression", "Recent slope"):
        assert html.count(name) == 2
    for article, total in zip(html.split("<article ")[1:], (10, 16), strict=True):
        summary = article.split("<details>")[0]
        assert f"6 of {total}" in summary
        assert "11 reviews · 3 false · 2 unknown" in summary
        assert f"4 of {total}" in summary
        assert "9 reviews · 3 false · 2 unknown" in summary


def test_cards_label_utc_training_and_distinguish_cutoff_equality(study):
    study["forecasts"]["120"]["example"]["current_fnu"] = 9.5
    html = render_rise_cards(study)
    assert "7.250 FNU · 2.250 FNU below cutoff" in html
    assert "9.500 FNU · at cutoff" in html
    assert html.count("LoRA score 0.2100 · review trigger 0.3500") == 2
    assert html.count("2026-12-09 UTC") == 2
    assert html.count("2025-07-02 13:30 UTC") == 2


def test_cards_reject_misleading_scales_and_unzoned_times(study):
    run = study["forecasts"]["30"]
    run["methods"]["lora"]["detected"] = 11
    with pytest.raises(ValueError, match="Detections"):
        render_rise_cards(study)
    run["eligible_crossings"] = 21
    with pytest.raises(ValueError, match="Eligible"):
        render_rise_cards(study)
    run["eligible_crossings"] = 12
    run["example"]["at"] = "2025-07-02T01:30:00"
    with pytest.raises(ValueError, match="UTC offsets"):
        render_rise_cards(study)
