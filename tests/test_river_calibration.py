"""Chronology, units, live resilience and repeatable station calibration."""
import asyncio
from datetime import UTC, datetime, timedelta
import json
from urllib.parse import unquote

import httpx
import pytest

from backend.cluster import river, river_climate, river_engine, river_feed
from backend.public_gauge import AEST
from scripts import benchmark_river as bench
from scripts import river_history
from tests.test_river_monitor import NOW, native, packet, station


def rain_series():
    series = station()
    for name in ("varfrom_details", "varto_details"):
        series[name] = {"units": "millimetres", "variable": "10.00"}
    for i, row in enumerate(series["trace"]):
        row["v"] = f"{i}.25"
    return series


def test_rain_ends_at_or_before_forecast_and_bad_quality_leaves_gap():
    series = rain_series()
    observed = int(NOW.replace(minute=0).timestamp())
    series["trace"][-2]["q"] = 255
    rows = river_feed.rainfall(packet(series), observed-3600)
    assert rows[-1] == (-3600, 525)
    assert len(rows) == 6
    assert all(t < 0 for t, _ in rows)


@pytest.mark.parametrize("case", ["negative", "offgrid", "order", "site", "units"])
def test_invalid_rain(case):
    series = rain_series()
    row = series["trace"][-1]
    if case == "negative":
        row["v"] = "-2"
    if case == "offgrid":
        row["t"] += 100
    if case == "order":
        series["trace"].reverse()
    if case == "site":
        series["site"] = "wrong"
    if case == "units":
        series["varto_details"]["units"] = "Metres"
    with pytest.raises(ValueError):
        river_feed.rainfall(packet(series), int(NOW.timestamp()))


def test_hourly_totals_begin_and_end_on_clock_hours():
    def reply(req):
        params = json.loads(unquote(req.url.query.decode()))["params"]
        assert params["start_time"] == "20261219160000"
        assert params["end_time"] == "20261220220000"
        assert params["report_time"] == "end" and params["data_type"] == "tot"
        return httpx.Response(200, content=b"ok")
    when = NOW.replace(second=17).astimezone(AEST)
    assert asyncio.run(river_feed.measurement(when, True, httpx.MockTransport(reply))) == b"ok"


def test_gauge_does_not_need_rain_and_no_future_or_partial_hours_are_imputed():
    clock = datetime.now(UTC).replace(minute=30, second=0, microsecond=0)
    gauge = station(clock)
    rain = rain_series()
    for point, ref in zip(rain["trace"], gauge["trace"]):
        point["t"] = ref["t"]
    def respond(req):
        return httpx.Response(200, content=packet(rain if "report_time" in str(req.url) else gauge))
    trace = asyncio.run(river_feed.fetch(httpx.MockTransport(respond)))
    assert trace.rain[-1] == (0, 725)
    assert trace.frame(trace.checked).endswith("0:725")
    rain["trace"][-1]["v"] = "NaN"
    trace = asyncio.run(river_feed.fetch(httpx.MockTransport(respond)))
    assert not trace.rain and trace.level == 1070


def test_split_strict_units_skip_estimates_and_no_next_year():
    series = rain_series()
    for i, row in enumerate(series["trace"]):
        row.update(t=int((datetime(2025,12,31,18,tzinfo=AEST)+timedelta(hours=i)).strftime("%Y%m%d%H%M%S")), q=10)
    series["trace"][2]["q"] = 60
    values = river_history.hourly(packet(series), 2025, "10.00")
    assert len(values) == 5 and values[8759] == 525 and 8760 not in values
    with pytest.raises(ValueError):
        river_history.hourly(packet(series), 2025, "100.00")


def test_targets_are_future_only_and_missing_hour_excluded():
    levels = dict(enumerate(range(200,210)))
    rain = dict(enumerate(range(10)))
    row, = river_history.windows(levels, rain, 10)
    assert row == (list(range(200,207)), list(range(1,7)), [1,2,3])
    levels[9] += 99
    rain[7] += 99
    changed, = river_history.windows(levels, rain, 10)
    assert row[:2] == changed[:2] and changed[2][-1] == 102
    del rain[4]
    assert not list(river_history.windows(levels, rain, 10))


def test_holdout_never_used_when_fitting(monkeypatch):
    years = []
    def sample(year, folder):
        years.append(year)
        return [year], 1

    monkeypatch.setattr(bench, "sample", sample)
    monkeypatch.setattr(bench, "train", tuple)
    data, _ = bench.training()
    assert data == (2022,2023,2024) and 2025 not in years


def test_report_matches_weights_and_same_horizon_improvement():
    report = river.benchmark()
    assert report["year"] == 2025 and 0 < report["wet"]["n"] < report["all"]["n"] <= report["possible"]
    for cohort in ("all", "wet"):
        r = report[cohort]
        assert all(a < b for a,b in zip(r["forecast"], r["previous"], strict=True))


@native
def test_native_rain_missing_and_stale_fallback():
    async def run():
        stage = [i*10 for i in range(7)]
        async with river_engine.Engine() as engine:
            level = await engine.read(bench.frame(stage, []))
            dry = await engine.read(bench.frame(stage, [0]*6))
            wet = await engine.read(bench.frame(stage, [0]*5+[1200]))
            assert level.method == "level" and level.rain_6h is None
            assert wet.method == dry.method == "rain" and dry.rain_6h == 0
            assert wet.forecast != dry.forecast and wet.rain_6h == 1200
            older = await engine.read("AGE 7200")
            assert older.forecast is None and older.method == "none"
            gap = await engine.read("LOAD 0 -14400:-50 -3600:-30 0:0")
            assert gap.status == "gap" and gap.forecast is None and gap.rain_6h is None
    asyncio.run(run())


INDEX = b"SEAS  YR  ANOM\nAMJ 2026 -0.23\nMJJ 2026 0.0\nJJA 2026 0.10\nJAS 2026 0.16\nASO 2026 0.27\nSON 2026 0.70\n"


def test_seasonal_index_rejects_bad_or_stale_data():
    assert river_climate.parse(INDEX,NOW)[-1] == dict(season="SON",year=2026,value=0.7)
    for raw in (INDEX.replace(b"JAS",b"AMJ"), INDEX.replace(b"0.70",b"NaN"), b"not NOAA"):
        with pytest.raises(ValueError):
            river_climate.parse(raw,NOW)
    for shift in (150,-65):
        with pytest.raises(ValueError):
            river_climate.parse(INDEX,NOW+timedelta(days=shift))
    assert asyncio.run(river_climate.fetch(httpx.MockTransport(lambda _: httpx.Response(503)))) is None
