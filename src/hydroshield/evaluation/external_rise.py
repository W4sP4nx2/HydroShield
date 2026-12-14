"""Evaluate the unchanged Empire models and daily policy at Hackberry Bay."""

import csv
from datetime import datetime, timedelta
from hashlib import sha256
import io
import json
from math import isfinite
from pathlib import Path

from hydroshield.cli.rise_study import FROZEN_SHA256, _simulate
from hydroshield.evaluation.rise_replay import START, STOP, STEP
from hydroshield.evaluation.rise_trace import build_trace, check_trace
from hydroshield.evaluation.usgs_buoy_transfer import SERIES, _pinned, year_source
from hydroshield.pipelines.train_rise_lora import read_frozen


STATION = "USGS-073802512"
EXTERNAL = {
    **SERIES, "monitoring_location_id": STATION,
    "time_series_id": "ff35c1e5697d45f8bcb183b0689a81ee",
}
POINT = [-90.04119470791454, 29.398580280129266]
FOLDER = Path("data/raw/usgs-073802512-2025")
SELECTION = "e6559885036696c522b7b24c2cccb22cbd0861d1e27c67b3f5b4cfc007843b7a"
MANIFEST = "8cce38aed517bf3db1a739c2f82a52900f092d744424411b321fc8c0d57114e3"
PROTOCOL = "fa6b9c3f6cdb09fddd5b54649f995ba62d62df897b6cb4533601a94d3e5fbc5b"
PARENT = "cd131adbce74d0a2d2e973c25b2d70433dc65175b9b53294f87916ecff996e51"


def _inventory(folder: Path, name: str, expected: str) -> tuple[dict, dict]:
    manifest = json.loads(_pinned(folder, name, expected))
    files = {}
    for entry in manifest["files"]:
        payload = _pinned(folder, entry["name"], entry["sha256"])
        if len(payload) != entry["bytes"]:
            raise ValueError("USGS file size differs from origin")
        files[entry["name"]] = payload
    return manifest, files


def _rows(raw: bytes):
    return csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))


def _measurements(files: dict) -> tuple[dict, set]:
    data, revised = {}, set()
    for quarter in range(1, 5):
        for row in _rows(files[f"2025-Q{quarter}.csv"]):
            if (
                any(row.get(k) != value for k, value in EXTERNAL.items())
                or [float(row["x"]), float(row["y"])] != POINT
                or row["qualifier"] not in ("", "['REVISED']")
            ):
                raise ValueError("Wrong external station, units, approval status, qualification or series")
            at = datetime.fromisoformat(row["time"])
            fnu = float(row["value"])
            if (
                at.utcoffset() != timedelta(0) or not START <= at < STOP or (at - START) % STEP
                or (at.month - 1) // 3 + 1 != quarter or at in data
                or not isfinite(fnu) or fnu < 0
            ):
                raise ValueError("Invalid or duplicate external reading on the half-hour grid")
            data[at] = fnu
            if row["qualifier"]:
                revised.add(at)
    return data, revised


def load_external(data_root: Path) -> tuple[dict, set, dict]:
    root = data_root.resolve(strict=True)
    folder = (root / FOLDER).resolve(strict=True)
    if not folder.is_relative_to(root):
        raise ValueError("External station inputs must remain inside the data root")
    selection, evidence = _inventory(folder, "selection.json", SELECTION)
    inventory, files = _inventory(folder, "sources.json", MANIFEST)
    site = json.loads(files["site.json"])
    if (
        selection["selected"] != STATION or selection["selected_series_id"] != EXTERNAL["time_series_id"]
        or site["properties"]["id"] != STATION or site["geometry"]["coordinates"] != POINT
        or selection["excluded"] != SERIES["monitoring_location_id"]
    ):
        raise ValueError("The external source differs from the metadata-only selection")
    times = [
        datetime.fromisoformat(row["time"]) for half in (1, 2)
        for row in _rows(evidence[f"selection/{STATION}-H{half}-times.csv"])
    ]
    data, revised = _measurements(files)
    count = json.loads(files["counts.json"])["numberMatched"]
    if sorted(data) != times or count != len(data) or count < 10_000:
        raise ValueError("Coverage changed from the timestamp-only inventory")
    slots = (STOP - START) // STEP
    return data, revised, {
        "station": site["properties"]["monitoring_location_name"], "series": EXTERNAL,
        "url": inventory["citation_url"], "selection_sha256": SELECTION, "manifest_sha256": MANIFEST,
        "first_utc": times[0].isoformat(), "last_utc": times[-1].isoformat(),
        "approved": count, "approved_revised": len(revised), "scheduled": slots,
        "missing_slots": slots - count, "slot_minutes": 30,
        "gap_runs": sum(right - left > STEP for left, right in zip(times, times[1:])),
        "dates_with_readings": len({t.date() for t in times}),
    }


def _timeline(name: str, readings: dict, report: dict, frozen: dict, run: Path) -> dict:
    trace = build_trace(readings, frozen, run)
    check_trace(trace, report["forecasts"])
    source = report["test_source"]
    return {
        "station": name, "id": source["series"]["monitoring_location_id"], "url": source["url"],
        "source_sha256": source["manifest_sha256"], "observations": len(readings), **trace,
    }


def evaluate(data_root: Path, parent: Path) -> tuple[dict, dict]:
    run = data_root / "models/usgs-rise-study-v1"
    frozen = read_frozen(run, FROZEN_SHA256)
    raw = parent.read_bytes()
    if sha256(raw).hexdigest() != PARENT:
        raise ValueError("Expected the original Empire evaluation")
    empire = json.loads(raw)
    prior, _, prior_source = year_source(data_root, 2025)
    if empire["frozen_sha256"] != FROZEN_SHA256 or prior_source != empire["test_source"]:
        raise ValueError("Original station or model mismatch")
    data, revised, source = load_external(data_root)
    results = _simulate(data, frozen, run)
    sensitivity = (
        _simulate({k: v for k, v in data.items() if k not in revised}, frozen, run)
        if revised else "IDENTICAL_NO_REVISIONS"
    )
    report = {
        "schema_version": 1, "test_source": source, "protocol_sha256": PROTOCOL,
        "frozen_sha256": FROZEN_SHA256, "parent_report_sha256": PARENT, "refitted": False,
        "training_station": SERIES["monitoring_location_id"], "status": "RESEARCH_ONLY",
        "deployment_authorized": False, "decision": "REQUEST_INDEPENDENT_REVIEW",
        "cutoff_fnu": frozen["cutoff_fnu"], "policy": frozen["policy"], "target": frozen["target"],
        "first_utc": source["first_utc"], "last_utc": source["last_utc"], "approved": len(data),
        "observed_crossings": results["30"]["observed_crossings"], "forecasts": results,
        "excluding_revisions": sensitivity, "equal_budget": empire["equal_budget"],
        "uncertainty": empire["uncertainty"],
        "limits": [
            "The same regional year was observed at another site. The test station was excluded from fitting.",
            "Use only as retrospective evidence. Actual observation delivery delays and operator outcomes are unknown.",
            "The Empire research cutoff has no local operating authority.",
        ],
    }
    traces = {
        "schema_version": 1, "frozen_sha256": FROZEN_SHA256, "slot_minutes": 30,
        "stations": [
            _timeline("Hackberry Bay", data, report, frozen, run),
            _timeline("Empire Waterway", prior, empire, frozen, run),
        ],
    }
    return report, traces
