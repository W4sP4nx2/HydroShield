"""Regression cases for the historical Hackberry upstream comparison."""

import csv
import json
import os
from pathlib import Path
from datetime import timedelta
import numpy as np
import pytest

from hydroshield.cli.screen_hackberry import run
from hydroshield.evaluation.hackberry_signals import (
    TEST,
    STEP,
    HOUR,
    align,
    fit_correction,
    calibrate,
    apply,
    read_series,
    digest,
    labels,
    origins,
    CUTOFF,
    ARM,
)
from hydroshield.evaluation.hackberry_pairs import flow_guard, count
from hydroshield.evaluation.hackberry_compare import schedules


def test_lag_and_gaps():
    t = TEST + 10 * HOUR
    last = TEST + 8 * HOUR + timedelta(minutes=55)
    rain = {last - HOUR * i: val for i, val in enumerate([1, 0, 3, 0, 5, 1])}
    rain[last + HOUR] = 99
    flow = {t - HOUR: -4, t - 2 * HOUR: -3, t - 7 * HOUR: 2, t: 9000}
    src = {"flow": flow, "gao": rain}
    a = align(t, src, 1, TEST)
    assert (a["flow_cfs"], a["flow_delta_1h_cfs"], a["flow_delta_6h_cfs"]) == (-4, -1, -6)
    assert (a["gao_age_min"], a["gao_mm"], a["gao_3h_mm"], a["gao_6h_mm"]) == (65, 1, 4, 10)
    assert align(t + STEP, src, 1, TEST)["gao_age_min"] == 95
    del rain[last - HOUR]
    del flow[t - HOUR]
    b = align(t, src, 1, TEST)
    assert b["gao_3h_mm"] is b["gao_6h_mm"] is b["flow_cfs"] is b["flow_observed_utc"] is None
    assert align(t, src, 4, TEST)["gao_mm"] == 0
    with pytest.raises(ValueError):
        align(t + timedelta(minutes=1), src, 1, TEST)


def test_partition_boundary_and_future_values():
    src = {
        "nbg": {TEST + timedelta(minutes=55): 1.5, TEST + timedelta(minutes=115): 100},
        "level": {TEST - HOUR: 50, TEST: 0, TEST + HOUR: 1, TEST + 2 * HOUR: 100},
    }
    a = align(TEST + 2 * HOUR, src, 1, TEST)
    assert a["nbg_mm"] is None and a["level_ft"] == 1 and a["level_delta_1h_ft"] == 1
    assert a["level_delta_6h_ft"] is None


@pytest.mark.parametrize(
    "text",
    ["2025-01-01T00:55:00Z,-1", "2025-01-01T00:55:00Z,NaN", "2025-01-01T00:00:00Z,1", "2025-01-01T00:55:00,1"],
)
def test_bad_rain(tmp_path, text):
    p = tmp_path / "bad.csv"
    p.write_text("time_utc,value_mm\n" + text + "\n")
    with pytest.raises(ValueError):
        read_series(p, "value_mm")


def test_labels_require_contiguous_observations():
    pts = {TEST + i * STEP: v for i, v in enumerate([2, 2, 3, 5, 15, 60.4, 30])}
    q = origins(pts, CUTOFF)
    assert labels(q, pts, 120)["jump"].tolist() == [1, -1]
    assert count([0, 1, 2, 3], [60, 30, 0, -1], {2}).tolist() == [1, 1, 1, 1, 1]


def test_unknown_exclusion_and_calibration_fallback():
    p = np.array([0.1, 0.2, 0.5, 0.2, 0.12, 0.3, 0.9])
    y = np.array([0, 0, 1, 1, 0, -1, 1])
    x = np.array([[1.0], [3.0], [2.0], [4.0], [5.0], [100.0], [np.nan]])
    f = fit_correction(p, y, x)
    assert f["train_checks"] == 5 and f["mean"] == [3.0]
    calibrated = calibrate(p, x, f, 0.25)
    new = apply(p, x, calibrated)
    assert new[-1] == p[-1] and (new >= 0.25).sum() == (p >= 0.25).sum()
    with pytest.raises(ValueError):
        fit_correction(p, np.zeros_like(y), x)


def test_flow_guard_uses_train_only():
    train = {a: np.tile(np.array([1.0, 2.0, 5.0])[:, None], (1, 3 * len(keys))) for a, keys in ARM.items()}
    x = {a: v.copy() for a, v in train.items()}
    scores = {"lora": np.full(3, 0.4), **{a: np.full(3, 0.8) for a in ARM}}
    guarded, counted = flow_guard(train, x, np.array([1, 0, -1]), scores)
    assert guarded["hydro"].tolist() == [0.8, 0.8, 0.4] and counted["hydro"]["checks_reverted"] == 1
    assert np.array_equal(guarded["level"], scores["level"])


def test_day_cap_and_budget():
    times = [TEST, TEST + STEP, TEST + 24 * HOUR, TEST + 48 * HOUR]
    scores = {"lora": np.array([0.4, 0.7, 0.6, 0.8]), "current": np.array([0.1, 0.9, 0.1, 0.7])}
    plans = schedules(range(4), times, scores, {"lora": 0.4, "current": 0.5})
    assert plans["native"]["lora"] == [0, 2, 3]
    assert plans["first_B"]["lora"] == [0, 2] and plans["same_dates"]["lora"] == [0, 3]
    assert plans["ranked_days"]["lora"] == [1, 2, 3]


def test_historical_replay(tmp_path):
    project = Path(os.environ.get("HYDROSHIELD_FEATURE_PROJECT", Path(__file__).resolve().parents[1]))
    data = project.parent / "HydroShield-data"
    raw = Path(os.environ.get("HYDROSHIELD_UPSTREAM_RAW", data / "data/raw/hackberry-upstream-v1"))
    if not (raw / "inventory.json").exists():
        pytest.skip("Public upstream archives required")
    dest = tmp_path / "replay"
    run(data, project / "outputs", raw, dest)
    with pytest.raises(FileExistsError):
        run(data, project / "outputs", raw, dest)
    index = json.loads((dest / "evidence.json").read_text())
    assert all(digest(dest / k) == v for k, v in index["sha256"].items())
    assert index["deployment_authorized"] is False and index["neural_weights_changed"] is False

    def result(table, h, a):
        with (dest / (table + ".csv")).open() as f:
            r = next(
                r
                for r in csv.DictReader(f)
                if (r["target"], r["lag_h"], r["reference"], r["horizon_min"], r["arm"])
                == ("rise", "1", "lora", h, a)
            )
        return tuple(
            int(r[c])
            for c in ("reviews_each", "reference_jumps", "arm_jumps", "reference_false", "arm_false", "arm_unknown")
        )

    assert result("pairwise", "30", "hydro") == (164, 9, 11, 124, 121, 1)
    assert result("pairwise", "120", "level") == (138, 7, 10, 66, 71, 3)
    assert result("flow_guard", "30", "hydro") == (164, 9, 9, 124, 120, 1)
    assert result("flow_guard", "120", "hydro") == (136, 6, 9, 66, 65, 3)
    for f in ("join_validation", "ledger_validation", "pair_validation", "verification"):
        assert json.loads((dest / (f + ".json")).read_text())["status"] == "pass"
