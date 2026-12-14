"""Protect the held-out station comparison, off-grid exclusions and linked replay."""

import csv
from hashlib import sha256
import io
import json
from pathlib import Path

import pytest

from hydroshield.cli.build_demo import build_demo
from hydroshield.cli.review_public_study import trial
from hydroshield.cli.station_packet import explorer, packet
from hydroshield.cli.station_replay import build
from hydroshield.evaluation.external_rise import EXTERNAL, POINT, PROTOCOL, _measurements
from hydroshield.public_indicator_receipt import read_public_indicators


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
PARENT = OUT / "HydroShield-public-study-v3.json"
STUDY = OUT / "HydroShield-public-study-v4.json"
REPORT = OUT / "Station-replay/HydroShield-external-rise.json"
TRACE = OUT / "Station-replay/HydroShield-station-replay.json"


def test_two_station_evidence_has_a_frozen_parent_and_no_deployment():
    assert packet(PARENT, REPORT) == STUDY.read_bytes()
    study = read_public_indicators(STUDY)
    report = json.loads(REPORT.read_bytes())
    assert report["protocol_sha256"] == PROTOCOL == sha256(
        (ROOT / "docs/ADR-016-EXTERNAL-RISE-REPLAY.md").read_bytes()
    ).hexdigest()
    assert report["refitted"] is False and report["deployment_authorized"] is False
    assert report["frozen_sha256"] == study["rise_study"]["frozen_sha256"]
    markup, script = explorer(study, TRACE)
    assert 'id="ts-outcome"' in markup
    assert 'id="ts-latest"' in markup and "// CHART_RENDERER" not in script
    assert "Hackberry Bay" in script and "Empire Waterway" in script
    for minutes, hits, baseline in (("30", 39, 41), ("120", 69, 73)):
        item = report["forecasts"][minutes]
        assert item["eligible_crossings"] == 310
        assert item["methods"]["lora"]["detected"] == hits
        assert item["methods"]["current"]["detected"] == baseline
        assert item["meets_additional_trial_criteria"] is False
    review = trial(STUDY)
    assert review["network_attempted"] is False and review["deployment_authorized"] is False
    assert review["input_sha256"] == study["evidence_sha256"]


def test_invalid_source_or_unpaired_replay_is_rejected(tmp_path):
    tampered = tmp_path / "modified.json"
    tampered.write_bytes(REPORT.read_bytes() + b" ")
    with pytest.raises(ValueError, match="pinned"):
        packet(PARENT, tampered)
    with pytest.raises(ValueError, match="version 3"):
        packet(STUDY, REPORT)
    study = read_public_indicators(STUDY)
    tampered.write_bytes(TRACE.read_bytes() + b" ")
    with pytest.raises(ValueError, match="timelines"):
        explorer(study, tampered)
    study["external_rise"]["station_id"] = "different"
    with pytest.raises(ValueError, match="different study"):
        explorer(study, TRACE)
    for source, replay in ((None, TRACE), (PARENT, TRACE), (STUDY, None)):
        with pytest.raises(ValueError, match="station replay"):
            build_demo(ROOT / "frontend/demo", public_indicator_receipt=source, station_replay=replay)
    with pytest.raises(FileExistsError):
        build(tmp_path, PARENT, tmp_path)


def _observation(*, duplicate=False, **changes):
    row = {
        **EXTERNAL, "x": POINT[0], "y": POINT[1], "time": "2025-01-01T00:30:00+00:00",
        "value": "4.5", "qualifier": "", **changes,
    }
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=row.keys())
    writer.writeheader()
    files = {f"2025-Q{q}.csv": stream.getvalue().encode() for q in (2, 3, 4)}
    writer.writerow(row)
    if duplicate:
        writer.writerow(row)
    files["2025-Q1.csv"] = stream.getvalue().encode()
    return _measurements(files)


def test_approved_revisions_are_tracked_for_sensitivity():
    data, revised = _observation(qualifier="['REVISED']")
    assert set(data) == revised and list(data.values()) == [4.5]


@pytest.mark.parametrize("change", [
    {"duplicate": True}, {"time": "2025-01-01T00:15:00Z"}, {"time": "2025-07-01T00:00:00Z"},
    {"time": "2025-01-01T00:00:00"}, {"time": "2025-01-01T01:30:00+01:00"},
    {"time": "2024-01-01T00:30:00Z"}, {"x": 0.1}, {"value": "nan"}, {"value": "-1"},
    {"qualifier": "estimated"}, {"approval_status": "Provisional"}, {"unit_of_measure": "NTU"},
    {"monitoring_location_id": "USGS-07380260"}, {"time_series_id": "other"}, {"parameter_code": "other"},
])
def test_exclude_wrong_station_time_or_quality(change):
    with pytest.raises(ValueError):
        _observation(**change)
