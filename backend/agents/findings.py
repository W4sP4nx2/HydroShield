"""What the fixed rule read and concluded, in a form a person can check: each reading, one line, and the passage behind the rule."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from hashlib import sha256

from backend import signal_cases
from backend.intake_rehearsal import INTAKE_LIMIT, STATION

from .contracts import checked
from .duty_contracts import Findings
from .knowledge import INDEX

TITLE = "HydroShield water scenarios > "
SIGNAL = "Flood and water contamination: what does a signal mean?"
TURBIDITY = "Turbidity policy: what is the intake rule?"
SENSOR = "Sensor policy: when is a reading too old?"
SCENES = "SAT-01 and SAT-02: why are satellite scenes on hold?"


@lru_cache(maxsize=1)
def _library() -> dict[str, str]:
    return {item["heading"].removeprefix(TITLE): item["text"] for item in json.loads(INDEX.read_text(encoding="utf-8"))["passages"]}


def passage(heading: str, digest: str | None = None) -> str | None:
    """The text of a scenario passage, or None when it is gone or is no longer the one that the run used."""
    text = _library().get(heading.removeprefix(TITLE))
    return text if text and digest in (None, sha256(text.encode()).hexdigest()) else None


def _signal(case_id: str) -> tuple[list[dict], bool, str, str]:
    signal = signal_cases.SIGNALS[case_id]
    river, met = case_id == "FLOOD-01", signal_cases.is_met(signal)
    rows = [{"id": f"R{number}", "measure": "River level" if river else "Free chlorine", "place": signal.place, "at": f"{signal.at[:10]}T{at}:00Z",
             "value": value, "unit": "m" if river else "mg/L", "quality": "VALID"} for number, (at, value) in enumerate(signal.readings, 1)]
    if not met:
        return rows, met, "Hold set: the rule is not met.", SIGNAL
    if river:
        past = [row["id"] for row in rows if row["value"] >= signal_cases.RIVER_BAND]
        return rows, met, f"Hold set: {', '.join(past)} above the {signal_cases.RIVER_BAND:.2f} m limit.", SIGNAL
    past = [row["id"] for row in rows if row["value"] < signal_cases.CHLORINE_BAND]
    return rows, met, f"Hold set: {', '.join(past)} below the {signal_cases.CHLORINE_BAND:.2f} mg/L limit.", SIGNAL


def _scene(facts: dict[str, str]) -> tuple[list[dict], bool, str, str]:
    taken = re.search(r"taken (\d{4}-\d\d-\d\d)", facts.get("S1", ""))
    rows = []
    for name, measure in (("M1", "Water in the image, AI model"), ("M2", "Water in the image, water index")):
        if not (share := re.search(r"([\d.]+)% of the image", facts.get(name, ""))):
            continue
        rows.append({"id": name, "measure": measure, "place": "Satellite scene, USA", "at": taken[1] if taken else "2019-05-22",
                     "value": float(share[1]), "unit": "%", "quality": "RESEARCH_ONLY"})
    return rows, False, "Hold set: no satellite method is approved.", SCENES


def _intake(case: dict) -> tuple[list[dict], bool, str, str]:
    found = {row["observed_at_utc"]: row for row in case["records"]}
    rows = []
    for number, at in enumerate(case["expected_times"], 1):
        row = found.get(at)
        quality = "MISSING" if row is None else "FAILED_CHECK" if at in case["missing_times"] else "VALID"
        rows.append({"id": f"R{number}", "measure": "Turbidity", "place": STATION, "at": at, "value": None if row is None else float(row["value"]),
                     "unit": "NTU", "quality": quality})
    if case["state"] == "QUALIFIED":
        return rows, True, f"Rule met, no hold: {', '.join(row['id'] for row in rows)} above the {INTAKE_LIMIT:g} NTU limit.", TURBIDITY
    bad = [row["id"] for row in rows if row["quality"] != "VALID"]
    if bad:
        return rows, False, f"Hold set: no usable reading for {', '.join(bad)}.", SENSOR
    return rows, False, "Hold set: the rule is not met.", TURBIDITY


def findings(case_id: str, packet: dict, cases: dict[str, dict]) -> dict:
    rows, met, outcome, heading = (_scene(packet["facts"]) if case_id.startswith("SAT-") else _signal(case_id) if case_id in signal_cases.SIGNALS
                                   else _intake(cases[case_id]))
    return checked(Findings, {"readings": rows, "met": met, "outcome": outcome, "passage": heading,
                              "passage_sha256": sha256(_library()[heading].encode()).hexdigest()})
