"""Fixed public endpoints and station identities. No account or board data leaves the host."""

import asyncio
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
import logging
from time import time
from zoneinfo import ZoneInfo

import httpx

LOG = logging.getLogger(__name__)
THAI = "https://api-v3.thaiwater.net/api/v1/thaiwater30/public/"
ITA = "https://monitoramento.defesacivil.itajai.sc.gov.br/api/v1/"
URLS = {
    "level": THAI + "waterlevel_load",
    "rain": THAI + "rain_24h",
    "br_level": ITA + "rios/20001",
    "br_rain": ITA + "chuvas/20002",
}
# lng, lat. PADKND has no published coordinates in the feed. Use the bridge landmark.
STATIONS = {
    "br": dict(
        city="Blumenau",
        river="Itajaí-Açu",
        ll=[-49.06526, -26.9182],
        gauge="PADKND",
        pluviometer="PADKNDCHUVA",
        site="Ponte Adolfo Konder · approximate",
        source="AlertaBlu · Itajaí Civil Defense",
        zone="America/Sao_Paulo",
        datum="m",
        reference="Attention level",
        level_ttl=1800,
        rain_ttl=1800,
    ),
    "th": dict(
        city="Chiang Mai",
        river="Ping",
        ll=[99.004662, 18.787571],
        gauge="P.1",
        pluviometer="ridtele_TP.1",
        site="Nawarat Bridge",
        source="ThaiWater",
        zone="Asia/Bangkok",
        datum="m",
        reference="Critical gauge level",
        level_ttl=9000,
        rain_ttl=10800,
    ),
    "bkk": dict(
        city="Bangkok",
        river="Chao Phraya",
        ll=[100.49277, 13.700301],
        gauge="CPY015",
        pluviometer="CPY015",
        site="Krung Thep Bridge",
        source="ThaiWater",
        zone="Asia/Bangkok",
        datum="m MSL",
        reference="Lower bank · tidal reach",
        level_ttl=2700,
        rain_ttl=7200,
    ),
}


def number(value, unit="", factor=1000, low=-5000, high=30000):
    if unit:
        if not isinstance(value, str) or not value.endswith(" " + unit):
            raise ValueError("Unit mismatch")
        value = value.removesuffix(" " + unit).replace(",", ".")
    try:
        n = Decimal(str(value))
        if (
            not n.is_finite()
            or not Decimal(low) / factor <= n <= Decimal(high) / factor
        ):
            raise ValueError("Outside measurement range")
        return int(round(n * factor))
    except (InvalidOperation, OverflowError) as exc:
        raise ValueError("Invalid measurement") from exc


def when(text, key, now):
    pattern = "%d/%m/%Y às %H:%M" if key == "br" else "%Y-%m-%d %H:%M"
    parsed = datetime.strptime(text, pattern).replace(
        tzinfo=ZoneInfo(STATIONS[key]["zone"])
    )
    at = int(parsed.timestamp())
    if not 0 <= now - at <= 86400:
        raise ValueError("Outside observation window")
    return at


def thai(doc, key, field, now):
    if field == "level":
        doc = doc["waterlevel_data"]
    if doc["result"] != "OK":
        raise ValueError("Upstream unavailable")
    rid = key == "th"
    level = field == "level"
    station_id = (3226 if level else 1316465) if rid else 4
    meta = STATIONS[key]
    code = meta["gauge" if level else "pluviometer"]
    (row,) = (
        r for r in doc["data"] if (r.get("station") or {}).get("id") == station_id
    )
    station = row["station"]
    if station["tele_station_oldcode"] != code or not all(
        abs(float(station["tele_station_" + axis]) - expected) < 0.002
        for axis, expected in zip(("long", "lat"), meta["ll"])
    ):
        raise ValueError("Unexpected station")
    if not level:
        return dict(
            at=when(row["rainfall_datetime"], key, now),
            centi_mm=number(row["rain_1h"], factor=100, low=0, high=50000),
        )
    at = when(row["waterlevel_datetime"], key, now)
    if rid:
        offset = number(station["offset"], low=300500, high=300500)
        ref = number(station["critical_level_m"], low=100, high=10000)
        if ref + offset != number(
            station["critical_level_msl"], low=300000, high=320000
        ):
            raise ValueError("Datum mismatch")
        mm = number(row["waterlevel_msl"], low=299000, high=320000) - offset
    else:
        mm = number(row["waterlevel_msl"], low=-3000, high=10000)
        ref = number(station["min_bank"], low=100, high=10000)
    return dict(at=at, mm=mm, ref=ref)


def blumenau(doc, field, now):
    level = field == "level"
    code = STATIONS["br"]["gauge" if level else "pluviometer"]
    if (
        doc["id"] != (20001 if level else 20002)
        or doc["nome"] != "Estação AlertaBlu " + code
    ):
        raise ValueError("Unexpected station")
    at = when(doc["medido_em"], "br", now)
    if not level:
        return dict(at=at, centi_mm=number(doc["chuva_1_h_mm"], "mm", 100, 0, 50000))
    ref = number(doc["atencao_m"], "m", low=100)
    if not ref < number(doc["alerta_m"], "m") < number(doc["emergencia_m"], "m"):
        raise ValueError("Inconsistent station bands")
    history = {}
    for row in doc.get("serie_12_h") or []:
        try:
            t = when(row["medido_em"], "br", now)
            if t < at:
                history[t] = number(row["nivel_rio_m"], "m")
        except (KeyError, TypeError, ValueError):
            continue
    return dict(at=at, mm=number(doc["nivel_rio_m"], "m"), ref=ref, prior=history)


def parse(documents, now):
    readings = {}
    for key in STATIONS:
        readings[key] = {}
        for field in ("level", "rain"):
            try:
                if key == "br":
                    value = blumenau(documents["br_" + field], field, now)
                else:
                    value = thai(documents[field], key, field, now)
                readings[key][field] = value
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
                LOG.warning("No verified regional reading for %s %s", key, field)
    return readings


async def fetch(client, name):
    try:
        async with asyncio.timeout(25), client.stream("GET", URLS[name]) as response:
            if (
                response.status_code != 200
                or "application/json" not in response.headers.get("content-type", "")
            ):
                raise ValueError("Expected JSON")
            data = bytearray()
            async for chunk in response.aiter_bytes(65536):
                data.extend(chunk)
                if len(data) > 10_000_000:
                    raise ValueError("Oversized response")
            return json.loads(data)
    except (httpx.HTTPError, TimeoutError, ValueError, RecursionError):
        LOG.warning("Regional feed unavailable: %s", name)
        return {}


async def collect():
    async with httpx.AsyncClient(
        trust_env=False,
        follow_redirects=False,
        timeout=18,
        headers={"User-Agent": "HydroShield local research public water data/1.0"},
    ) as client:
        docs = await asyncio.gather(*(fetch(client, name) for name in URLS))
    return parse(dict(zip(URLS, docs)), int(time()))
