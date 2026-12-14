import csv
import json
from hashlib import sha256
from pathlib import Path

import pytest

from hydroshield.cli.attach_intake_reviews import main as attach_reviews
from hydroshield.cli.build_intake_base import RULE_COLUMNS, main as build_base
from hydroshield.cli.replay_intake import main as replay
from hydroshield.cli.run_intake_replay import main as run_replay


def write_rows(path, columns, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, columns)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def inputs(tmp_path):
    example = (
        Path(__file__).resolve().parents[1]
        / "configs"
        / "mt_crosby_replay.example.json"
    )
    study = json.loads(example.read_text())
    writes = {
        "readings": study["readings"],
        "events": study["verified_events"],
        "acknowledgements": study["acknowledgement_entries"],
    }
    for name, rows in writes.items():
        write_rows(tmp_path / f"{name}.csv", rows[0].keys(), rows)
    rule = {
        **{
            name: study[name]
            for name in (
                "data_class",
                "site_name",
                "point_id",
                "authorization_reference",
                "local_timezone",
                "observation_end",
                "acknowledgement_window_minutes",
            )
        },
        **{
            name: study["rule"][name]
            for name in (
                "effective_from",
                "effective_until",
                "unit",
                "threshold",
                "comparison",
                "consecutive_readings",
                "minimum_duration_seconds",
            )
        },
        "rule_revision": study["rule"]["revision"],
        "schedule_start": study["schedule"]["start"],
        "schedule_end": study["schedule"]["end"],
        "interval_seconds": study["schedule"]["interval_seconds"],
        "readings_revision": study["source_revisions"]["readings"],
        "events_revision": study["source_revisions"]["events"],
        "acknowledgements_revision": study["source_revisions"]["acknowledgements"],
    }
    write_rows(tmp_path / "rule.csv", RULE_COLUMNS, [rule])
    (tmp_path / "calendar.csv").write_text(
        "local_date,point_id,eligibility,operating_status,monitoring_coverage,notes\n"
        "2024-02-04,DEMO-POINT,eligible,operating,complete,\n"
    )
    rows = study["adjudicated_reviews"]
    write_rows(tmp_path / "reviews.csv", rows[0].keys(), rows)
    return tmp_path, study


def base_csv_args(folder):
    return [
        "--readings",
        str(folder / "readings.csv"),
        "--rule",
        str(folder / "rule.csv"),
        "--events",
        str(folder / "events.csv"),
        "--acknowledgements",
        str(folder / "acknowledgements.csv"),
    ]


def command(folder):
    return [*base_csv_args(folder), "--output", str(folder / "base.json")]


def review_csv_args(folder):
    return [
        "--calendar",
        str(folder / "calendar.csv"),
        "--calendar-revision",
        "synthetic-calendar",
        "--reviews",
        str(folder / "reviews.csv"),
        "--reviews-revision",
        "synthetic-reviews",
    ]


def test_base_csvs_round_trip_through_attach_and_replay(inputs):
    folder, study = inputs
    args = command(folder)
    assert build_base(args) == 0
    base = json.loads((folder / "base.json").read_text())
    assert "eligible_local_days" not in base and "adjudicated_reviews" not in base
    assert base["rule"]["effective_until"] is None
    assert base["schedule"]["interval_seconds"] == 600
    assert base["acknowledgement_entries"][2]["authenticated"] is True
    assert base["readings"][0]["observed_at"] == "2024-02-03T14:00:00Z"
    assert build_base(args) == 2
    assert json.loads((folder / "base.json").read_text()) == base
    merged = folder / "merged.json"
    assert (
        attach_reviews(
            [
                str(folder / "base.json"),
                *review_csv_args(folder),
                "--output",
                str(merged),
            ]
        )
        == 0
    )
    receipt = folder / "receipt.json"
    assert replay(["intake", str(merged), "--output", str(receipt)]) == 0
    report = json.loads(receipt.read_text())
    assert report["acknowledgement"]["coverage"] == pytest.approx(1 / 3)
    assert report["historical_review_workload"]["metrics"]["false_review_episodes"] == 1


