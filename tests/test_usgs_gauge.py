"""Exercise the public gauge without contacting the publisher."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from unittest.mock import Mock

from fastapi.testclient import TestClient
import httpx
import pytest

from backend import usgs_gauge as gauge
from backend.intake_demo import create_app


NOW = datetime(2026, 12, 13, 6, 42, 24, tzinfo=UTC)
UNAVAILABLE = {"status": "unavailable", "checked_at_utc": NOW.isoformat()}


def payload():
    return {
        "type": "FeatureCollection", "numberReturned": 1,
        "features": [{
            "type": "Feature",
            "properties": {
                "time_series_id": "ff35c1e5697d45f8bcb183b0689a81ee",
                "monitoring_location_id": "USGS-073802512",
                "parameter_code": "63680", "statistic_id": "00011",
                "time": "2026-12-13T06:00:07+00:00", "value": "81.9",
                "unit_of_measure": "_FNU", "approval_status": "Provisional", "qualifier": None,
            },
            "geometry": {"type": "Point", "coordinates": [-90.04119470791454, 29.398580280129266]},
        }],
    }


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    ticks = [0]
    monkeypatch.setattr(gauge.UsgsGauge, "_result", {})
    monkeypatch.setattr(gauge.UsgsGauge, "_retry_at", 0)
    monkeypatch.setattr(gauge, "monotonic", lambda: ticks[0])
    monkeypatch.setattr(gauge, "_now_utc", lambda: NOW + timedelta(seconds=ticks[0]))

    def no_network(*args, **kwargs):
        pytest.fail("Unexpected network call")

    monkeypatch.setattr(httpx, "stream", no_network)
    return ticks


def test_shared_cache_recomputes_age_and_withholds_failed_refresh(monkeypatch, clock):
    calls = []
    body = json.dumps(payload()).encode()

    def fetch():
        calls.append(clock[0])
        if len(calls) == 2:
            raise httpx.ReadTimeout("timeout")
        return body

    monkeypatch.setattr(gauge, "fetch_latest", fetch)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: gauge.UsgsGauge().latest(), range(10)))
    expected = {
        "status": "available", "value_fnu": 81.9, "approval_status": "Provisional",
        "observed_at_utc": "2026-12-13T06:00:07+00:00", "checked_at_utc": NOW.isoformat(),
        "age_seconds": 2537, "source_sha256": sha256(body).hexdigest(),
    }
    assert calls == [0]
    assert results == [expected] * 10
    results[0].clear()
    clock[0] = 1799
    assert gauge.UsgsGauge().latest() == {**expected, "age_seconds": 4336}
    clock[0] = 1800
    failed = gauge.UsgsGauge().latest()
    assert failed == {"status": "unavailable", "checked_at_utc": (NOW + timedelta(minutes=30)).isoformat()}
    clock[0] = 3599
    assert gauge.UsgsGauge().latest() == failed
    clock[0] = 3600
    assert gauge.UsgsGauge().latest()["age_seconds"] == 6137
    assert calls == [0, 1800, 3600]


def test_approved_zero_is_valid_and_clock_rollback_withholds_future(monkeypatch):
    data = payload()
    data["features"][0]["properties"].update(
        time="2026-12-13T06:42:23.500Z", value=0, approval_status="Approved",
    )
    monkeypatch.setattr(gauge, "fetch_latest", lambda: json.dumps(data).encode())
    result = gauge.UsgsGauge().latest()
    assert result["age_seconds"] == 0 and result["value_fnu"] == 0
    assert result["approval_status"] == "Approved"
    monkeypatch.setattr(gauge, "_now_utc", lambda: NOW - timedelta(seconds=1))
    assert gauge.UsgsGauge().latest() == UNAVAILABLE


@pytest.mark.parametrize("overrides", [
    {"time_series_id": "other"}, {"monitoring_location_id": "USGS-07380260"},
    {"parameter_code": "63681"}, {"statistic_id": "00003"}, {"unit_of_measure": "_NTU"},
    {"qualifier": ["REVISED"]}, {"approval_status": "Unknown"},
    {"time": "2026-12-13T06:42:24.001Z"}, {"time": "2026-12-13T06:00:00"},
    {"time": "2026-12-13T06:00:00+01:00"}, {"time": "2026-12-13T06:00Z"},
    {"time": "2026-12-13T06:42:60Z"}, {"value": True}, {"value": None},
    {"value": -0.01}, {"value": "inf"}, {"value": "NaN"}, {"value": "1_2"},
])
def test_reject_wrong_series_qualifications_clock_or_value(monkeypatch, overrides):
    data = payload()
    data["features"][0]["properties"].update(overrides)
    monkeypatch.setattr(gauge, "fetch_latest", lambda: json.dumps(data).encode())
    assert gauge.UsgsGauge().latest() == UNAVAILABLE


@pytest.mark.parametrize("case", ["empty", "duplicate", "count", "location", "qualifier", "paged", "invalid"])
def test_reject_missing_or_ambiguous_observations(monkeypatch, case):
    data = payload()
    feature = data["features"][0]
    if case == "empty":
        data["features"].clear()
    elif case == "duplicate":
        data["features"].append(feature)
    elif case == "count":
        data["numberReturned"] = 2
    elif case == "location":
        feature["geometry"]["coordinates"][0] += 0.01
    elif case == "qualifier":
        del feature["properties"]["qualifier"]
    elif case == "paged":
        data["links"] = [{"rel": "next"}]
    body = b"{" if case == "invalid" else json.dumps(data).encode()
    monkeypatch.setattr(gauge, "fetch_latest", lambda: body)
    assert gauge.UsgsGauge().latest() == UNAVAILABLE


@pytest.mark.parametrize("status, size, delay", [
    (200, 0, 0), (302, 0, 0), (503, 0, 0), (200, 32_769, 0), (200, 0, 7),
])
def test_public_request_is_fixed_and_bounded(monkeypatch, clock, status, size, delay):
    @contextmanager
    def stream(method, url, **kwargs):
        assert method == "GET" and url == (
            "https://api.waterdata.usgs.gov/ogcapi/v0/collections/latest-continuous/items"
            "?monitoring_location_id=USGS-073802512&parameter_code=63680&f=json&limit=4"
        )
        assert kwargs == {
            "headers": {"Accept-Encoding": "identity"}, "timeout": 6,
            "follow_redirects": False, "trust_env": False,
        }
        clock[0] += delay
        body = json.dumps(payload()).encode().ljust(size)
        yield httpx.Response(status, content=body, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "stream", stream)
    result = gauge.UsgsGauge().latest()
    if status == 200 and not size and not delay:
        assert result["status"] == "available"
    else:
        assert result == UNAVAILABLE


def test_hackberry_bay_route_requires_session_before_fetch_and_when_cached(tmp_path, monkeypatch):
    fetch = Mock(return_value=json.dumps(payload()).encode())
    monkeypatch.setattr(gauge, "fetch_latest", fetch)
    route = "/demo/research/hackberry-bay"
    with TestClient(create_app(tmp_path / "state.sqlite3"), base_url="http://localhost") as client:
        assert client.get(route).status_code == 401
        assert client.get("/").is_success
        fetch.assert_not_called()

        response = client.get(route)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        reading = response.json()
        assert reading["status"] == "available"
        assert reading["value_fnu"] == 81.9
        assert reading["approval_status"] == "Provisional"
        assert reading["observed_at_utc"] == "2026-12-13T06:00:07+00:00"
        assert client.get(route).json() == reading

        client.cookies.clear()
        assert client.get(route).status_code == 401
        fetch.assert_called_once_with()
