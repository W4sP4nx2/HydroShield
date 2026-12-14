import csv
import json
from pathlib import Path

import pytest

from hydroshield.cli.attach_intake_reviews import main
from hydroshield.evaluation.intake_replay import evaluate_intake
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput


@pytest.fixture
def inputs(tmp_path):
    example = (
        Path(__file__).resolve().parents[1]
        / "configs"
        / "mt_crosby_replay.example.json"
    )
    base = json.loads(example.read_text())
    base["schedule"]["start"] = "2024-02-02T00:00:00+10:00"
    calendar = tmp_path / "calendar.csv"
    calendar.write_text(
        "local_date,point_id,eligibility,operating_status,monitoring_coverage,notes\n"
        "2024-02-02,DEMO-POINT,eligible,operating,complete,No reviews\n"
        "2024-02-03,DEMO-POINT,ineligible,offline,none,Outage\n"
        "2024-02-04,DEMO-POINT,eligible,operating,complete,\n"
    )
    reviews = tmp_path / "reviews.csv"
    with reviews.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(
            handle,
            ["review_id", "point_id", "surfaced_at", "requires_review", "case_id"],
        )
        writer.writeheader()
        writer.writerows(base.pop("adjudicated_reviews"))
    del base["eligible_local_days"]
    base_path = tmp_path / "base.json"
    base_path.write_text(json.dumps(base))
    return base_path, calendar, reviews, tmp_path / "merged.json"


def convert(inputs, *, complete=True):
    base, calendar, reviews, output = inputs
    return main(
        [
            str(base),
            "--calendar",
            str(calendar),
            "--calendar-revision",
            "calendar-v2",
            "--output",
            str(output),
            *(
                ["--reviews", str(reviews), "--reviews-revision", "reviews-v2"]
                if complete
                else ["--reviews-unavailable"]
            ),
        ]
    )


def test_csv_merges_routine_days_distinct_from_outages(inputs):
    assert convert(inputs) == 0
    bundle = json.loads(inputs[-1].read_text())
    assert bundle["eligible_local_days"] == ["2024-02-02", "2024-02-04"]
    assert bundle["source_revisions"]["calendar"] == "calendar-v2"
    assert bundle["source_revisions"]["reviews"] == "reviews-v2"
    assert bundle["adjudicated_reviews"][2]["requires_review"] is False
    assert bundle["adjudicated_reviews"][2]["case_id"] is None
    result = evaluate_intake(IntakeReplayInput.model_validate(bundle))
    assert (
        result["historical_review_workload"]["metrics"]["false_reviews_per_station_day"]
        == 0.5
    )


def test_missing_review_export_is_null(inputs):
    assert convert(inputs, complete=False) == 0
    bundle = json.loads(inputs[-1].read_text())
    assert bundle["adjudicated_reviews"] is None
    assert "reviews" not in bundle["source_revisions"]


def test_confirmed_zero_rows_is_a_complete_empty_log(inputs):
    inputs[2].write_text(
        "review_id,point_id,surfaced_at,requires_review,case_id\n,,,,\n"
    )
    assert convert(inputs) == 0
    assert json.loads(inputs[-1].read_text())["adjudicated_reviews"] == []


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        (
            "2024-02-02,DEMO-POINT,eligible,operating,complete,No reviews\n",
            "",
            "missing: 2024-02-02",
        ),
        ("DEMO-POINT,ineligible", "DEMO-POINT,pending", "confirm eligibility"),
        (
            "DEMO-POINT,ineligible",
            "WEST-BANK,ineligible",
            "must match the replay bundle",
        ),
    ],
)
def test_unresolved_calendar_does_not_write_json(inputs, capsys, old, new, reason):
    calendar = inputs[1]
    calendar.write_text(calendar.read_text().replace(old, new))
    assert convert(inputs) == 2
    assert reason in capsys.readouterr().err
    assert not inputs[-1].exists()


def test_unresolved_verdict_does_not_become_a_false_review(inputs, capsys):
    reviews = inputs[2]
    reviews.write_text(reviews.read_text(encoding="utf-8-sig").replace(",False,", ",,"))
    assert convert(inputs) == 2
    assert "requires_review must be true or false" in capsys.readouterr().err
    assert not inputs[-1].exists()
