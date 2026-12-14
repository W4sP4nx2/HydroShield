"""Public Hackberry Bay turbidity context. This reader never runs a forecast."""

from datetime import UTC, datetime
from hashlib import sha256
import json
import math
import re
from threading import Lock
from time import monotonic

import httpx


ENDPOINT = (
    "https://api.waterdata.usgs.gov/ogcapi/v0/collections/latest-continuous/items"
    "?monitoring_location_id=USGS-073802512&parameter_code=63680&f=json&limit=4"
)
SERIES = {
    "monitoring_location_id": "USGS-073802512",
    "time_series_id": "ff35c1e5697d45f8bcb183b0689a81ee",
    "parameter_code": "63680",
    "statistic_id": "00011",
    "unit_of_measure": "_FNU",
    "qualifier": None,
}
COORDINATES = [-90.04119470791454, 29.398580280129266]
MAX_RESPONSE_BYTES = 32_768
REFRESH_SECONDS = 30 * 60
TIMEOUT_SECONDS = 6
UTC_STAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|\+00:00)"
)


def _now_utc() -> datetime:
    return datetime.now(UTC)


def fetch_latest() -> bytes:
    """Use a fixed public query with no caller headers, credentials or redirects."""
    deadline = monotonic() + TIMEOUT_SECONDS
    with httpx.stream(
        "GET", ENDPOINT, headers={"Accept-Encoding": "identity"},
        timeout=TIMEOUT_SECONDS, follow_redirects=False, trust_env=False,
    ) as response:
        response.raise_for_status()
        if response.status_code != 200 or response.headers.get("content-encoding", "identity") != "identity":
            raise ValueError("Expected a complete, uncompressed public USGS response")
        raw = bytearray()
        for chunk in response.iter_bytes():
            if monotonic() > deadline or len(raw) + len(chunk) > MAX_RESPONSE_BYTES:
                raise ValueError("USGS response exceeded request limits")
            raw.extend(chunk)
    return bytes(raw)


def decode_observation(body: bytes, checked: datetime) -> dict:
    """Accept one unqualified observation of the pinned series and preserve its status."""
    data = json.loads(body)
    features = data["features"]
    if (
        data["type"] != "FeatureCollection" or not isinstance(features, list) or len(features) != 1
        or type(data["numberReturned"]) is not int or data["numberReturned"] != 1
        or data.get("numberMatched", 1) != 1 or any(link["rel"] == "next" for link in data.get("links", []))
    ):
        raise ValueError("Expected a single USGS series")
    feature = features[0]
    properties = feature["properties"]
    geometry = feature["geometry"]
    if (
        feature["type"] != "Feature" or geometry["type"] != "Point"
        or geometry["coordinates"] != COORDINATES
        or any(properties[key] != expected for key, expected in SERIES.items())
        or properties["approval_status"] not in ("Approved", "Provisional")
    ):
        raise ValueError("Unexpected USGS station, series or qualification")
    stamp = properties["time"]
    if not UTC_STAMP.fullmatch(stamp):
        raise ValueError("Expected an observation timestamp in UTC with seconds")
    observed = datetime.fromisoformat(stamp)
    raw_value = properties["value"]
    if type(raw_value) not in (str, float, int) or isinstance(raw_value, str) and "_" in raw_value:
        raise ValueError("Invalid USGS turbidity value")
    value = float(raw_value)
    if not math.isfinite(value) or value < 0 or observed > checked:
        raise ValueError("Invalid or future USGS observation")
    return {
        "status": "available", "observed_at_utc": observed.isoformat(),
        "checked_at_utc": checked.isoformat(), "age_seconds": int((checked - observed).total_seconds()),
        "value_fnu": value, "approval_status": properties["approval_status"],
        "source_sha256": sha256(body).hexdigest(),
    }


class UsgsGauge:
    """Share successful and failed publisher checks across clients in this process."""

    _lock = Lock()
    _retry_at = 0.0
    _result: dict = {}

    @classmethod
    def latest(cls) -> dict:
        with cls._lock:
            if not cls._result or monotonic() >= cls._retry_at:
                checked = _now_utc()
                try:
                    cls._result = decode_observation(fetch_latest(), checked)
                except (httpx.HTTPError, KeyError, TypeError, ValueError, OverflowError, RecursionError):
                    cls._result = {"status": "unavailable", "checked_at_utc": checked.isoformat()}
                cls._retry_at = monotonic() + REFRESH_SECONDS
            result = cls._result.copy()
            if result["status"] == "available":
                age = (_now_utc() - datetime.fromisoformat(result["observed_at_utc"])).total_seconds()
                if age < 0:
                    cls._result = {"status": "unavailable", "checked_at_utc": result["checked_at_utc"]}
                    return cls._result.copy()
                result["age_seconds"] = int(age)
            return result
