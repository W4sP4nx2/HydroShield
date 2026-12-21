"""Deterministic publisher, native process and shared-store boundary checks."""
import asyncio
from datetime import UTC, datetime, timedelta
import json
from urllib.parse import unquote

import httpx
import pytest
from psycopg import OperationalError
from redis.exceptions import TimeoutError as RedisTimeout

from backend.cluster import river, river_engine, river_feed, worker
from backend.public_gauge import AEST

NOW = datetime(2026, 12, 20, 12, 30, tzinfo=UTC)
native = pytest.mark.skipif(not river_engine.available(), reason="Run scripts/build_river.py first")


def station(at=NOW):
    end = at.astimezone(AEST) - timedelta(minutes=30)
    rows = [{"t": int((end-timedelta(hours=7-i)).strftime("%Y%m%d%H%M%S")), "q": 130,
             "v": f"{1.0 + i * .010:.3f}"} for i in range(8)]
    units = {"units": "Metres", "variable": "100.00"}
    return dict(site="143001C", error_num=0, compressed="0", site_details={"timezone": "10.0"},
                varfrom_details=units, varto_details=units.copy(), trace=rows)


def packet(trace):
    return json.dumps({"licence": "CC_40_BY", "error_num": 0, "return": {"traces": [trace]}}).encode()


def test_preserve_actual_clock_units_and_source_quality():
    series = river_feed.parse(packet(station()), NOW)
    assert series.checked - series.observed == 1800
    assert (series.level, series.quality) == (1070, 130)
    assert series.points[0] == (-25200, -70) and series.points[-1] == (0, 0)
    assert series.frame(series.checked).startswith("LOAD 1800 -25200:-70")
    assert "143001C" not in series.frame(series.checked)


@pytest.mark.parametrize("modify", [
    lambda s: s.update(site="other"),
    lambda s: s["site_details"].update(timezone="0"),
    lambda s: s["varfrom_details"].update(variable="2030.00"),
    lambda s: s["varto_details"].update(units="Feet"),
    lambda s: s["trace"][-1].update(v="NaN"),
    lambda s: s["trace"][-1].update(v="1.9999"),
    lambda s: s["trace"][-1].update(q=True),
    lambda s: s["trace"][-1].update(q=151),
    lambda s: s["trace"][-1].update(t=20261221123000),
    lambda s: s["trace"].reverse(),
    lambda s: s["trace"].append(s["trace"][-1]),
    lambda s: s["trace"].clear(),
])
def test_invalid_trace_never_reaches_engine(modify):
    series = station()
    modify(series)
    with pytest.raises(ValueError):
        river_feed.parse(packet(series), NOW)


def test_fixed_public_feed_no_credentials_or_followed_redirects():
    def answer(request):
        assert request.method == "GET"
        assert request.url.host == "water-monitoring.information.qld.gov.au"
        assert "authorization" not in request.headers and "cookie" not in request.headers
        params = json.loads(unquote(request.url.query.decode()))["params"]
        assert params["site_list"] == "143001C"
        if params["varfrom"] == "10.00":
            assert params["data_type"] == "tot" and params["report_time"] == "end"
            return httpx.Response(503)
        assert params["data_type"] == "point"
        return httpx.Response(200, content=packet(station(datetime.now(UTC))))

    assert asyncio.run(river_feed.fetch(httpx.MockTransport(answer))).level == 1070
    for reply in (httpx.Response(302, headers={"location": "https://elsewhere.invalid"}),
                  httpx.Response(200, content=b" " * (river_feed.LIMIT + 1))):
        with pytest.raises(ValueError):
            asyncio.run(river_feed.fetch(httpx.MockTransport(lambda _: reply)))


@native
def test_streaming_native_process_observed_demo_gap_and_expiry():
    async def exercise():
        trace = river_feed.parse(packet(station()), NOW)
        async with river_engine.Engine() as engine:
            snapshot = await engine.read(trace.frame(trace.checked))
            assert snapshot.forecast == (9, 17, 24)
            assert snapshot.scores == (4, 4, 40)
            assert snapshot.crossing is None
            assert (await engine.read("DEMO 2")).crossing == 1
            assert (await engine.read("GAP 2")).forecast is None
            older = await engine.read("AGE 7199")
            assert older.history == snapshot.history
            assert (await engine.read("AGE 7200")).status == "stale"
            with pytest.raises(ValueError):
                await engine.read("LOAD 0 0:0 0:1")
            with pytest.raises(ValueError):
                await engine.read("DEMO 5\nAGE 1")
    asyncio.run(exercise())


def test_worker_fails_closed_without_matching_build(tmp_path, monkeypatch):
    monkeypatch.setattr(river_engine, "MANIFEST", tmp_path / "missing.json")
    assert not river_engine.available()
    with pytest.raises(RuntimeError, match="Build"):
        asyncio.run(river_engine.Engine().__aenter__())


def test_recover_polling_without_repeating_work(monkeypatch):
    calls = []
    job = {"id": "demo"}
    responses = iter([OperationalError(), job, None])

    class Stop(Exception):
        pass

    class Fake:
        def set(self, *args, **kwargs):
            calls.append("heartbeat")
            if len(calls) == 1:
                raise RedisTimeout()

    def claim(_):
        record = next(responses)
        if isinstance(record, Exception):
            raise record
        if record is None:
            raise Stop()
        return record

    monkeypatch.setattr(worker.cluster, "cache", Fake)
    monkeypatch.setattr(worker.jobs, "claim", claim)
    monkeypatch.setattr(worker.time, "sleep", lambda seconds: calls.append(seconds))
    monkeypatch.setattr(worker, "run", lambda row, _: calls.append(row))
    with pytest.raises(Stop):
        worker.consume("rust", None, None, None)
    assert calls == ["heartbeat", 2, "heartbeat", 2, "heartbeat", job]


def test_gateway_checks_both_replicas_with_normal_read_budget(monkeypatch):
    from backend.cluster import gateway

    class Client:
        async def get(self, url, timeout):
            assert timeout.read == 8 and timeout.connect == 1
            if "8872" in url:
                raise httpx.ReadTimeout("not responding")
            return httpx.Response(200)

    results = []

    class Cache:
        def set(self, key, ready, ex):
            results.append(ready)

    async def end(_):
        raise asyncio.CancelledError

    monkeypatch.setattr(gateway.cluster, "cache", Cache)
    monkeypatch.setattr(gateway.asyncio, "sleep", end)
    live = {}
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(gateway.monitor(Client(), live, []))
    assert live == {8871: True, 8872: False}
    assert results == ["8871"]
