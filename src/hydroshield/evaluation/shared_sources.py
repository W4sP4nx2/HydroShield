"""Load the explicitly approved public readings and rescore both frozen ONNX graphs."""

import csv
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import io
import json
from math import isfinite

from hydroshield.cli.rise_study import FROZEN_SHA256
from hydroshield.cli.station_packet import TRACE
from hydroshield.evaluation.rise_replay import STEP, origins
from hydroshield.pipelines.train_rise_lora import predictions, read_frozen

PLAN = "486ad16c5aa15871fa31092f80d0260cf174a6b8d6ee990d237da08a9bab9ff6"
INVENTORY = "58dc9f260061d55a66c4c7171f0fb88750b5983ca24487d862ad37ce5e7b6b49"
NEXT_START = datetime(2026, 1, 1, tzinfo=UTC)
NEXT_END = datetime(2026, 10, 1, tzinfo=UTC)
SPECS = {
    "target": (
        "USGS-073802512",
        "63680",
        "ff35c1e5697d45f8bcb183b0689a81ee",
        "_FNU",
        -90.04119470791454,
        29.398580280129266,
        30,
    ),
    "level": (
        "USGS-07380330",
        "00065",
        "fba4567d8d8342138c867c78c5141ff8",
        "ft",
        -90.16555555555556,
        29.56577777777778,
        15,
    ),
    "flow": (
        "USGS-295501090190400",
        "00060",
        "f62e5a1f218943b6a2f40ced791fe6c4",
        "ft^3/s",
        -90.31777777777778,
        29.916944444444447,
        15,
    ),
}


def checked(path, digest, limit=2_000_000):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or redirected source: {path.name}")
    with path.open("rb") as stream:
        body = stream.read(limit + 1)
    if len(body) > limit or sha256(body).hexdigest() != digest:
        raise ValueError(f"Source digest mismatch: {path.name}")
    return body


def parse_series(label, files):
    station, parameter, series, unit, x, y, minutes = SPECS[label]
    expected = dict(
        monitoring_location_id=station,
        parameter_code=parameter,
        time_series_id=series,
        unit_of_measure=unit,
        statistic_id="00011",
        approval_status="Approved",
        qualifier="",
    )
    count = json.loads(files[label + "-hits.json"])["numberMatched"]
    readings = {}
    for q in (1, 2, 3):
        body = files[f"{label}-2026-Q{q}.csv"].decode("utf-8-sig")
        for r in csv.DictReader(io.StringIO(body)):
            if any(r.get(k) != v for k, v in expected.items()) or (float(r["x"]), float(r["y"])) != (x, y):
                raise ValueError("Unexpected site, series, quality, coordinates or units")
            t = datetime.fromisoformat(r["time"])
            value = float(r["value"])
            if (
                t.tzinfo != UTC
                or not NEXT_START <= t < NEXT_END
                or (t - NEXT_START) % timedelta(minutes=minutes)
                or (t.month - 1) // 3 + 1 != q
                or t in readings
                or not isfinite(value)
                or (label == "target" and value < 0)
            ):
                raise ValueError("Duplicate, off-grid or invalid public series row")
            readings[t] = value
    if type(count) is not int or len(readings) != count:
        raise ValueError("Publisher count does not reconcile with approved rows")
    return readings


def later_data(data_root):
    root = data_root.resolve(strict=True)
    folder = (root / "data/raw/hackberry-2026-q1-q3").resolve(strict=True)
    if not folder.is_relative_to(root):
        raise ValueError("Archive outside controlled data root")
    inventory = json.loads(checked(folder / "sources.json", INVENTORY))
    files = {}
    for item in inventory["files"]:
        k = item["name"]
        raw = checked(folder / k, item["sha256"])
        if len(raw) != item["bytes"]:
            raise ValueError("Incomplete publisher response")
        files[k] = raw
    series = {label: parse_series(label, files) for label in SPECS}
    if len(files) != 12 or series["level"]:
        raise ValueError("Re-evaluate the upstream protocol for a new archive")
    return series


def inputs(project, data_root):
    checked(project / "docs/SHARED-REVIEW-PROTOCOL.md", PLAN)
    source = project / "outputs/Station-replay/HydroShield-station-replay.json"
    recorded = json.loads(checked(source, TRACE))["stations"]
    for site in recorded:
        start = datetime.fromisoformat(site["start"])
        data = {start + i * STEP: r[0] for i, r in enumerate(site["rows"]) if r[0] is not None}
        name = "hackberry" if site["id"] == SPECS["target"][0] else "empire"
        yield name + "_2025", site["station"], start, 17520, data, site, {}
    series = later_data(data_root)
    yield (
        "hackberry_2026",
        "Hackberry Bay",
        NEXT_START,
        (NEXT_END - NEXT_START) // STEP,
        series["target"],
        None,
        series,
    )


def score_grid(data_root, cohort, data, start, length, original):
    run = data_root / "models/usgs-rise-study-v1"
    frozen = read_frozen(run, FROZEN_SHA256)
    models = frozen["models"]
    if frozen["cutoff_fnu"] != 60.3 or models["30"]["triggers"]["current"] != models["120"]["triggers"]["current"]:
        raise ValueError("Study decision changed")
    for h, m in models.items():
        for part in ("adapter", "base"):
            checked(run / f"rise-{h}m-{part}.safetensors", m[part]["sha256"])
    queue = origins(data, 60.3)
    if not queue:
        raise ValueError("No eligible origins")
    parity, scores = {}, {}
    for h, spec in models.items():
        values, parity[h] = predictions(run, spec, queue, int(h))
        for method in ("lora", "logistic"):
            scores[f"{method}_{h}"] = {q.at: float(v) for q, v in zip(queue, values[method], strict=True)}
    rows = []
    for i in range(length):
        at = start + i * STEP
        reading = data.get(at)
        row = {
            "cohort": cohort,
            "at_utc": at.isoformat(),
            "fnu": reading,
            **{k: v.get(at) for k, v in scores.items()},
        }
        if original and i < len(original["rows"]):
            if [reading, row["lora_30"], row["lora_120"]] != original["rows"][i][:3]:
                raise ValueError("Unexpected 2025 replay drift")
        rows.append(row)
    if sum(r["fnu"] is not None for r in rows) != len(data):
        raise ValueError("Measurements outside study grid")
    thresholds = {k: m["triggers"] for k, m in models.items()}
    return queue, rows, thresholds, parity
