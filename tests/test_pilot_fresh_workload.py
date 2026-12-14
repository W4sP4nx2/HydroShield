import json
from pathlib import Path
from statistics import mean

import pytest

from backend.pilot_dashboard import fresh_scenarios, pilot_scenarios
from hydroshield.research_runs import receipt_digest


FIXTURE = Path("configs/water_workflow_pilot.synthetic.json")


def test_golden_workload_replay():
    golden = json.loads(FIXTURE.with_suffix(".golden.json").read_text())
    scenario = pilot_scenarios(FIXTURE)[golden["scenario"]]
    comparison, replay = scenario["comparison"], scenario["replay"]
    audit = replay["workload_audit"]
    outcome = comparison["pilot"]
    acknowledgement = outcome["acknowledgement"]
    actual = {
        "schema_version": 1,
        "scenario": "workload_replay",
        "matched_cohort_sha256": comparison["matched_cohort_sha256"],
        "comparison_sha256": receipt_digest(comparison),
        "replay_sha256": replay["replay_sha256"],
        "decision": comparison["decision"],
        "guardrail_failures": comparison["guardrail_failures"],
        "acknowledged_mature_cases": [
            acknowledgement["acknowledged_cases"],
            acknowledgement["mature_cases"],
        ],
        "review_burden": outcome["review_burden"],
        "suppressed_review_ids": [
            row["review_id"]
            for row in audit["false_review_trace"]
            if row["earlier_review_id"]
        ],
        "warranted_review_ids": audit["warranted_review_ids"],
    }
    assert actual == golden


def test_fresh_cohort_stays_matched_and_rejects_promotion_after_deduplication():
    result = pilot_scenarios(FIXTURE)
    before, after = result["fresh_matched"], result["fresh_workload"]
    original = result["workload_replay"]
    assert before["gate"] == after["gate"] == "MATCHED"
    assert (
        before["pilot_binding"] == after["pilot_binding"] == after["baseline_binding"]
    )
    assert (
        after["pilot_binding"]["case_roster_sha256"]
        != original["pilot_binding"]["case_roster_sha256"]
    )
    assert (
        after["pilot_binding"]["station_day_calendar_sha256"]
        != original["pilot_binding"]["station_day_calendar_sha256"]
    )
    assert (
        after["comparison"]["matched_cohort_sha256"]
        != original["comparison"]["matched_cohort_sha256"]
    )
    assert after["case_drilldown"] == before["case_drilldown"]
    assert (
        after["replay"]["workload_policy_revision"] == original["replay"]["replay_id"]
    )
    assert after["comparison"]["decision"] == "HOLD"
    assert after["comparison"]["guardrail_failures"] == [
        "FALSE_REVIEWS_PER_STATION_DAY_INCREASED",
        "TOTAL_REVIEWS_PER_STATION_DAY_INCREASED",
    ]
    assert before["comparison"]["pilot"]["review_burden"] == {
        "false_review_count": 4,
        "total_review_count": 12,
        "station_days": 8,
    }
    assert after["comparison"]["pilot"]["review_burden"] == {
        "false_review_count": 2,
        "total_review_count": 10,
        "station_days": 8,
    }
    audit = after["replay"]["workload_audit"]
    assert audit["warranted_review_ids"] == [
        f"FRESH-{index:02d}-review" for index in range(1, 9)
    ]
    assert {
        row["review_id"]: row["earlier_review_id"]
        for row in audit["false_review_trace"]
    } == {
        "FRESH-distinct-1": None,
        "FRESH-distinct-2": None,
        "FRESH-duplicate-1": "FRESH-02-review",
        "FRESH-duplicate-2": "FRESH-04-review",
    }
    assert [
        (row["earlier_review_id"], row["later_review_id"], row["different_field"])
        for row in audit["similar_warranted"]
    ] == [
        ("FRESH-02-review", "FRESH-03-review", "Payload digest"),
        ("FRESH-04-review", "FRESH-05-review", "Packet ID"),
    ]


def test_workload_line_minimizes_mse_at_the_chosen_slope():
    fit = pilot_scenarios(FIXTURE)["fresh_workload"]["workload_fit"]
    points = fit["points"]
    assert [point["reviews"] for point in points] == [0, 1, 0, 1, 1, 2, 2, 3]
    assert fit["best_slope"] == pytest.approx(8 / 21)
    assert fit["best_intercept"] == pytest.approx(-13 / 28)

    def mse_at(fraction):
        return mean(
            (
                point["reviews"]
                - (
                    fit["mean_reviews"]
                    + fraction * fit["best_slope"] * (point["day"] - fit["mean_day"])
                )
            )
            ** 2
            for point in points
        )

    assert fit["flat_mse"] == pytest.approx(mse_at(0))
    assert fit["best_mse"] == pytest.approx(mse_at(1))
    assert mse_at(0) > mse_at(0.5) > mse_at(1) < mse_at(1.5)


def test_fresh_evaluation_requires_the_same_workload_policy():
    with pytest.raises(ValueError, match="same workload policy revision"):
        fresh_scenarios(
            FIXTURE.with_suffix(".fresh.json"),
            "different-policy",
            FIXTURE.with_suffix(".review_gate.json"),
        )
