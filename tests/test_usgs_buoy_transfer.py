import csv
import io
from math import log1p

import numpy as np
import pytest

from hydroshield.evaluation import usgs_buoy_transfer as transfer


def _quarters(rows):
    stream = io.StringIO()
    defaults = {**transfer.SERIES, "time": transfer.FIRST.isoformat(), "x": "-89", "y": "29",
                "qualifier": "", "value": "8"}
    writer = csv.DictWriter(stream, fieldnames=list(defaults))
    writer.writeheader()
    empty = stream.getvalue().encode()
    for row in rows:
        writer.writerow({**defaults, **row})
    return {
        "2024-Q1.csv": stream.getvalue().encode(),
        "2024-Q2.csv": empty, "2024-Q3.csv": empty, "2024-Q4.csv": empty,
    }


@pytest.mark.parametrize("change", [
    {"approval_status": "Provisional"}, {"qualifier": "['UNKNOWN']"},
    {"monitoring_location_id": "USGS-OTHER"}, {"statistic_id": "00003"},
    {"unit_of_measure": "NTU"}, {"x": "-88"},
    {"value": "nan"}, {"value": "-1"},
    {"time": "2024-01-01T00:00:00Z"}, {"time": "2024-01-01T00:15:00"},
    {"time": "2024-01-01T01:15:00+01:00"}, {"time": "2024-04-01T01:15:00Z"},
])
def test_rejects_outside_scope_or_grid(change):
    with pytest.raises(ValueError):
        transfer._measurements(_quarters([change]), [-89, 29])


def test_revisions_are_counted_and_duplicate_timestamps_rejected():
    revised = {"qualifier": "['REVISED']"}
    readings, revisions = transfer._measurements(_quarters([revised]), [-89, 29])
    assert readings == {transfer.FIRST: 8.0}
    assert revisions == {transfer.FIRST}
    with pytest.raises(ValueError, match="one valid"):
        transfer._measurements(_quarters([revised, {}]), [-89, 29])


def test_usgs_replay_requires_pinned_inventory(tmp_path):
    folder = tmp_path / transfer.ARCHIVE
    folder.mkdir(parents=True)
    (folder / "sources.json").write_text("{}")
    with pytest.raises(ValueError, match="digest mismatch"):
        transfer._source(tmp_path)


def test_separate_endpoints_and_five_consecutive_half_hours():
    slots = [transfer.FIRST + i * transfer.STEP for i in range(9)]
    readings = {slots[i]: i + 1 for i in (0, 1, 2, 3, 4, 5, 8)}
    tasks, histories = transfer._windows(readings, {slots[5]}, cutoff=6)
    assert histories == 2
    short, = tasks[30]["forward"]
    long, = tasks[120]["forward"]
    assert short["id"] == long["id"] == slots[4].isoformat()
    assert short["values"] == long["values"] == [
        log1p(5), log1p(5) - log1p(4), log1p(5) - log1p(1),
    ]
    assert not short["target"] and long["target"]
    assert not short["unqualified"] and long["unqualified"]
    del readings[slots[5]]
    tasks, histories = transfer._windows(readings, {slots[1]}, cutoff=6)
    assert histories == 1
    assert not tasks[30]["forward"]
    assert not tasks[120]["forward"][0]["unqualified"]
    del readings[slots[2]]
    assert transfer._windows(readings, set(), cutoff=6)[1] == 0


def test_true_rise_at_exact_current_cutoff_and_score_boundary():
    result = transfer._compare(
        np.array([True, False, True]), np.array([.5, .3, .8]), np.array([6., 7., 8.]),
        {"score_threshold": .5, "audit": {"cutoff_fnu": 6}},
    )
    assert result["lora"]["rises_from_below_or_equal"] == 1
    assert result["lora"]["rises_detected"] == 1
    assert result["persistence"]["rises_detected"] == 0
    assert result["persistence"]["false_positive"] == 1


@pytest.mark.parametrize("stamp,valid", [
    ("2023-08-06T00:00:00Z", True),
    ("2023-08-05T23:45:00Z", False),
    ("2023-08-08T00:00:00Z", False),
    ("2023-09-08T14:45:00Z", True),
    ("2023-09-08T15:00:00Z", False),
    ("2023-09-08T15:15:00Z", True),
])
def test_preserve_observed_2023_clock_phase_without_interpolation(stamp, valid):
    quarters = _quarters([{"time": stamp}])
    files = {f"2023-Q{n}.csv": quarters["2024-Q1.csv" if n == 3 else "2024-Q2.csv"] for n in range(1, 5)}
    if not valid:
        with pytest.raises(ValueError):
            transfer._measurements(files, [-89, 29], year=2023)
    else:
        data, _ = transfer._measurements(files, [-89, 29], year=2023)
        assert len(data) == 1


def test_unregistered_source_does_not_reuse_old_manifest(tmp_path):
    with pytest.raises(ValueError, match="Unregistered"):
        transfer.year_source(tmp_path, 2022)
