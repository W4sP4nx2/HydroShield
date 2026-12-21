"""Frozen event evidence. Local wall clocks are aligned only within a city."""

import calendar
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path

import httpx

from backend.cluster.regional_feeds import STATIONS, THAI, number
from backend.cluster.regional_monitor import CADENCE, ROOT

CACHE = ROOT / "tmp/regional-validation"
BANDS = {"br": 4000, "th": 3700, "bkk": 2160}
MONTHS = {
    (
        "th",
        "2024-09",
    ): "6044d482d4eae4523efcf72be1b419379d33590960dd345a91a4717f87f169b0",
    (
        "th",
        "2024-10",
    ): "4a677fd7665d7032ebcb2f5cf69b2af7a22e8de5c50609242ae4685df8a85d78",
    (
        "bkk",
        "2021-11",
    ): "e36c9317bf96dfa7604773fcd0d46629a1e489aff75c0c42cbb25573538ab03d",
    (
        "bkk",
        "2022-10",
    ): "a1672bdc2ab8ae9bec73f70d9fd2759195361814f9aaab9e38e871a813db3637",
    (
        "bkk",
        "2025-10",
    ): "bbc7e734f2079d95c3f6a26724c404c013e51642f2b8fa3df3b2eeefc48554af",
    (
        "bkk",
        "2025-11",
    ): "09a3c4c07a174e0bf9a4404363e51dcd1369e41b2b29426d9f8bb451772aa2f4",
}

# Morning / date-only reports have no invented onset clock. See ADR-026.
EVENTS = {
    "br": [
        ("2023-10-07 18:00", "8.08 m · flood condition", "br7"),
        ("2023-10-12 10:00", "8.15 m · flood condition", "br12"),
    ],
    "th": [
        ("2024-09-24 21:00", "Pa Phrao Nok · approximate overflow", "ct1"),
        ("2024-10-03 20:00", "Flooded streets · evening update", "ct2"),
    ],
    "bkk": [
        ("2021-11-08 08:00", "Rama III · approximate overflow", "bk21"),
        ("2022-10-13 09:49", "Rama III · traffic report", "bk22"),
    ],
}
UNTIMED = [
    ("2025-10-23", "Riverside walkway · uncertain location and time", "bk25oct"),
    ("2025-11-09", "Bangkok Noi · no onset time", "bk25"),
]
CONTROL = ("2026-09-12 05:00", "7.86 m crest · below 8 m", "br0926")
# Local, dated bulletin observations in mm. No forecasts or interpolated slots.
BULLETINS = [
    ("2023-10-07 13:00", 6000, "br7obs"),
    ("2023-10-07 15:00", 7280, "br7second"),
    ("2023-10-12 09:00", 7880, "br12obs"),
    ("2026-09-11 22:00", 6730, "br0926obs"),
]
SOURCES = {
    "br7obs": "https://ocp.news/seguranca/nivel-do-rio-itajai-acu-sobe-34-centimetros-em-uma-hora-e-chega-aos-6-metros-em-blumenau",
    "br12obs": "https://portalmenina.com.br/nivel-do-rio-itajai-acu-volta-a-subir-em-blumenau-e-cidade-pode-ter-nova-enchente/",
    "br7": "https://www.cruzeirodovale.com.br/geral/rio-passa-dos-8-metros-e-blumenau-confirma-enchente/",
    "br12": "https://www.jornaldepomerode.com.br/rio-itajai-acu-atinge-8m-em-blumenau-e-cidade-entra-em-estado-de-enchente/",
    "br0926": "https://www.nsctotal.com.br/cotidiano/nivel-do-rio-em-blumenau-chega-perto-da-cota-de-alerta-maximo-mas-cidade-deve-escapar-de-enchente",
    "br0926obs": "https://oblumenauense.com.br/?p=395922",
    "bk21": "https://www.pptvhd36.com/news/%E0%B8%AA%E0%B8%B1%E0%B8%87%E0%B8%84%E0%B8%A1/160059",
    "bk22": "https://www.matichon.co.th/local/news_3615852",
    "bk25": "https://webportal.bangkok.go.th/bangkoknoi/page/main/4797/%E0%B8%84%E0%B8%B9%E0%B9%88%E0%B8%A1%E0%B8%B7%E0%B8%AD%E0%B8%9C%E0%B8%B9%E0%B9%89%E0%B9%83%E0%B8%8A%E0%B9%89%E0%B8%87%E0%B8%B2%E0%B8%99%E0%B8%A3%E0%B8%B0%E0%B8%9A%E0%B8%9A%E0%B8%AB%E0%B8%A5%E0%B8%B1%E0%B8%87%E0%B8%9A%E0%B9%89%E0%B8%B2%E0%B8%99_Bangkok-PORTAL.pdf/50/info/506141",
    "ct1": "https://www.naewna.com/local/831284",
    "ct2": "https://www.chiangmainews.co.th/news/chiangmai/3458481/",
    "bk25oct": "https://www.bangkokbiznews.com/news/news-update/1204396",
    "br7second": "https://angelinawittmann.blogspot.com/2023/10/informacoes-e-acompanhando-meteorologia.html",
}


