"""Rebuild the local river benchmark inputs from fixed public WMIP records only."""
from datetime import datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path
import re
from urllib.parse import quote

import httpx

from backend.public_gauge import AEST, ENDPOINT, SITE

YEARS = (2022, 2023, 2024, 2025)
ARCHIVE = Path(__file__).resolve().parents[1] / "tmp" / "savages-history"
LIMIT = 2_000_000


def download(folder=ARCHIVE):
    """Only run on explicit request. Never overwrite an earlier snapshot."""
    folder.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=65, trust_env=False, follow_redirects=False) as client:
        for year in YEARS:
            for variable, kind in (("100.00", "point"), ("10.00", "tot")):
                path = folder / f"{year}-{variable}.json"
                if path.exists():
                    continue
                params = dict(site_list=SITE, datasource="AT", varfrom=variable, varto=variable, data_type=kind,
                              interval="hour", multiplier="1", start_time=f"{year}0101000000",
                              end_time=f"{year+1}0101000000")
                if kind == "tot":
                    params["report_time"] = "end"
                q = json.dumps(dict(function="get_ts_traces", version="2", params=params), separators=(",", ":"))
                with client.stream("GET", ENDPOINT + "?" + quote(q)) as response:
                    response.raise_for_status()
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw) > LIMIT:
                            raise ValueError("Oversize history")
                hourly(raw, year, variable)
                with path.open("xb") as f:
                    f.write(raw)


def hourly(raw, year, variable):
    """Use only exact, publisher-rated good hours in this calendar year. No interpolation."""
    rain = variable == "10.00"
    if len(raw) > LIMIT or variable not in ("10.00", "100.00") or year not in YEARS:
        raise ValueError("Unexpected archive")
    doc = json.loads(raw)
    trace, = doc["return"]["traces"]
    if (doc["licence"] != "CC_40_BY" or doc["error_num"] or trace["error_num"] or
            trace["site"] != SITE or trace["site_details"]["timezone"] != "10.0" or trace["compressed"] != "0"):
        raise ValueError("Unexpected station, licence or clock")
    for name in ("varfrom_details", "varto_details"):
        spec = trace[name]
        if spec["variable"] != variable or spec["units"] != ("millimetres" if rain else "Metres"):
            raise ValueError("Incorrect archive units")
    start = datetime(year, 1, 1, tzinfo=AEST)
    end = datetime(year+1, 1, 1, tzinfo=AEST)
    output = {}
    previous = None
    for row in trace["trace"]:
        if type(row["t"]) is not int or len(str(row["t"])) != 14 or type(row["q"]) is not int:
            raise ValueError("Bad observation metadata")
        stamp = datetime.strptime(str(row["t"]), "%Y%m%d%H%M%S").replace(tzinfo=AEST)
        if (previous and stamp <= previous) or not start <= stamp <= end + timedelta(hours=int(rain)):
            raise ValueError("Bad archive order or date")
        previous = stamp
        if stamp >= end or stamp.minute or stamp.second or row["q"] not in (1, 10):
            continue
        pattern = r"\d{1,3}(?:\.\d{1,2})?" if rain else r"-?\d{1,3}(?:\.\d{1,3})?"
        if not isinstance(row["v"], str) or not re.fullmatch(pattern, row["v"]):
            raise ValueError("Invalid observation")
        value = int(Decimal(row["v"]) * (100 if rain else 1000))
        if abs(value) > (50000 if rain else 100000):
            raise ValueError("Out-of-range observation")
        output[int((stamp-start).total_seconds()//3600)] = value
    if not output:
        raise ValueError("No usable hourly records")
    return output


def windows(level, rain, hours):
    """A common cohort across horizons. Never cross the calendar-year split."""
    for t in range(6, hours - 3):
        if all(i in level for i in range(t-6, t+4)) and all(i in rain for i in range(t-5, t+1)):
            yield ([level[i] for i in range(t-6, t+1)], [rain[i] for i in range(t-5, t+1)],
                   [level[i] - level[t] for i in range(t+1, t+4)])


def sample(year, folder=ARCHIVE):
    stages, rainfall = (hourly((folder / f"{year}-{v}.json").read_bytes(), year, v)
                        for v in ("100.00", "10.00"))
    hours = (datetime(year+1, 1, 1)-datetime(year, 1, 1)).days * 24
    rows = list(windows(stages, rainfall, hours))
    if len(rows) < hours * 0.60:
        raise ValueError(f"Insufficient observations in {year}")
    return rows, hours - 9
