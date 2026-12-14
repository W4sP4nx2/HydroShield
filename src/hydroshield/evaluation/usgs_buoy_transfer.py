"""Replay frozen Queensland turbidity models on approved USGS estuary observations."""

from __future__ import annotations

import argparse
import csv
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import io
import json
from math import isfinite, log1p
from pathlib import Path

import numpy as np

from hydroshield.cli.replay_intake import write_receipt
from hydroshield.cli.replay_public_onnx import independent_origins, load_model, score
from hydroshield.evaluation.buoy_windows import HORIZONS
from hydroshield.pipelines.train_buoy_lora import _performance
from hydroshield.public_indicator_receipt import read_public_indicators


ARCHIVE = Path("data/raw/usgs-07380260-2024")
MANIFEST_SHA256 = "2fabfe9b7805813300e9a5716bd759c5d3b741bd0f9795db2ff0d8c5f4352751"
ANNUAL_DIGESTS = {
    2023: "5461a3112d23243666250aa780487a32a668b1a79330ceabbbefef0b0c5c9574",
    2024: MANIFEST_SHA256,
    2025: "c6ef40ddcee7ee642cbe16e1b6eb2fbe8913573a9096487b81e5972386023d23",
}
SERIES = {
    "monitoring_location_id": "USGS-07380260",
    "time_series_id": "f086cf8dd4fd4aeca0f2aa94ddda7ce8",
    "statistic_id": "00011",
    "parameter_code": "63680",
    "unit_of_measure": "_FNU",
    "approval_status": "Approved",
}
STEP = timedelta(minutes=30)
FIRST = datetime(2024, 1, 1, 0, 15, tzinfo=UTC)
STOP = datetime(2025, 1, 1, tzinfo=UTC)
SLOTS = (STOP - FIRST + timedelta(minutes=15)) // STEP


def _pinned(root: Path, name: str, digest: str) -> bytes:
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("USGS inputs must stay inside the data workspace")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"USGS snapshot digest mismatch for {name}")
    return raw


def _measurements(files: dict[str, bytes], coordinates: list[float], *, year: int = 2024) -> tuple[dict, set]:
    first = FIRST.replace(year=year, minute=0 if year == 2023 else 15)
    stop = STOP.replace(year=year + 1)
    readings = {}
    revised = set()
    for quarter in range(1, 5):
        data = files[f"{year}-Q{quarter}.csv"]
        for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline="")):
            if (
                any(row[key] != expected for key, expected in SERIES.items())
                or [float(row["x"]), float(row["y"])] != coordinates
                or row["qualifier"] not in ("", "['REVISED']")
            ):
                raise ValueError("Unexpected USGS station, units, series or qualification")
            stamp = datetime.fromisoformat(row["time"])
            value = float(row["value"])
            # The pinned 2023 archive shifts phase once after a 33-day gap.
            grid = first
            if year == 2023 and stamp.utcoffset() == timedelta(0):
                if stamp > datetime(2023, 8, 6, tzinfo=UTC):
                    if stamp < datetime(2023, 9, 8, 14, 45, tzinfo=UTC):
                        raise ValueError("Unexpected observation within the USGS phase change")
                    grid = first + timedelta(minutes=15)
            if (
                stamp.utcoffset() != timedelta(0) or not first <= stamp < stop
                or (stamp - grid) % STEP or (stamp.month - 1) // 3 + 1 != quarter
                or stamp in readings or not isfinite(value) or value < 0
            ):
                raise ValueError("Expected one valid USGS reading per observed UTC half-hour")
            readings[stamp] = value
            if row["qualifier"]:
                revised.add(stamp)
    return readings, revised


def _source(data_root: Path) -> tuple[dict, set, dict]:
    return year_source(data_root, 2024)


