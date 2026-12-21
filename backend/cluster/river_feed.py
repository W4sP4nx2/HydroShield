"""Fixed co-located WMIP inputs. Relative time, level changes and completed rainfall only."""
import asyncio
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import json
import re
from urllib.parse import quote

import httpx

from backend.public_gauge import AEST, ENDPOINT, SITE

LIMIT = 65_536
QUALITY = range(151)


@dataclass(frozen=True)
class Trace:
    observed: int
    checked: int
    level: int
    quality: int
    points: tuple[tuple[int, int], ...]
    rain: tuple[tuple[int, int], ...] = ()

    def frame(self, now):
        frame = f"LOAD {now-self.observed} " + " ".join(f"{t}:{v}" for t, v in self.points)
        if self.rain:
            frame += " RAIN " + " ".join(f"{t}:{v}" for t, v in self.rain)
        return frame


def rows_for(raw: bytes, variable: str, units: str):
    if len(raw) > LIMIT:
        raise ValueError("Oversize trace")
    body = json.loads(raw)
    if body["error_num"] != 0 or body["licence"] != "CC_40_BY":
        raise ValueError("Unrecognized source")
    series, = body["return"]["traces"]
    if (series["site"] != SITE or series["error_num"] != 0 or series["compressed"] != "0"
            or series["site_details"]["timezone"] != "10.0"):
        raise ValueError("Unexpected station or clock")
    for key in ("varfrom_details", "varto_details"):
        if series[key]["variable"] != variable or series[key]["units"] != units:
            raise ValueError("Unexpected measurement")
    rows = series["trace"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 512:
        raise ValueError("Missing or oversized trace")
    return rows


def parse(raw: bytes, checked: datetime) -> Trace:
    rows = rows_for(raw, "100.00", "Metres")
    values = []
    for row in rows:
        if type(row["t"]) is not int or not re.fullmatch(r"[0-9]{14}", str(row["t"])):
            raise ValueError("Invalid observation clock")
        stamp = datetime.strptime(str(row["t"]), "%Y%m%d%H%M%S").replace(tzinfo=AEST)
        if not checked - timedelta(hours=48) <= stamp <= checked:
            raise ValueError("Observation outside request interval")
        if type(row["q"]) is not int or row["q"] not in QUALITY:
            raise ValueError("Unreported quality")
        if not isinstance(row["v"], str) or not re.fullmatch(r"-?\d{1,3}(?:\.\d{1,3})?", row["v"]):
            raise ValueError("Invalid stage")
        mm = int(Decimal(row["v"]) * 1000)
        t = int(stamp.timestamp())
        if abs(mm) > 100_000 or (values and t <= values[-1][0]):
            raise ValueError("Invalid level or out-of-order reading")
        values.append((t, mm))
    end, level = values[-1]
    return Trace(end, int(checked.timestamp()), level, rows[-1]["q"],
                 tuple((t-end, value-level) for t, value in values))


def rainfall(raw, observed):
    """Report-time end is explicit. A missing or rejected hour never means zero rain."""
    values = []
    previous = None
    for row in rows_for(raw, "10.00", "millimetres"):
        if type(row["t"]) is not int or len(str(row["t"])) != 14 or row["t"] % 10000:
            raise ValueError("Invalid rainfall hour")
        end = datetime.strptime(str(row["t"]), "%Y%m%d%H%M%S").replace(tzinfo=AEST)
        offset = int(end.timestamp()) - observed
        if previous is not None and offset <= previous:
            raise ValueError("Invalid rainfall order")
        previous = offset
        if (offset > 0 or offset < -30*3600 or type(row["q"]) is not int
                or row["q"] not in (1, 10, 130)):
            continue
        if not isinstance(row["v"], str) or not re.fullmatch(r"\d{1,3}(?:\.\d{1,2})?", row["v"]):
            raise ValueError("Bad rainfall amount")
        value = int(Decimal(row["v"]) * 100)
        if value > 50000:
            raise ValueError("Rainfall outside supported range")
        values.append((offset, value))
    return tuple(values)


async def measurement(now, rain, transport):
    if rain:
        # WMIP anchors totals to start_time, including its minutes and seconds.
        now = now.replace(minute=0, second=0, microsecond=0)
    variable = "10.00" if rain else "100.00"
    params = dict(site_list=SITE, datasource="AT", varfrom=variable, varto=variable,
                  data_type="tot" if rain else "point", interval="hour" if rain else "minute",
                  multiplier="1" if rain else "15",
                  start_time=(now-timedelta(hours=30 if rain else 24)).strftime("%Y%m%d%H%M%S"),
                  end_time=now.strftime("%Y%m%d%H%M%S"))
    if rain:
        params["report_time"] = "end"
    query = json.dumps(dict(function="get_ts_traces", version="2", params=params), separators=(",", ":"))
    url = ENDPOINT + "?" + quote(query)
    async with httpx.AsyncClient(transport=transport, timeout=30, follow_redirects=False, trust_env=False) as client:
        async with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as reply:
            if reply.status_code != 200 or reply.headers.get("content-encoding", "identity") != "identity":
                raise ValueError("Public station unavailable")
            raw = bytearray()
            async for chunk in reply.aiter_bytes():
                if len(raw) + len(chunk) > LIMIT:
                    raise ValueError("Oversize station response")
                raw.extend(chunk)
    return bytes(raw)


async def fetch(transport=None):
    now = datetime.now(AEST)
    level, rain = await asyncio.gather(measurement(now, False, transport), measurement(now, True, transport),
                                       return_exceptions=True)
    if isinstance(level, BaseException):
        raise level
    trace = parse(level, datetime.now(UTC))
    if isinstance(rain, (httpx.HTTPError, ValueError, TimeoutError)):
        return trace
    if isinstance(rain, BaseException):
        raise rain
    try:
        return replace(trace, rain=rainfall(rain, trace.observed))
    except (TypeError, KeyError, ValueError, OverflowError, RecursionError):
        return trace
