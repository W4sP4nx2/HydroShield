"""Regression tests of warning time, calendar boundaries and two-horizon workload."""

from collections import Counter
import csv
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path

import pytest

from hydroshield.evaluation.rise_delay import LAGS, STEP, _assess, _schedule, build, delay_summary


OUT = Path(__file__).resolve().parents[1] / "outputs"
STATION = OUT / "Station-replay"
TRACE = STATION / "HydroShield-station-replay.json"


def test_first_distinct_timed_warning_and_late_are_not_false():
    # At 23:30 and 00:00 we target the same crossing. A repeat cannot earn a second hit.
    start = datetime(2025, 1, 1, 23, 30, tzinfo=UTC)
    times = [start + i * STEP for i in range(4)]
    leads = [60, 30, -1, 0]
    slots = list(range(4))
    for delay, key in [(0, "useful"), (59, "useful"), (60, "at_crossing"), (61, "late")]:
        result = _assess(slots, times, leads, delay)
        assert result[key] == result["repeat"] == result["unknown"] == result["false"] == 1
        assert result["detected"] == 1 and result["reviews"] == 4
        assert sum(result[k] for k in ("useful", "at_crossing", "late")) == 1


def test_calendar_reset_moves_the_selected_observation_without_consulting_outcomes():
    start = datetime(2025, 1, 1, 23, 0, tzinfo=UTC)
    times = [start + i * STEP for i in range(4)]
    flags = [1, 2, 1, 2]
    assert _schedule(times, flags) == [0, 2]
    assert _schedule(times, flags, 30) == [0, 1]
    assert _schedule(times, flags, 60) == [0]
    with pytest.raises(ValueError, match="UTC cap"):
        _schedule(times, [1, 1, 1, 2])


@pytest.mark.parametrize("col,bad", [(3, True), (6, 90), (7, -2), (3, 2), (5, None)])
def test_invalid_station_trace_rejected(col, bad):
    row = [23.0, 0.6, 0.9, 1, 1, 1, 30, 30]
    row[col] = bad
    with pytest.raises(ValueError):
        delay_summary({"start": "2025-01-01T00:00:00+00:00", "rows": [row]})


def test_gaps_spend_no_slot_and_both_methods_keep_unknown_and_false_outcomes():
    site = {"start": "2025-01-01T00:00:00Z", "rows": [[None] * 8, [1, 0.9, 0.9, 1, 1, 1, 0, -1]]}
    summary = delay_summary(site)
    assert summary["useful"] == {h: {m: [0] * len(LAGS) for m in ("lora", "current")} for h in ("30", "120")}
    assert summary["joint_lora"] == {
        "selections": 2,
        "same_time": 1,
        "distinct_times": 1,
        "review_days": 1,
        "two_review_days": 0,
    }


def test_delay_panel_matches_independent_trace_recount_and_shipped_results(tmp_path):
    trial = tmp_path / "delay"
    values = build(OUT, trial)
    with pytest.raises(FileExistsError):
        build(OUT, trial)
    summary = json.loads((trial / "summary.json").read_bytes())
    assert summary["stations"] == values and not summary["refitted"] and not summary["deployment_authorized"]
    assert summary["trace_sha256"] == sha256(TRACE.read_bytes()).hexdigest()
    for file in trial.iterdir():
        assert file.read_bytes() == (STATION / "delay" / file.name).read_bytes()
    for name, digest in summary["sha256"].items():
        assert sha256((trial / name).read_bytes()).hexdigest() == digest
    for site in json.loads(TRACE.read_bytes())["stations"]:
        full = delay_summary(site)
        assert values[site["id"]] == full and len(json.dumps(full).encode()) < 900
        assert full["lags_min"] == [0, 15, 30, 45, 60, 90, 120]
        for n, h in enumerate(["30", "120"]):
            for m, col in (("lora", 3 + n), ("current", 5)):
                expected = [
                    len({30 * i + r[6 + n] for i, r in enumerate(site["rows"]) if r[col] == 1 and r[6 + n] > lag})
                    for lag in full["lags_min"]
                ]
                assert full["useful"][h][m] == expected
    hack = values["USGS-073802512"]
    assert hack["useful"]["120"]["lora"] == [69, 69, 35, 35, 21, 9, 0]
    assert hack["useful"]["120"]["current"] == [73, 73, 32, 32, 19, 11, 0]
    assert hack["joint_lora"] == {
        "selections": 302,
        "same_time": 97,
        "distinct_times": 205,
        "review_days": 164,
        "two_review_days": 41,
    }
    assert values["USGS-07380260"]["joint_lora"]["distinct_times"] == 46
    with (trial / "sensitivity.csv").open() as f:
        totals = list(csv.DictReader(f))

    def key(r):
        return tuple(r[k] for k in ("station_id", "horizon_min", "method", "policy", "delay_min"))

    assert len(set(map(key, totals))) == len(totals) == 112
    counts = Counter()
    with (trial / "reviews.csv").open() as f:
        for row in csv.DictReader(f):
            counts[key(row), row["result"]] += 1
            receipt = datetime.fromisoformat(row["simulated_receipt_utc"])
            assert receipt == datetime.fromisoformat(row["check_utc"]) + timedelta(minutes=int(row["delay_min"]))
            if row["crossing_utc"]:
                assert datetime.fromisoformat(row["crossing_utc"]) - receipt == timedelta(
                    minutes=int(row["lead_after_delay_min"])
                )
    for row in totals:
        fields = ["useful", "at_crossing", "late", "repeat", "unknown", "false"]
        assert all(counts[key(row), field] == int(row[field]) for field in fields)
        assert int(row["reviews"]) == sum(int(row[f]) for f in fields)
        if row["policy"] == "receipt_day":
            assert row["reviews"] == row["receipt_days"]
        if row["horizon_min"] == "30" and int(row["delay_min"]) >= 30:
            assert int(row["useful"]) == 0
        if key(row) == ("USGS-073802512", "120", "lora", "receipt_day", "30"):
            assert [int(row[k]) for k in ("reviews", "reviews_added", "reviews_removed", "useful")] == [
                137,
                12,
                13,
                35,
            ]