def window(month):
    start = datetime.fromisoformat(month + "-01")
    days = calendar.monthrange(start.year, start.month)[1]
    return start, days


def url(city, month):
    if (city, month) not in MONTHS:
        raise ValueError("Unregistered archive")
    _, days = window(month)
    station = {"th": 3226, "bkk": 4}[city]
    return (
        THAI
        + "waterlevel_graph?station_type=tele_waterlevel&station_id="
        + str(station)
        + f"&start_date={month}-01&end_date={month}-{days}"
    )


def parse(city, month, raw):
    doc = json.loads(raw)
    data = doc["data"]
    if doc["result"] != "OK" or data["min_bank"] != {"th": 304.2, "bkk": 2.161}[city]:
        raise ValueError("Unexpected station datum")
    start, days = window(month)
    rows = data["graph_data"]
    step = CADENCE[city]
    if len(rows) != days * 86400 // step:
        raise ValueError("Unexpected archive length")
    observations = {}
    rejected = 0
    for i, row in enumerate(rows):
        t = start + timedelta(seconds=step * i)
        if row["datetime"] != t.strftime("%Y-%m-%d %H:%M"):
            raise ValueError("Wrong date, duplicate or unordered time")
        value = row["value"]
        if value is None:
            continue
        try:
            if type(value) not in (int, float):
                raise ValueError("Non-numeric observation")
            observations[t] = (
                number(value, low=299000, high=320000) - 300500
                if city == "th"
                else number(value, low=-3000, high=10000)
            )
        except ValueError:
            rejected += 1
    return observations, len(rows), rejected


def verified(path, city, month, fetch):
    digest = MONTHS[city, month]
    missing = not path.exists()
    if missing and fetch:
        response = httpx.get(
            url(city, month), trust_env=False, timeout=30, follow_redirects=False
        )
        response.raise_for_status()
        raw = response.content
    else:
        raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(
            f"Snapshot changed for {city} {month}. Review the source revision."
        )
    data = parse(city, month, raw)
    if missing:
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as f:
            f.write(raw)
    return data


def load(folder: Path = CACHE, fetch=False):
    readings = {key: {} for key in STATIONS}
    coverage = {key: dict(expected=0, rejected=0) for key in STATIONS}
    for city, month in MONTHS:
        data, total, errors = verified(
            folder / f"{city}-{month}.json", city, month, fetch
        )
        readings[city].update(data)
        coverage[city]["expected"] += total
        coverage[city]["rejected"] += errors
    readings["br"] = {datetime.fromisoformat(t): mm for t, mm, _ in BULLETINS}
    for key, values in readings.items():
        coverage[key]["valid"] = len(values)
    return readings, coverage
