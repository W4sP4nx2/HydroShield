import json
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
import pytest

from backend import public_gauge
from backend.intake_demo import create_app


def _payload(site=public_gauge.SITE):
    return {
        "error_num": 0,
        "licence": "CC_40_BY",
        "return": {site: [
            {"varfrom": "100.00", "varto": "100.00", "values": [
                {"time": "20261211100000", "v": "1.429", "q": 130},
            ]},
            {"varfrom": "2030.00", "varto": "2030.00", "error_num": 125},
        ]},
    }


def test_gauge_route_verifies_station_and_throttles_repeated_checks(tmp_path, monkeypatch):
    calls = []
    ticks = [0]
    start = datetime(2026, 12, 11, 1, 30, tzinfo=UTC)

    def fetch():
        calls.append(ticks[0])
        data = _payload() if len(calls) == 1 else _payload("143113A")
        return json.dumps(data).encode()

    monkeypatch.setattr(public_gauge, "fetch_latest", fetch)
    monkeypatch.setattr(public_gauge, "monotonic", lambda: ticks[0])
    monkeypatch.setattr(public_gauge, "_now_utc", lambda: start + timedelta(seconds=ticks[0]))
    route = "/demo/research/savages-crossing"
    with TestClient(create_app(tmp_path / "state.sqlite3"), base_url="http://localhost") as client:
        assert client.get(route).status_code == 401
        assert client.get("/").is_success
        assert calls == []
        first = client.get(route)
        reading = first.json()
        assert first.headers["cache-control"] == "no-store"
        assert reading["status"] == "available"
        assert reading["delay_after_seconds"] == 7200
        assert reading["gauge_height"] == {
            "value": 1.429, "source_time": "2026-12-11 10:00", "quality_code": 130,
            "observed_at_utc": "2026-12-11T00:00:00+00:00", "age_seconds": 5400, "delayed": False,
        }
        assert reading["turbidity"] is None
        assert len(reading["source_sha256"]) == 64
        assert client.get(route).json() == reading
        ticks[0] = 1799
        cached = client.get(route).json()
        assert cached["checked_at_utc"] == reading["checked_at_utc"]
        assert cached["gauge_height"]["age_seconds"] == 7199
        assert not cached["gauge_height"]["delayed"]
        ticks[0] = 1800
        cached = client.get(route).json()
        assert cached["gauge_height"]["age_seconds"] == 7200
        assert cached["gauge_height"]["delayed"]
        assert cached["source_sha256"] == reading["source_sha256"]
        assert calls == [0]
        ticks[0] = public_gauge.REFRESH_SECONDS
        result = client.get(route).json()
        assert result["status"] == "unavailable"
        assert "gauge_height" not in result
        assert client.get(route).json() == result
        assert len(calls) == 2


def test_gauge_decoder_rejects_non_finite_observations():
    data = _payload()
    data["return"][public_gauge.SITE][0]["values"][0]["v"] = "NaN"
    with pytest.raises(ValueError, match="Invalid WMIP observation"):
        public_gauge.decode_observations(json.dumps(data).encode())


def test_each_variable_uses_its_own_aest_clock_across_utc_midnight(monkeypatch):
    data = _payload()
    data["return"][public_gauge.SITE][1] = {
        "varfrom": "2030.00", "varto": "2030.00",
        "values": [{"time": "20261211073215", "v": "0.0", "q": 10}],
    }
    now = datetime(2026, 12, 11, 0, 32, 15, tzinfo=UTC)
    monkeypatch.setattr(public_gauge, "_now_utc", lambda: now)
    monkeypatch.setattr(public_gauge, "fetch_latest", lambda: json.dumps(data).encode())
    result = public_gauge.PublicGauge().latest()
    assert result["turbidity"] == {
        "value": 0, "source_time": "2026-12-11 07:32", "quality_code": 10,
        "observed_at_utc": "2026-12-10T21:32:15+00:00", "age_seconds": 10800, "delayed": True,
    }
    assert result["gauge_height"]["age_seconds"] == 1935
    assert not result["gauge_height"]["delayed"]


@pytest.mark.parametrize("override", [
    {"time": "20261211100001"}, {"time": "20261211100060"}, {"q": True}, {"q": 151},
    {"q": 255}, {"v": True}, {"v": "inf"}, {"v": 10 ** 400},
])
def test_unusable_and_future_values_are_withheld(monkeypatch, override):
    data = _payload()
    data["return"][public_gauge.SITE][0]["values"][0].update(override)
    now = datetime(2026, 12, 11, tzinfo=UTC)
    monkeypatch.setattr(public_gauge, "_now_utc", lambda: now)
    monkeypatch.setattr(public_gauge, "fetch_latest", lambda: json.dumps(data).encode())
    gauge = public_gauge.PublicGauge()
    expected = {"status": "unavailable", "checked_at_utc": now.isoformat()}
    assert gauge.latest() == expected
    assert gauge.latest() == expected