def test_modified_public_timeline_is_rejected_before_output(tmp_path):
    folder = tmp_path / "Station-replay"
    folder.mkdir()
    (folder / TRACE.name).write_bytes(TRACE.read_bytes() + b" ")
    with pytest.raises(ValueError, match="fingerprint"):
        build(tmp_path, tmp_path / "unsafe")
    assert not (tmp_path / "unsafe").exists()


def test_monthly_pairs_independent_of_decision_flags_and_lead_labels():
    """Reconstruct from raw readings, numeric scores and UTC days, independently of helper flags."""
    folder = STATION / "delay"
    with (folder / "monthly.csv").open() as f:
        results = list(csv.DictReader(f))
    with (folder / "monthly_slots.csv").open() as f:
        slots = list(csv.DictReader(f))
    assert len(results) == 56
    packet = json.loads((OUT / "HydroShield-public-study-v5.json").read_bytes())["review_timing"]["stations"]
    for site in json.loads(TRACE.read_bytes())["stations"]:
        sid = site["id"]
        rows = site["rows"]
        start = datetime.fromisoformat(site["start"])
        cutoff = site["cutoff_fnu"]
        for n, h in enumerate((30, 120)):
            days = {"lora": {}, "current": {}}
            for i, row in enumerate(rows):
                if i < 4 or any(rows[k][0] is None for k in range(i - 4, i + 1)) or row[0] > cutoff:
                    continue
                d = (start + i * STEP).date()
                if row[n + 1] >= site["triggers"][str(h)]:
                    days["lora"].setdefault(d, i)
                if row[0] >= site["triggers"]["current"]:
                    days["current"].setdefault(d, i)
            methods = {method: [] for method in days}
            for month in range(1, 13):
                sets = {k: [v for d, v in group.items() if d.month == month] for k, group in days.items()}
                size = min(map(len, sets.values()))
                for k in methods:
                    methods[k].extend(sets[k][:size])
            published = packet[sid]["monthly"][str(h)]
            for method, selected in methods.items():

                def scope(r):
                    return (r["station_id"], r["horizon_min"], r["method"]) == (sid, str(h), method)

                assert [r["check_utc"] for r in slots if scope(r) and r["retained"] == "True"] == [
                    (start + i * STEP).isoformat() for i in selected
                ]
                hits = {}
                false = unknown = repeat = 0
                for i in selected:
                    for j in range(i + 1, i + 1 + h // 30):
                        if j >= len(rows) or rows[j][0] is None:
                            unknown += 1
                            break
                        if rows[j][0] > cutoff:
                            if j in hits:
                                repeat += 1
                            hits.setdefault(j, (j - i) * 30)
                            break
                    else:
                        false += 1
                curve = [sum(v > lag for v in hits.values()) for lag in LAGS]
                assert published["reviews_each"] == len(selected)
                for k, want in dict(useful=curve, unknown=unknown, repeat=repeat, false=false).items():
                    assert published[method][k] == want
                totals = [r for r in results if scope(r)]
                assert [int(r["delay_min"]) for r in totals] == list(LAGS)
                assert [int(r["useful"]) for r in totals] == curve
                for r in totals:
                    assert [int(r[k]) for k in ("reviews", "detected", "unknown", "repeat", "false")] == [
                        len(selected),
                        len(hits),
                        unknown,
                        repeat,
                        false,
                    ]
