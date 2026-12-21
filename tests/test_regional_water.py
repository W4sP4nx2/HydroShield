"""Synthetic station packets plus the real, offline compiled warning rules."""

import asyncio
from datetime import datetime, timezone
import json
import shutil

import httpx
import pytest

from backend.cluster import regional_feeds as feeds, regional_monitor as monitor
from scripts.build_regional_warning import build

NOW = int(datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc).timestamp())


def documents():
    def station(id, code, lon, lat, **fields):
        return dict(
            id=id,
            tele_station_oldcode=code,
            tele_station_long=lon,
            tele_station_lat=lat,
            **fields,
        )

    bkk = station(4, "CPY015", 100.49277, 13.700301, min_bank=2.16)
    ping = station(
        3226,
        "P.1",
        99.004662,
        18.787571,
        offset=300.5,
        critical_level_m=3.7,
        critical_level_msl=304.2,
    )
    pluviometer = station(1316465, "ridtele_TP.1", 99.005066, 18.787005)
    return {
        "level": {
            "waterlevel_data": {
                "result": "OK",
                "data": [
                    dict(
                        station=bkk,
                        waterlevel_datetime="2026-12-21 12:50",
                        waterlevel_msl="-0.11",
                    ),
                    dict(
                        station=ping,
                        waterlevel_datetime="2026-12-21 12:00",
                        waterlevel_msl="304.20",
                    ),
                ],
            }
        },
        "rain": {
            "result": "OK",
            "data": [
                dict(
                    station=st,
                    rainfall_datetime="2026-12-21 11:00",
                    rain_1h=value,
                    rain_24h=45,
                )
                for st, value in [(bkk, 0), (pluviometer, 20.25)]
            ],
        },
        "br_level": dict(
            id=20001,
            nome="Estação AlertaBlu PADKND",
            medido_em="21/12/2026 às 03:00",
            nivel_rio_m="3,90 m",
            atencao_m="4,00 m",
            alerta_m="6,00 m",
            emergencia_m="8,00 m",
            serie_12_h=[
                dict(medido_em="21/12/2026 às 02:50", nivel_rio_m="3,78 m"),
                dict(medido_em="21/12/2026 às 02:55", nivel_rio_m="3,85 m"),
            ],
        ),
        "br_rain": dict(
            id=20002,
            nome="Estação AlertaBlu PADKNDCHUVA",
            medido_em="21/12/2026 às 02:55",
            chuva_1_h_mm="0,00 mm",
        ),
    }


def test_stations_clocks_units_and_rain_period():
    result = feeds.parse(documents(), NOW)
    assert result["br"]["level"]["at"] == NOW
    assert result["br"]["rain"] == dict(at=NOW - 300, centi_mm=0)
    assert result["th"]["level"] == dict(at=NOW - 3600, mm=3700, ref=3700)
    assert result["th"]["rain"] == dict(at=NOW - 7200, centi_mm=2025)
    assert result["bkk"]["level"] == dict(at=NOW - 600, mm=-110, ref=2160)
    assert result["bkk"]["rain"]["centi_mm"] == 0


@pytest.mark.parametrize(
    "value", [None, False, -9999, -1, 501, "abc", "NaN", "Infinity"]
)
def test_bad_rain_is_not_a_dry_hour(value):
    docs = documents()
    docs["rain"]["data"][1]["rain_1h"] = value
    result = feeds.parse(docs, NOW)
    assert "rain" not in result["th"]
    assert result["th"]["level"]["mm"] == 3700 and "rain" in result["bkk"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("tele_station_long", 0),
        ("tele_station_oldcode", "P.2"),
        ("critical_level_msl", 3.7),
        ("offset", 0),
    ],
)
def test_station_and_datum_are_verified(field, value):
    docs = documents()
    docs["level"]["waterlevel_data"]["data"][1]["station"][field] = value
    result = feeds.parse(docs, NOW)
    assert "level" not in result["th"] and "level" in result["bkk"]


def test_bad_identity_time_and_units_fail_independently():
    docs = documents()
    docs["br_level"]["nivel_rio_m"] = "4,30 mm"
    docs["br_rain"]["medido_em"] = "21/12/2026 às 03:01"
    docs["rain"]["data"].append(docs["rain"]["data"][0])
    result = feeds.parse(docs, NOW)
    assert result["br"] == {} and "rain" not in result["bkk"]
    assert "rain" in result["th"]


def test_fixed_urls_refuse_redirects_and_missing_content():
    def handle(request):
        assert str(request.url) in feeds.URLS.values()
        assert "authorization" not in request.headers
        if str(request.url) == feeds.URLS["level"]:
            return httpx.Response(302, headers={"Location": "https://example.invalid/"})
        return httpx.Response(200, text="{}")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            for name in feeds.URLS:
                assert await feeds.fetch(client, name) == {}

    asyncio.run(run())


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    if not shutil.which("rustc"):
        pytest.skip("Rust compiler required")
    folder = tmp_path_factory.mktemp("regional-native")
    build(folder)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(monitor, "WORKER", folder / monitor.WORKER.name)
        assert monitor.verified()
        yield


def test_refresh_to_rust_partial_fallback_and_expiry(binary, monkeypatch):
    docs = documents()

    class Store(dict):
        def set(self, k, v, ex):
            assert ex == 86400
            self[k] = v

    store = Store()

    async def collect():
        return feeds.parse(docs, NOW)

    monkeypatch.setattr(monitor, "collect", collect)
    monkeypatch.setattr(monitor.time, "time", lambda: NOW)
    monitor.refresh(store)
    key = monitor.prefix() + "cases"
    raw = json.loads(store[key])
    result = {k: monitor.present(v, NOW) for k, v in raw.items()}
    assert result["br"]["level"]["signal"] == "rising"
    assert result["br"]["rate"] == 720
    assert result["th"]["level"]["signal"] == "reached"
    assert result["th"]["rain"]["signal"] == "heavy"
    assert result["bkk"]["rain"]["state"] == "stale"
    assert result["bkk"]["level"]["signal"] == "observe"
    assert monitor.present(raw["br"], NOW + 390)["level"]["signal"] == "hold"
    docs.pop("level")
    monitor.refresh(store)
    raw = json.loads(store[key])
    latest = monitor.present(raw["th"], NOW)
    assert latest["level"]["state"] == "offline" and latest["level"]["signal"] == "hold"
    assert latest["rain"]["signal"] == "heavy" and latest["id"] != result["th"]["id"]
    assert monitor.present(raw["br"], NOW)["id"] == result["br"]["id"]
    assert len(raw["br"]["trace"]) == 3


def test_older_packet_cannot_replace_newer_or_create_rise(binary):
    old = monitor.assemble(
        "th", {"level": dict(at=NOW, ref=3700, mm=3400)}, {}, NOW, True
    )
    new = monitor.assemble("th", feeds.parse(documents(), NOW)["th"], old, NOW, True)
    case = monitor.present(new, NOW)
    assert case["level"]["mm"] == 3400 and case["level"]["signal"] == "hold"
    assert case["rain"]["signal"] == "heavy"


def test_unverified_native_binary_withholds_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(monitor, "WORKER", tmp_path / "missing")
    assert not monitor.verified()
    case = monitor.assemble("br", feeds.parse(documents(), NOW)["br"], {}, NOW, False)
    view = monitor.present(case, NOW)
    assert view["level"]["mm"] == 3900 and view["level"]["signal"] == "hold"
    assert not view["native"]
