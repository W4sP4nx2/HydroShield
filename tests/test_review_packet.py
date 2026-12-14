"""V5 end-to-end research packet, arithmetic checks and one-read dashboard assembly."""

from hashlib import sha256
from pathlib import Path
import shutil
import pytest
from hydroshield.cli import build_demo
from hydroshield.cli.review_packet import packet, upstream
from hydroshield.cli.review_public_study import trial
from hydroshield.public_indicator_receipt import read_public_snapshot, MAX_BYTES

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
PATH = OUT / "HydroShield-public-study-v5.json"
STATION = OUT / "Station-replay/HydroShield-station-replay.json"


def test_pinned_packet_round_trip_and_research_only():
    original = packet(OUT)
    data, digest = read_public_snapshot(PATH)
    assert original == PATH.read_bytes() and len(original) <= MAX_BYTES
    assert digest == sha256(original).hexdigest()
    assert data["schema_version"] == 5
    assert data["decision"] == "REQUEST_INDEPENDENT_REVIEW"
    t = data["review_timing"]
    assert t["deployment_authorized"] is t["upstream"]["deployment_authorized"] is False
    assert t["upstream"]["jump_count"] == 41
    assert t["upstream"]["level_flow_30"]["candidate"]["jumps"] == 11
    assert t["upstream"]["within_range_30"]["candidate"]["jumps"] == 9
    monthly = t["upstream"]["monthly"]
    assert (monthly["tests"], monthly["joint_wins"]) == (96, 0)
    for h in ("30", "120"):
        row = monthly[h]
        ref = t["stations"]["USGS-073802512"]["monthly"][h]
        assert sum(row["quota"]) == row["reviews_each"] == ref["reviews_each"]
        assert row["quota"][6:9] == [0, 0, 0]
        for m in ("lora", "current", "candidate"):
            assert sum(row[m][k] for k in ("all_rises", "false", "unknown", "repeat")) == row["reviews_each"]
            if m != "candidate":
                assert row[m]["all_rises"] == ref[m]["useful"][0]
                assert row[m]["false"] == ref[m]["false"]
    check = trial(PATH)
    assert not check["deployment_authorized"] and not check["network_attempted"]
    assert check["input_sha256"] == data["evidence_sha256"]
    assert check["review_next"] == t["upstream"]["follow_up"]


def test_repeated_and_late_warnings_do_not_disappear_from_workload():
    t = read_public_snapshot(PATH)[0]["review_timing"]
    for site in t["stations"].values():
        for h in ("30", "120"):
            for method in ("lora", "current"):
                r = site["receipt_day"][h][method]
                for i, d in enumerate(site["lags_min"]):
                    assert r["detected"][i] + r["false"][i] + r["unknown"][i] + r["repeat"][i] == r["reviews"][i]
                    assert r["useful"][i] <= r["detected"][i]
                    if d >= int(h):
                        assert r["useful"][i] == site["useful"][h][method][i] == 0
                for rule in ("monthly", "matched"):
                    m = site[rule][h]
                    k = m[method]
                    assert k["useful"][0] + k["false"] + k["unknown"] + k["repeat"] == m["reviews_each"]
                    assert sorted(k["useful"], reverse=True) == k["useful"]
    a = t["stations"]["USGS-073802512"]
    assert a["matched"]["120"]["current"]["useful"][0] == 67
    assert a["monthly"]["120"]["current"]["useful"][0] == 70
    assert a["receipt_day"]["120"]["current"]["useful"][2] == 35


def test_build_uses_one_study_revision_when_an_approved_file_changes(tmp_path, monkeypatch):
    source = tmp_path / "study.json"
    shutil.copyfile(PATH, source)
    reads = []

    def load_once(path):
        assert path == source and path.parent == tmp_path
        snapshot = read_public_snapshot(path)
        reads.append(snapshot[1])
        shutil.copyfile(OUT / "HydroShield-public-study-v3.json", path)
        return snapshot

    with monkeypatch.context() as scoped:
        scoped.setattr(build_demo, "read_public_snapshot", load_once)
        html = build_demo.build_demo(ROOT / "frontend/demo", public_indicator_receipt=source, station_replay=STATION)
    assert len(reads) == 1
    assert reads[0] in html and 'id="timing-data"' in html and 'id="ts-data"' in html
    assert "13,572 approved readings" in html
    with pytest.raises(ValueError, match="station replay"):
        build_demo.build_demo(ROOT / "frontend/demo", public_indicator_receipt=PATH)


def test_archive_selection_blocks_mismatched_inputs(tmp_path):
    original = OUT / "Station-replay/upstream"
    for name in ("evidence.json", "pairwise.csv", "flow_guard.csv"):
        shutil.copyfile(original / name, tmp_path / name)
    (tmp_path / "monthly").mkdir()
    shutil.copyfile(original / "monthly/matched.csv", tmp_path / "monthly/matched.csv")
    data, _ = read_public_snapshot(PATH)
    assert upstream(tmp_path, data) == data["review_timing"]["upstream"]
    (tmp_path / "flow_guard.csv").write_bytes((tmp_path / "flow_guard.csv").read_bytes() + b" ")
    with pytest.raises(ValueError, match="review evidence"):
        upstream(tmp_path, data)
