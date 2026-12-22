"""What the tool router can offer the Hydro team beside the local files: the record log, public data and a paper search.

Code decides which of these a question may use. The planner then picks among them, and never sees one that is not offered. Each tool
returns sections in the same form as the search index. Only Hydro uses them: they never reach a review, a rule or a hold.

- records: this visitor's own decisions and notes, from the record log. This is the long-term memory.
- gauges: two fixed public requests. Nothing that a person typed is sent.
- papers: an arXiv search. It sends a few search words to arXiv, so it is off until HYDROSHIELD_OUTSIDE_SEARCH=1.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from threading import Lock
from time import monotonic

from backend.public_data import PublicData, SourceUnavailable
from backend.research_arxiv import NOTICE, Arxiv, ArxivUnavailable
from backend.usgs_gauge import UsgsGauge
from hydroshield.roles import ROLES, Permission, RoleId

from .citations import CASE
from .knowledge import Knowledge
from .memory import CaseMemory
from .store import RecordLog

Tool = Callable[[str], list[dict]]
ASKS_FOR = {
    "records": re.compile(r"\b(earlier|previous(ly)?|past|last|recorded) (decisions?|reviews?|cases?|notes?|time)\b|\b(was|were|been|who|we) (approved|rejected|decided)\b|\bdecision history\b", re.I),
    "gauges": re.compile(r"\b(usgs|open-meteo|hackberry|blumenau)\b|\b(live|latest|current|real|public) (public )?(gauge|turbidity|river discharge|station|sensor data)\b", re.I),
    "papers": re.compile(r"\b(papers?|arxiv|publications?|literature|scientific (research|studies|study))\b", re.I),
}
LABELS = {
    "Record log": "Your earlier decisions on synthetic cases",
    "USGS Water Data": "Outside reading, not evidence about any case",
    "Open-Meteo": "Outside reading, not evidence about any case",
    "arXiv": "Outside research, may not be peer reviewed",
}
KEEP_SECONDS = 1800


class PublicReadings:
    """The two fixed public readings, each asked for at most once in half an hour by this process."""

    def __init__(self, data: PublicData | None = None, gauge: Callable[[], dict] | None = None) -> None:
        self._data, self._gauge = data or PublicData(), gauge or (lambda: UsgsGauge.latest())
        self._lock, self._until, self._flow = Lock(), 0.0, None

    def _discharge(self) -> dict | None:
        with self._lock:
            if monotonic() >= self._until:
                try:
                    self._flow = self._data.discharge().model_dump()["days"][0]
                except SourceUnavailable:
                    self._flow = None
                self._until = monotonic() + KEEP_SECONDS
            return self._flow

    def __call__(self, query: str) -> list[dict]:
        found = []
        reading = self._gauge()
        if reading["status"] == "available":
            found.append({"source": "USGS Water Data", "heading": "USGS gauge at Hackberry Bay, Louisiana", "text": (
                f"Turbidity was {reading['value_fnu']:g} FNU at {reading['observed_at_utc'][:16].replace('T', ' ')} UTC. "
                f"The reading is {reading['approval_status'].lower()}. It is a real public gauge, not a HydroShield case. FNU and NTU are not the same scale.")})
        if day := self._discharge():
            found.append({"source": "Open-Meteo", "heading": "Open-Meteo river discharge forecast near Blumenau, Brazil", "text": (
                f"The model forecast for {day['date']} is {day['river_discharge']:g} m³/s. It is a forecast, not a measurement or a flood warning, "
                "and not a HydroShield case. Data: Open-Meteo, CC BY 4.0.")})
        return found


def _records(store: RecordLog, scope: str, library: Knowledge) -> Tool:
    def search(query: str) -> list[dict]:
        named = list(dict.fromkeys(CASE.findall(query.upper())))
        if not named:
            rows = [json.loads(row.body)["case_id"] for row in store.rows("receipt", scope)]
            named = list(dict.fromkeys(rows[::-1]))
        memory = CaseMemory(store, library, scope)
        found = []
        for case_id in named[:3]:
            lines = memory.recall({"case_id": case_id, "limit": 3})[0] if re.fullmatch(r"[A-Z]{2,8}-\d\d", case_id) else []
            if lines:
                found.append({"source": "Record log", "heading": f"Earlier decisions on {case_id}", "text": " ".join(lines)})
        return found
    return search


def _papers(arxiv: Arxiv) -> Tool:
    def search(query: str) -> list[dict]:
        try:
            papers = arxiv.search(query, 3)["papers"]
        except ArxivUnavailable:
            return []
        return [{"source": "arXiv", "heading": f"{item['title'][:300]} ({item['published'][:4]})", "text": (
            f"Paper by {', '.join(item['authors'][:3]) or 'unnamed authors'}, published {item['published']}. {item['link']} {NOTICE}")} for item in papers]
    return search


class Tools:
    """The tool router's list. `offered` says which outside tools one question may use."""

    def __init__(self, store: RecordLog, library: Knowledge, readings: Tool | None = None, arxiv: Arxiv | None = None) -> None:
        self._store, self._library, self._readings, self._arxiv = store, library, readings or PublicReadings(), arxiv or Arxiv()

    def offered(self, question: str, scope: str, role: RoleId) -> dict[str, Tool]:
        wanted = {name for name, pattern in ASKS_FOR.items() if pattern.search(question)}
        found: dict[str, Tool] = {}
        if "records" in wanted and Permission.MCP in ROLES[role].may:  # The same right as reading records from another AI app.
            found["records"] = _records(self._store, scope, self._library)
        if "gauges" in wanted:
            found["gauges"] = self._readings
        if "papers" in wanted and os.getenv("HYDROSHIELD_OUTSIDE_SEARCH") == "1":
            found["papers"] = _papers(self._arxiv)
        return found
