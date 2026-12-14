from datetime import datetime, timedelta
from hashlib import sha256
from math import log1p
from statistics import quantiles

import pytest

from hydroshield.evaluation import buoy_windows as buoy


def write_snapshot(root, monkeypatch, rows, *, unit="FNU"):
    source = root / buoy.SOURCE
    source.parent.mkdir(parents=True, exist_ok=True)
    data = f"Timestamp,Turbidity,Turbidity [quality]\nUnits,{unit},\n"
    data += "".join(f"{stamp.isoformat()},{value},{quality}\n" for stamp, value, quality in rows)
    source.write_bytes(data.encode())
    monkeypatch.setattr(buoy, "COLMSLIE_SHA256", sha256(data.encode()).hexdigest())
    return source


def history(start):
    return [(start + timedelta(minutes=10 * step), step, "1020") for step in range(13)]


def test_causal_features_and_distinct_future_labels(tmp_path, monkeypatch):
    start = datetime(2024, 2, 1)
    forward = datetime(2024, 11, 15)
    rows = history(start) + history(forward)
    now = forward + timedelta(hours=2)
    cutoff = quantiles(range(13), n=100, method="inclusive")[94]
    rows.extend([
        (now + timedelta(minutes=30), cutoff, "1020"),
        (now + timedelta(minutes=120), 1000, "1020"),
    ])
    write_snapshot(tmp_path, monkeypatch, reversed(rows))
    windows, audit = buoy.buoy_windows(tmp_path)
    assert audit["cutoff_fnu"] == cutoff
    assert audit["raw_rows"] == 28
    short, long = (windows[h]["forward"][0] for h in (30, 120))
    assert short["id"] == long["id"] == now.isoformat()
    assert short["date"] == "2024-11-15"
    assert short["current_fnu"] == long["current_fnu"] == 12
    assert short["values"] == long["values"]
    assert short["values"] == pytest.approx([log1p(12), log1p(12) - log1p(9), log1p(12) - log1p(0)])
    assert short["future_fnu"] == cutoff and short["target"] is False
    assert long["future_fnu"] == 1000 and long["target"] is True
    assert audit["splits"]["base"]["horizons"]["30"]["missing_endpoints"] == 1
    assert windows[30]["base"] == []


@pytest.mark.parametrize("value, quality, counter", [
    ("", "1020", "blank_turbidity"),
    (5, "2010", "quality_held"),
    ("NaN", "1020", "quality_held"),
    ("inf", "1020", "quality_held"),
    (-0.5, "1020", "quality_held"),
])
def test_held_interior_slot_invalidates_entire_history(tmp_path, monkeypatch, value, quality, counter):
    start = datetime(2024, 1, 1)
    rows = history(start)
    rows[5] = (rows[5][0], value, quality)
    rows.append((start + timedelta(minutes=150), 20, "1020"))
    write_snapshot(tmp_path, monkeypatch, rows)
    windows, audit = buoy.buoy_windows(tmp_path)
    assert not windows[30]["base"]
    assert audit["splits"]["base"][counter] == 1
    assert audit["splits"]["base"]["full_history"] == 0


@pytest.mark.parametrize("second", [8, 18])
def test_repeated_endpoints_are_excluded_even_if_identical(tmp_path, monkeypatch, second):
    start = datetime(2024, 1, 1)
    endpoint = start + timedelta(minutes=150)
    rows = history(start) + [
        (endpoint, 8, "1020"), (endpoint, second, "1020"),
        (endpoint + timedelta(seconds=1), 100, "1020"),
        (start + timedelta(hours=4), 25, "1020"),
    ]
    write_snapshot(tmp_path, monkeypatch, rows)
    windows, audit = buoy.buoy_windows(tmp_path)
    assert not windows[30]["base"]
    assert len(windows[120]["base"]) == 1
    split = audit["splits"]["base"]
    assert split["duplicate_rows_discarded"] == 2
    assert split["duplicate_timestamps"] == 1
    assert split["off_grid_rows"] == 1
    assert split["usable_slots"] == 14
    assert split["horizons"]["30"]["missing_endpoints"] == 1


def test_neither_history_nor_endpoint_can_cross_a_split(tmp_path, monkeypatch):
    boundary = datetime(2024, 7, 1)
    rows = history(boundary - timedelta(minutes=130)) + history(boundary)
    rows.append((boundary + timedelta(minutes=150), 100, "1020"))
    write_snapshot(tmp_path, monkeypatch, rows)
    windows, audit = buoy.buoy_windows(tmp_path)
    assert windows[30]["base"] == windows[120]["base"] == []
    for horizon in ("30", "120"):
        assert audit["splits"]["base"]["horizons"][horizon]["outside_split_endpoints"] == 1
    assert audit["splits"]["adapt"]["full_history"] == 1
    assert [r["id"] for r in windows[30]["adapt"]] == ["2024-07-01T02:00:00"]


def test_source_snapshot_and_unit_checks_precede_use(tmp_path, monkeypatch):
    source = write_snapshot(tmp_path, monkeypatch, history(datetime(2024, 2, 1)), unit="NTU")
    with pytest.raises(ValueError, match="FNU"):
        buoy.buoy_windows(tmp_path)
    source.write_bytes(source.read_bytes().replace(b"NTU", b"FNU"))
    with pytest.raises(ValueError, match="pinned Queensland snapshot"):
        buoy.buoy_windows(tmp_path)