def year_source(data_root: Path, year: int) -> tuple[dict, set, dict]:
    if year not in ANNUAL_DIGESTS:
        raise ValueError("Unregistered USGS year")
    slots = (datetime(year + 1, 1, 1) - datetime(year, 1, 1)) // STEP
    root = data_root.resolve(strict=True)
    archive = ARCHIVE.with_name(f"usgs-07380260-{year}")
    digest = ANNUAL_DIGESTS[year]
    manifest = json.loads(_pinned(root, str(archive / "sources.json"), digest))
    if manifest["window_utc"] != [f"{year}-01-01T00:00:00Z", f"{year + 1}-01-01T00:00:00Z"]:
        raise ValueError("Unexpected USGS observation year")
    files = {
        item["name"]: _pinned(root, str(archive / item["name"]), item["sha256"])
        for item in manifest["files"]
    }
    site = json.loads(files["site.json"])
    location = site["properties"]
    if location["id"] != SERIES["monitoring_location_id"] or location["agency_code"] != "USGS":
        raise ValueError("USGS station metadata differs from the selected series")
    if site["geometry"]["coordinates"] != [-89.597, 29.3045277777778]:
        raise ValueError("USGS station coordinates changed")
    readings, revised = _measurements(files, site["geometry"]["coordinates"], year=year)
    if len(readings) != json.loads(files["counts.json"])["numberMatched"]:
        raise ValueError("USGS observations differ from the annual approved count")
    times = sorted(readings)
    gaps = [(after - before) // STEP - 1 for before, after in zip(times, times[1:]) if after - before > STEP]
    return readings, revised, {
        "source": manifest["source"], "station": location["monitoring_location_name"],
        "site_type": location["site_type"], "url": manifest["citation_url"],
        "manifest_sha256": digest, "series": SERIES, "window_utc": manifest["window_utc"],
        "first_utc": times[0].isoformat(), "last_utc": times[-1].isoformat(),
        "slot_minutes": 30, "scheduled": slots, "approved": len(readings),
        "approved_revised": len(revised), "approved_unqualified": len(readings) - len(revised),
        "missing_slots": slots - len(readings), "internal_gap_runs": len(gaps),
        "longest_internal_gap_slots": max(gaps, default=0),
    }


def _windows(readings: dict, revised: set, cutoff: float) -> tuple[dict, int]:
    tasks = {minutes: {"forward": []} for minutes in HORIZONS}
    histories = 0
    for stamp in sorted(readings):
        history = [stamp - n * STEP for n in range(5)]
        if any(t not in readings for t in history):
            continue
        histories += 1
        current = log1p(readings[stamp])
        features = [current, current - log1p(readings[history[1]]), current - log1p(readings[history[4]])]
        for minutes in HORIZONS:
            endpoint = stamp + timedelta(minutes=minutes)
            if endpoint not in readings:
                continue
            tasks[minutes]["forward"].append({
                "id": stamp.isoformat(), "values": features,
                "current_fnu": readings[stamp], "target": readings[endpoint] > cutoff,
                "unqualified": endpoint not in revised and revised.isdisjoint(history),
            })
    return tasks, histories


def _compare(labels: np.ndarray, scores: np.ndarray, current: np.ndarray, proxy: dict) -> dict:
    if not labels.any() or labels.all():
        raise ValueError("USGS ranking requires positive and negative endpoints")
    high = current > proxy["audit"]["cutoff_fnu"]
    return {
        "samples": len(labels), "positive_endpoints": int(labels.sum()),
        "constant_score_ap": float(labels.mean()),
        "lora": _performance(labels, scores, scores >= proxy["score_threshold"], high),
        "persistence": _performance(labels, current, high, high),
    }


def evaluate(data_root: Path, run: Path) -> dict:
    packet = read_public_indicators(run / "indicators.json")
    if packet["schema_version"] != 2:
        raise ValueError("USGS transfer needs the frozen Queensland forecast graphs")
    proxy = packet["buoy_transfer"]
    cutoff = proxy["audit"]["cutoff_fnu"]
    readings, revised, source = _source(data_root)
    tasks, histories = _windows(readings, revised, cutoff)
    disjoint = set(independent_origins(tasks))
    forecasts = {}
    for minutes, task in tasks.items():
        model = proxy["forecasts_minutes"][str(minutes)]
        session = load_model(run, f"buoy-{minutes}m", model)
        rows = task["forward"]
        scores = np.array([score(session, row["values"]) for row in rows])
        labels = np.array([row["target"] for row in rows])
        current = np.array([row["current_fnu"] for row in rows])
        separate = np.array([row["id"] in disjoint for row in rows])
        unqualified = np.array([row["unqualified"] for row in rows])
        possible = SLOTS - 4 - minutes // 30
        forecasts[str(minutes)] = {
            "onnx_sha256": model["onnx"]["sha256"],
            "possible_windows": possible, "coverage": len(rows) / possible,
            "all_approved": _compare(labels, scores, current, proxy),
            "excluding_revisions": _compare(labels[unqualified], scores[unqualified], current[unqualified], proxy),
            "disjoint_windows": _compare(labels[separate], scores[separate], current[separate], proxy),
        }
    return {
        "schema_version": 1, "scope": "Retrospective external-site transfer diagnostic",
        "status": "RESEARCH_ONLY", "deployment_authorized": False,
        "study_sha256": packet["evidence_sha256"], "source": source,
        "cutoff_fnu": cutoff, "score_threshold": proxy["score_threshold"],
        "target": proxy["target"], "features": proxy["feature_order"],
        "history": "Five consecutive approved half-hours through the forecast origin. Each horizon needs its own observed endpoint.",
        "full_history": histories, "forecasts_minutes": forecasts,
        "sensitivity": "Exclude revised samples throughout each history and at its own endpoint.",
        "disjoint_selection": "First common origin, then require each history to start after the prior two-hour endpoint.",
        "limits": [
            "The Queensland training site and clock are unconfirmed. Louisiana instrument, cadence and turbidity distributions can differ.",
            "The fixed cutoff comes from Queensland training data. The outcome is a sensor reading at one endpoint.",
            "USGS records were updated after 2024. Original reporting delays and availability at acquisition are unverified.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run = args.data_root / "models/public-indicator-study-v1"
    write_receipt(args.output, evaluate(args.data_root, run))
    print(args.output)


if __name__ == "__main__":
    main()
