from hashlib import sha256
import json

import pytest

from hydroshield.evaluation import public_rain_flood_replay as replay


def write_json(path, data):
    payload = json.dumps(data).encode()
    path.write_bytes(payload)
    return sha256(payload).hexdigest()


def test_rain_series_order_and_replay_inventory_are_bound(tmp_path, monkeypatch):
    from hydroshield.evaluation import blumenau_event_alignment

    name = "october-imerg-native-cell.json"
    observations = {"sample_responses": [{"samples": [
        {"attributes": {"stdtime": 1800000}, "value": "0"},
        {"attributes": {"stdtime": 0}, "value": "3.5"},
    ]}]}
    observation_hash = write_json(tmp_path / name, observations)
    inventory_hash = write_json(tmp_path / "inputs.json", {name: observation_hash})
    result = {
        "schema_version": 1,
        "evaluator_sha256": "a" * 64,
        "input_inventory_sha256": inventory_hash,
        "local_registered_day": "1970-01-01",
        "imerg": {
            "accumulation_mm": 1.75,
            "window_utc": {"start": "1970-01-01T00:00:00Z", "end": "1970-01-01T01:00:00Z"},
            "expected_intervals": 2, "valid_intervals": 2,
        },
        "municipal_stage_m": 2.5,
        "extent_validation_status": "HOLD",
    }
    receipt_hash = write_json(tmp_path / "rain.json", result)
    monkeypatch.setattr(replay, "NASA_RECEIPT", ("rain.json", receipt_hash))
    monkeypatch.setattr(blumenau_event_alignment, "replay", lambda root: result)
    summary = replay.replay_rainfall(tmp_path)
    assert summary["parity"] and summary["extent_status"] == "HOLD"
    assert summary["half_hour_rates_mm_h"] == [3.5, 0]
    assert sum(summary["half_hour_rates_mm_h"]) * 0.5 == summary["accumulation_mm"]
    (tmp_path / name).write_bytes(b"{}")
    with pytest.raises(ValueError, match="observations changed"):
        replay.replay_rainfall(tmp_path)
    (tmp_path / "inputs.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="Replay inventory"):
        replay.replay_rainfall(tmp_path)


def test_flood_event_chart_preserves_macro_average_and_rejects_label_change(tmp_path, monkeypatch):
    pytest.importorskip("rasterio")
    from hydroshield.evaluation import geoid_flood_reference

    def group(score, pixels):
        return {
            "tiles": 1, "scored_pixels": pixels, "expected_pixels": 100,
            "metrics": {"flooded_water": {"fixed_transition": {"water_iou": score}}},
        }

    inventory = {"publisher_metadata_sha256": {}, "tiles": {}}
    inventory_hash = write_json(tmp_path / "inputs.json", inventory)
    result = {
        "schema_version": 1,
        "evaluator_sha256": "a" * 64,
        "staged_inputs_sha256": inventory_hash,
        "pooled": {**group(0.6, 150), "tiles": 2, "expected_pixels": 200},
        "event_macro_iou": {"flooded_water": {"fixed_transition": {"mean_iou": 0.5}}},
        "by_tile": {
            "B1": {"event_id": "B", "event_time": "2026-03-02", "countries": "B"},
            "A1": {"event_id": "A", "event_time": "2026-03-01", "countries": "A"},
        },
        "by_event": {"B": group(0.8, 100), "A": group(0.2, 50)},
    }
    receipt_hash = write_json(tmp_path / "flood.json", result)
    monkeypatch.setattr(replay, "FLOOD_RECEIPT", ("flood.json", receipt_hash))
    monkeypatch.setattr(geoid_flood_reference, "evaluate", lambda root: result)
    summary = replay.replay_flood(tmp_path)
    assert summary["parity"] and summary["scored_pixels"] == 150
    assert [row["event_id"] for row in summary["events"]] == ["A", "B"]
    assert summary["event_mean_iou"]["fixed_transition"] == 0.5
    assert summary["pooled_iou"]["fixed_transition"] == 0.6
    result["by_event"]["A"]["scored_pixels"] -= 1
    with pytest.raises(ValueError, match="Native replay differs"):
        replay.replay_flood(tmp_path)


def test_archive_input_must_be_local_even_when_contents_match(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    digest = write_json(tmp_path / "outside.json", {})
    (root / "inputs.json").symlink_to(tmp_path / "outside.json")
    with pytest.raises(ValueError, match="inside its source archive"):
        replay._inventory(root, digest)
