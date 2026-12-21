"""NOAA's three-month Pacific index is context, never a short-horizon predictor."""
from datetime import UTC, datetime
import re

import httpx

URL = "https://www.cpc.ncep.noaa.gov/data/indices/RONI.ascii.txt"
SEASONS = "DJF JFM FMA MAM AMJ MJJ JJA JAS ASO SON OND NDJ".split()
LIMIT = 64000


def parse(raw, today):
    if len(raw) > LIMIT:
        raise ValueError("Oversize index")
    lines = raw.decode("ascii").strip().splitlines()
    if len(lines) < 7 or lines[0].split() != ["SEAS", "YR", "ANOM"]:
        raise ValueError("Unknown NOAA format")
    previous, values = None, []
    for line in lines[-6:]:
        season, year, raw_value = line.split()
        if not re.fullmatch(r"20\d\d", year) or not re.fullmatch(r"[+-]?\d\.\d{1,3}", raw_value):
            raise ValueError("Malformed index")
        midpoint = int(year)*12 + SEASONS.index(season)
        value = float(raw_value)
        if abs(value) > 6 or (previous is not None and midpoint != previous+1):
            raise ValueError("Invalid NOAA sequence")
        values.append({"season": season, "year": int(year), "value": value})
        previous = midpoint
    # January is the midpoint of DJF. Retire a reading several releases behind.
    if not 2 <= today.year*12 + today.month-1 - previous <= 4:
        raise ValueError("Expired or unfinished climate season")
    return values


async def fetch(transport=None):
    try:
        async with httpx.AsyncClient(transport=transport, timeout=25, follow_redirects=False,
                                     trust_env=False) as client:
            async with client.stream("GET", URL, headers={"Accept-Encoding": "identity"}) as r:
                if r.status_code != 200 or r.headers.get("content-encoding", "identity") != "identity":
                    return None
                raw = bytearray()
                async for chunk in r.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > LIMIT:
                        return None
        return parse(raw, datetime.now(UTC))
    except (httpx.HTTPError, TimeoutError, ValueError):
        return None
