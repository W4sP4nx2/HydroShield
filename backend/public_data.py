"""Two fixed public readings for the plugin page: a flood forecast from Open-Meteo and a turbidity count from the US Water
Quality Portal. Outside context only: a reading never decides a case, sets or clears a hold, or feeds a decision.

Every request is fixed here. Nothing from a case, a person or the browser is sent. Only these two addresses are called,
with no redirects, no proxy, 9 seconds and 512 KB at most, and only one number comes back.
Flood data: Open-Meteo, CC BY 4.0. Its free API is for non-commercial use. Samples: Water Quality Portal (USGS, EPA, NWQMC).
"""

from __future__ import annotations

import json
import math
import re
from datetime import date
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import Field

from backend.agents.contracts import Contract

FLOOD = "https://flood-api.open-meteo.com/v1/flood"
SAMPLES = "https://www.waterqualitydata.us/data/Result/search"
HOSTS = frozenset(urlsplit(url).hostname for url in (FLOOD, SAMPLES))
CALL_SECONDS, MAX_BYTES = 9, 512 * 1024
# The centre of the Blumenau flood case (configs/blumenau_october_2023_alignment.json). The demo's FLOOD-01 river is synthetic.
FLOOD_QUERY = {
    "latitude": -26.925,
    "longitude": -49.065,
    "daily": "river_discharge",
    "forecast_days": 1,
}
# One fixed example: turbidity results in Maryland in January 2025. Only the count header is read.
SAMPLE_QUERY = {
    "characteristicName": "Turbidity",
    "statecode": "US:24",
    "startDateLo": "01-01-2025",
    "startDateHi": "01-31-2025",
    "mimeType": "csv",
}
DAY = re.compile(r"\d{4}-\d\d-\d\d")


class SourceUnavailable(RuntimeError):
    """A reason that is safe to show. The source's own text is never passed on."""


class Day(Contract):
    date: str = Field(pattern=r"^\d{4}-\d\d-\d\d$")
    river_discharge: float = Field(ge=0, lt=1e9)


class Discharge(Contract):
    label: Literal["EXTERNAL_CONTEXT"] = "EXTERNAL_CONTEXT"
    units: dict[Literal["river_discharge"], Literal["m³/s"]]
    days: list[Day] = Field(min_length=1, max_length=1)


class Results(Contract):
    label: Literal["EXTERNAL_CONTEXT"] = "EXTERNAL_CONTEXT"
    characteristic: Literal["Turbidity"]
    count: int = Field(ge=0, lt=10**9)


class PublicData:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport

    def _fetch(self, method: str, url: str, query: dict) -> tuple[httpx.Headers, bytes]:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in HOSTS:
            raise SourceUnavailable("This address is not allowed.")
        deadline = monotonic() + CALL_SECONDS
        try:
            with (
                httpx.Client(
                    transport=self._transport,
                    timeout=CALL_SECONDS,
                    follow_redirects=False,
                    trust_env=False,
                    headers={"Accept-Encoding": "identity"},
                ) as client,
                client.stream(method, url, params=query) as reply,
            ):
                if reply.status_code != 200:  # A redirect is refused here too.
                    raise SourceUnavailable("The data source did not answer.")
                body = bytearray()
                for chunk in reply.iter_bytes():
                    if monotonic() > deadline or len(body) + len(chunk) > MAX_BYTES:
                        raise SourceUnavailable(
                            "The data source sent too much or took too long."
                        )
                    body.extend(chunk)
                return reply.headers, bytes(body)
        except httpx.HTTPError:
            raise SourceUnavailable("The data source did not answer.") from None

    def discharge(self) -> Discharge:
        _, body = self._fetch("GET", FLOOD, FLOOD_QUERY)
        try:
            data = json.loads(body)
            daily, units = data["daily"], data["daily_units"]
            (day,), (value,) = daily["time"], daily["river_discharge"]
        except (ValueError, KeyError, TypeError):
            raise SourceUnavailable(
                "Open-Meteo sent an answer that could not be read."
            ) from None
        if (
            units.get("river_discharge") != "m³/s"
            or type(value) not in (int, float)
            or not math.isfinite(value)
            or not 0 <= value < 1e9
            or not isinstance(day, str)
            or not DAY.fullmatch(day)
        ):
            raise SourceUnavailable("Open-Meteo sent an answer that could not be read.")
        return Discharge(
            units={"river_discharge": "m³/s"},
            days=[
                Day(
                    date=date.fromisoformat(day).isoformat(),
                    river_discharge=float(value),
                )
            ],
        )

    def turbidity(self) -> Results:
        headers, _ = self._fetch("HEAD", SAMPLES, SAMPLE_QUERY)
        count = headers.get("total-result-count", "")
        if not re.fullmatch(r"\d{1,9}", count):
            raise SourceUnavailable(
                "The Water Quality Portal sent an answer that could not be read."
            )
        return Results(characteristic="Turbidity", count=int(count))
