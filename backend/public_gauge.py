"""Read-only Queensland WMIP context for the loopback demo."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256
import json
import math
from threading import Lock
from time import monotonic
from urllib.parse import quote

import httpx

SITE = "143001C"
ENDPOINT = "https://water-monitoring.information.qld.gov.au/cgi/webservice.exe"
VARIABLES = {"100.00": "gauge_height", "2030.00": "turbidity"}
MAX_RESPONSE_BYTES = 32_768
REFRESH_SECONDS = 3600
# WMIP State Hydrology Archive information sheet v3, page 7.
AEST = timezone(timedelta(hours=10), "AEST")
# Local display rule, measured from each observation, independent of publisher checks.
DELAY_AFTER_SECONDS = 2 * REFRESH_SECONDS


def _now_utc() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Reading:
    value: float
    source_time: str
    quality_code: int
    observed_at_utc: datetime

    def at(self, now: datetime) -> dict:
        age = (now - self.observed_at_utc).total_seconds()
        if age < 0:
            raise ValueError("WMIP observation is in the future")
        return {
            "value": self.value,
            "source_time": self.source_time,
            "quality_code": self.quality_code,
            "observed_at_utc": self.observed_at_utc.isoformat(),
            "age_seconds": int(age),
            "delayed": age >= DELAY_AFTER_SECONDS,
        }


def decode_observations(body: bytes) -> dict[str, Reading | None]:
    """Convert WMIP's AEST clock, preserving the source display and quality flags."""
    data = json.loads(body)
    if type(data["error_num"]) is not int or data["error_num"] != 0 or data["licence"] != "CC_40_BY":
        raise ValueError("Unexpected WMIP result or license")
    stations = data["return"]
    if set(stations) != {SITE}:
        raise ValueError("Unexpected WMIP station")
    readings = {}
    for trace in stations[SITE]:
        code = trace["varfrom"]
        name = VARIABLES[code]
        if code != trace["varto"] or name in readings:
            raise ValueError("Unexpected or duplicate WMIP variable")
        error = trace.get("error_num", 0)
        if type(error) is not int:
            raise ValueError("Invalid WMIP variable error")
        if error == 125:
            readings[name] = None
            continue
        if error != 0:
            raise ValueError("Unexpected WMIP variable error")
        row, = trace["values"]
        stamp = row["time"]
        observed = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=AEST)
        raw_value = row["v"]
        if type(raw_value) not in (int, float, str):
            raise ValueError("Invalid WMIP observation value")
        value = float(raw_value)
        quality = row["q"]
        if (
            observed.strftime("%Y%m%d%H%M%S") != stamp
            or not math.isfinite(value)
            or (name == "turbidity" and value < 0)
            or type(quality) is not int
            or not 0 <= quality <= 150  # WMIP glossary lists 151 and higher codes as unreported.
        ):
            raise ValueError("Invalid WMIP observation")
        readings[name] = Reading(
            value,
            observed.replace(tzinfo=None).isoformat(sep=" ", timespec="minutes"),
            quality,
            observed.astimezone(UTC),
        )
    if set(readings) != set(VARIABLES.values()):
        raise ValueError("Missing requested WMIP variable")
    return readings


def fetch_latest() -> bytes:
    query = {
        "function": "get_latest_ts_values",
        "version": "2",
        "params": {
            "site_list": SITE,
            "datasource": "AT",
            "trace_list": [{"varfrom": code, "varto": code} for code in VARIABLES],
        },
    }
    url = ENDPOINT + "?" + quote(json.dumps(query, separators=(",", ":")))
    with httpx.stream("GET", url, timeout=6, follow_redirects=False) as response:
        response.raise_for_status()
        raw = bytearray()
        for chunk in response.iter_bytes(chunk_size=8192):
            raw.extend(chunk)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ValueError("WMIP response exceeds size limit")
    return bytes(raw)


class PublicGauge:
    """Share one bounded publisher check per hour across local demo sessions."""

    def __init__(self):
        self._lock = Lock()
        self._retry_at = 0.0
        self._result: dict = {}

    def _refresh(self) -> dict:
        checked = _now_utc().isoformat()
        try:
            body = fetch_latest()
            return {
                "status": "available",
                "checked_at_utc": checked,
                "source_sha256": sha256(body).hexdigest(),
                "readings": decode_observations(body),
            }
        except (httpx.HTTPError, KeyError, TypeError, ValueError, OverflowError):
            return {"status": "unavailable", "checked_at_utc": checked}

    def latest(self) -> dict:
        with self._lock:
            if not self._result or monotonic() >= self._retry_at:
                self._result = self._refresh()
                self._retry_at = monotonic() + REFRESH_SECONDS

            result = self._result.copy()
            readings = result.pop("readings", None)
            if readings is not None:
                now = _now_utc()
                result["delay_after_seconds"] = DELAY_AFTER_SECONDS
                try:
                    for name, row in readings.items():
                        result[name] = row.at(now) if row is not None else None
                except ValueError:
                    self._result = {"status": "unavailable", "checked_at_utc": result["checked_at_utc"]}
                    return self._result.copy()
            return result