@pytest.mark.parametrize(
    ("filename", "old", "new", "message"),
    [
        ("readings.csv", "DEMO-POINT", "WRONG-POINT", "registered point"),
        ("readings.csv", "00:10:00+10:00", "00:10:01+10:00", "registered grid"),
        (
            "acknowledgements.csv",
            "DEMO-ON-TIME",
            "UNKNOWN-CASE",
            "link to a verified case",
        ),
        (
            "acknowledgements.csv",
            ",True",
            ",unknown",
            "authenticated must be true or false",
        ),
        (
            "rule.csv",
            "2024-02-01T00:00:00+10:00",
            "2024-02-05T00:00:00+10:00",
            "cover the whole replay",
        ),
    ],
)
def test_base_csv_checks_prevent_writing_bad_json(
    inputs, capsys, filename, old, new, message
):
    folder, _ = inputs
    path = folder / filename
    path.write_text(path.read_text().replace(old, new, 1))
    assert build_base(command(folder)) == 2
    assert message in capsys.readouterr().err
    assert not (folder / "base.json").exists()


def test_missing_turbidity_is_distinct_from_zero(inputs):
    folder, _ = inputs
    readings = folder / "readings.csv"
    rows = list(csv.DictReader(readings.read_text(encoding="utf-8-sig").splitlines()))
    rows[0].update(value="", quality="unknown")
    rows[1]["value"] = "0"
    write_rows(readings, rows[0].keys(), rows)
    assert build_base(command(folder)) == 0
    values = json.loads((folder / "base.json").read_text())["readings"]
    assert values[0]["value"] is None
    assert values[1]["value"] == 0


def test_one_command_writes_default_synthetic_summary_and_optional_bundle(
    inputs, monkeypatch
):
    folder, _ = inputs
    monkeypatch.chdir(folder)
    (folder / "outputs").mkdir()
    bundle = folder / "bundle.json"
    args = [*base_csv_args(folder), *review_csv_args(folder)]
    assert run_replay([*args, "--bundle-output", str(bundle)]) == 0
    output = folder / "outputs" / "Mt-Crosby-replay-benchmark-synthetic.md"
    summary = output.read_text()
    assert "**Synthetic fixture.**" in summary
    assert "| Acknowledgement coverage within 30 minutes | 33.3% (1/3) |" in summary
    assert "| Median on-time acknowledgement delay | 7.00 min |" in summary
    assert "| False reviews per eligible station-day | 1.000 |" in summary
    assert sha256(bundle.read_bytes()).hexdigest() in summary
    assert "DEMO-ON-TIME" not in summary and "DEMO-POINT" not in summary
    assert json.loads(bundle.read_bytes())["eligible_local_days"] == ["2024-02-04"]
    other_bundle = folder / "other.json"
    assert run_replay([*args, "--bundle-output", str(other_bundle)]) == 2
    assert not other_bundle.exists()
    assert output.read_text() == summary


def test_one_command_distinguishes_missing_review_log(inputs):
    folder, _ = inputs
    summary = folder / "incomplete.md"
    assert (
        run_replay(
            [
                *base_csv_args(folder),
                *review_csv_args(folder)[:4],
                "--reviews-unavailable",
                "--summary",
                str(summary),
            ]
        )
        == 0
    )
    assert (
        "| False reviews per eligible station-day | Unavailable |"
        in summary.read_text()
    )


def test_one_command_rejects_unresolved_calendar_before_write(inputs, capsys):
    folder, _ = inputs
    calendar = folder / "calendar.csv"
    calendar.write_text(calendar.read_text().replace(",eligible,", ",pending,"))
    summary = folder / "benchmark.md"
    bundle = folder / "bundle.json"
    assert (
        run_replay(
            [
                *base_csv_args(folder),
                *review_csv_args(folder),
                "--summary",
                str(summary),
                "--bundle-output",
                str(bundle),
            ]
        )
        == 2
    )
    assert "confirm eligibility" in capsys.readouterr().err
    assert not summary.exists() and not bundle.exists()


def test_csv_allows_optional_arrival_and_preserves_unknown(inputs):
    folder, study = inputs
    rows = study["readings"]
    rows[0]["ingested_at"] = "2024-02-04T00:02:00+10:00"
    write_rows(folder / "readings.csv", rows[0].keys(), rows)
    assert build_base(command(folder)) == 0
    readings = json.loads((folder / "base.json").read_text())["readings"]
    assert readings[0]["ingested_at"] == "2024-02-03T14:02:00Z"
    assert readings[1]["ingested_at"] is None


def test_csv_rejects_arrival_preceding_observation(inputs, capsys):
    folder, study = inputs
    rows = study["readings"]
    rows[0]["ingested_at"] = "2024-02-03T13:59:00Z"
    write_rows(folder / "readings.csv", rows[0].keys(), rows)
    assert build_base(command(folder)) == 2
    assert "readings.csv, line 2" in capsys.readouterr().err
    assert not (folder / "base.json").exists()
