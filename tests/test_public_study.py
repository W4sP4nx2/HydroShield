from datetime import datetime, timedelta
import json
from pathlib import Path

import pytest

from hydroshield.cli import public_indicators
from hydroshield.cli.replay_public_onnx import independent_origins, load_model
from hydroshield.cli.review_public_study import trial
from hydroshield.public_indicator_advisory import _request_body
from hydroshield.public_indicator_receipt import read_public_indicators


STUDY = Path(__file__).resolve().parents[1] / "outputs/HydroShield-public-study.json"


def test_offline_study_focus_is_bound_to_the_approved_archive(monkeypatch):
    pytest.importorskip("openai")
    packet = read_public_indicators(STUDY)
    result = trial(STUDY)
    assert result["network_attempted"] is False
    assert result["advisory"]["status"] == "ACCEPTED"
    assert result["advisory"]["focus"] == "buoy_transfer"
    assert result["decision"] == packet["decision"]
    assert result["deployment_authorized"] is False
    body = _request_body(packet["evidence_sha256"], study=True)
    wire = json.loads(body["messages"][1]["content"])
    assert set(wire) == {"packet_sha256", "options"}
    assert len(wire["options"]) == 4
    assert all(set(gap) == {"focus", "gap_code"} for gap in wire["options"])
    assert wire["packet_sha256"] == result["input_sha256"]
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    offline = trial(STUDY, live=True)
    assert offline["network_attempted"] is False
    assert offline["advisory"]["reason"] == "KEY_UNAVAILABLE"


def test_replay_requires_verified_graph_and_weights(tmp_path):
    packet = read_public_indicators(STUDY)
    (tmp_path / "erie-base.safetensors").write_bytes(b"modified")
    with pytest.raises(ValueError, match="weights differ"):
        load_model(tmp_path, "erie", packet["field_transfer"])


def test_disjoint_windows_exclude_a_shared_boundary_and_use_common_origins():
    start = datetime(2024, 12, 1, 9)
    rows = [{"id": (start + timedelta(minutes=offset)).isoformat()} for offset in (0, 10, 240, 250, 260)]
    windows = {30: {"forward": rows}, 120: {"forward": rows[1:]}}
    assert independent_origins(windows) == [rows[1]["id"], rows[-1]["id"]]


def test_rebuild_is_atomic_on_failure_and_rejects_prior_run(tmp_path, monkeypatch):
    target = tmp_path / "study"

    def fail(*args, **kwargs):
        (kwargs["study_dir"] / "partial.onnx").write_bytes(b"partial")
        raise ValueError("injected failure")

    monkeypatch.setattr(public_indicators, "build_packet", fail)
    with pytest.raises(ValueError, match="injected failure"):
        public_indicators.rebuild_study(tmp_path, tmp_path, target, fixture=False)
    assert list(tmp_path.iterdir()) == []
    target.mkdir()
    with pytest.raises(FileExistsError):
        public_indicators.rebuild_study(tmp_path, tmp_path, target, fixture=False)
