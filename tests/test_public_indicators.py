from hashlib import sha256
import json
from pathlib import Path

import pytest

from hydroshield.cli import public_indicators
from hydroshield.public_indicator_sources import _read_pinned_receipt


def test_pinned_source_rejects_changed_receipt_and_outside_path(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    original = b'{"schema_version": 1}'
    receipt = data / "source.json"
    receipt.write_bytes(original)
    pin = (receipt.name, sha256(original).hexdigest())
    assert _read_pinned_receipt(data, pin)[0] == {"schema_version": 1}

    receipt.write_bytes(original + b"\n")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        _read_pinned_receipt(data, pin)

    moved = tmp_path / "moved.json"
    moved.write_bytes(original)
    receipt.unlink()
    receipt.symlink_to(moved)
    with pytest.raises(ValueError, match="inside the data root"):
        _read_pinned_receipt(data, pin)


def test_advisory_can_select_focus_and_preserves_indicators(tmp_path, monkeypatch):
    pytest.importorskip("openai")
    data_root = tmp_path / "data"
    project_root = tmp_path / "project"
    fixture_source = {"path": "example.json", "sha256": "a" * 64}
    formatter_source = {"path": str(project_root / "audit.json"), "sha256": "b" * 64}
    monkeypatch.setattr(public_indicators, "build_cards", lambda _: [
        {"id": "nasa_rainfall", "primary_value": "69.225 mm", "source_receipts": [fixture_source]},
    ])
    monkeypatch.setattr(public_indicators, "build_formatter", lambda *args, **kwargs: {
        "status": "HOLD", "source_receipts": [formatter_source],
    })

    offline = public_indicators.build_packet(data_root, project_root)
    fixture = public_indicators.build_packet(data_root, project_root, openrouter_fixture=True)
    assert fixture["advisory"]["mode"] == "OPENROUTER_RESPONSE_FIXTURE"
    assert fixture["advisory"]["status"] == "ACCEPTED"
    assert fixture["advisory"]["focus"] == "water_quality"
    assert offline["advisory"]["focus"] == "flood_model"
    assert offline["advisory"]["network_called"] is fixture["advisory"]["network_called"] is False
    expected = {key: value for key, value in offline.items() if key != "advisory"}
    assert {key: value for key, value in fixture.items() if key != "advisory"} == expected
    assert fixture["decision"] == "REQUEST_INDEPENDENT_REVIEW"
    assert fixture["fine_tuning"]["status"] == "HOLD"
    assert fixture["indicators"][0]["source_receipts"][0]["path"] == "HydroShield-data/example.json"
    assert fixture["fine_tuning"]["source_receipts"][0]["path"] == "HydroShield/audit.json"


def test_requested_failed_replay_writes_hold_receipt_and_exits_nonzero(tmp_path, monkeypatch):
    report = tmp_path / "packet.json"
    replay = tmp_path / "replay.json"
    monkeypatch.setattr(public_indicators, "build_packet", lambda *args, **kwargs: {
        "fine_tuning": {"status": "HOLD"}, "advisory": {"status": "FALLBACK"},
    })
    monkeypatch.setattr("sys.argv", [
        "public_indicators", "--data-root", str(tmp_path),
        "--lora-replay", str(replay), "--output", str(report),
    ])
    assert public_indicators.main() == 1
    assert json.loads(report.read_bytes())["fine_tuning"]["status"] == "HOLD"
    assert not replay.exists()
