"""Reproduce public indicator values from two independent, frozen archives."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

from hydroshield.public_indicator_sources import FLOOD_RECEIPT, NASA_RECEIPT, _read_pinned_receipt


def _local_file(root: Path, name: str) -> Path:
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Replay input must stay inside its source archive: {name}")
    return path


def _inventory(root: Path, expected_sha256: str) -> dict:
    raw = _local_file(root, "inputs.json").read_bytes()
    if sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("Replay inventory differs from the pinned evidence")
    return json.loads(raw)


def _archive(data_root: Path, pin: tuple[str, str]) -> tuple[Path, dict]:
    data_root = data_root.resolve(strict=True)
    root = (data_root / pin[0]).parent.resolve(strict=True)
    if not root.is_relative_to(data_root):
        raise ValueError("Replay archive must stay inside the data root")
    expected, _ = _read_pinned_receipt(data_root, pin)
    return root, expected


def _require_parity(result: dict, expected: dict) -> None:
    # Bind the entire replay, including eligibility, clocks and confusion counts.
    if json.dumps(result, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True):
        raise ValueError("Native replay differs from the pinned public indicator evidence")


def replay_rainfall(data_root: Path) -> dict:
    """Recompute the local-day total, municipal stage and extent hold offline."""
    from hydroshield.evaluation.blumenau_event_alignment import replay

    root, expected = _archive(data_root, NASA_RECEIPT)
    inventory = _inventory(root, expected["input_inventory_sha256"])
    for name in inventory:
        _local_file(root, name)
    result = replay(root)
    _require_parity(result, expected)
    rainfall = result["imerg"]

    # The event replay validates each sample against the NASA catalogue. Recheck
    # the saved bytes before exposing those same samples as a chart series.
    name = "october-imerg-native-cell.json"
    raw = _local_file(root, name).read_bytes()
    if sha256(raw).hexdigest() != inventory[name]:
        raise ValueError("IMERG observations changed during replay")
    samples = [
        sample
        for batch in json.loads(raw)["sample_responses"]
        for sample in batch["samples"]
    ]
    samples.sort(key=lambda sample: sample["attributes"]["stdtime"])
    return {
        "parity": True,
        "receipt_sha256": NASA_RECEIPT[1],
        "inputs_sha256": result["input_inventory_sha256"],
        "evaluator_sha256": result["evaluator_sha256"],
        "local_day": result["local_registered_day"],
        "window_utc": rainfall["window_utc"],
        "accumulation_mm": rainfall["accumulation_mm"],
        "valid_intervals": rainfall["valid_intervals"],
        "expected_intervals": rainfall["expected_intervals"],
        "municipal_stage_m": result["municipal_stage_m"],
        "extent_status": result["extent_validation_status"],
        "half_hour_rates_mm_h": [float(sample["value"]) for sample in samples],
    }


def _flood_scores(group: dict) -> dict:
    return {
        "tiles": group["tiles"],
        "scored_pixels": group["scored_pixels"],
        "expected_pixels": group["expected_pixels"],
        "iou": {
            method: metrics["water_iou"]
            for method, metrics in group["metrics"]["flooded_water"].items()
        },
    }


def replay_flood(data_root: Path) -> dict:
    """Score fixed radar rules on the pinned GEOID-Flood held-out activations."""
    from hydroshield.evaluation.geoid_flood_reference import evaluate

    root, expected = _archive(data_root, FLOOD_RECEIPT)
    inventory = _inventory(root, expected["staged_inputs_sha256"])
    for name in inventory["publisher_metadata_sha256"]:
        _local_file(root, Path(name).name)
    for tile in inventory["tiles"].values():
        for asset in tile["assets"].values():
            _local_file(root, f"rasters/{asset['path']}")
    result = evaluate(root)
    _require_parity(result, expected)

    metadata = {
        tile["event_id"]: {"date": tile["event_time"][:10], "countries": tile["countries"]}
        for tile in result["by_tile"].values()
    }
    events = [
        {"event_id": event, **metadata[event], **_flood_scores(group)}
        for event, group in result["by_event"].items()
    ]
    pooled = _flood_scores(result["pooled"])
    pooled["pooled_iou"] = pooled.pop("iou")
    return {
        "parity": True,
        "receipt_sha256": FLOOD_RECEIPT[1],
        "inputs_sha256": result["staged_inputs_sha256"],
        "evaluator_sha256": result["evaluator_sha256"],
        **pooled,
        "event_mean_iou": {
            method: metrics["mean_iou"]
            for method, metrics in result["event_macro_iou"]["flooded_water"].items()
        },
        "events": sorted(events, key=lambda event: (event["date"], event["event_id"])),
    }
