import json
from hashlib import sha256

from hydroshield.cli import replay_intake


def test_workload_counts_cross_week_episode_once(tmp_path, monkeypatch):
    data = (
        "Timestamp,Turbidity,Turbidity [quality]\n"
        "Units,FNU,\n"
        "2024-01-22 00:00:00,1,1020\n"
        "2024-01-22 00:10:00,1,1020\n"
        "2024-02-04 23:40:00,2,1020\n"
        "2024-02-04 23:50:00,2,1020\n"
        "2024-02-05 00:00:00,2,1020\n"
        "2024-02-05 00:10:00,2,1020\n"
        "2024-02-05 00:30:00,2,1020\n"
        "2024-02-05 00:40:00,2,1020\n"
    ).encode()
    digest = sha256(data).hexdigest()
    monkeypatch.setattr(replay_intake, "COLMSLIE_SHA256", digest)
    source = tmp_path / "colmslie.csv"
    result = tmp_path / "workload.json"
    source.write_bytes(data)

    assert replay_intake.main(["colmslie-workload", str(source), "--output", str(result)]) == 0
    report = json.loads(result.read_text())
    assert report["input_sha256"] == digest
    assert report["rule"]["threshold"] == 1.0
    assert report["observed_timestamp_gap_counts_seconds"] == {"600": 4, "1200": 1}
    assert report["sensor_replay"]["candidate_episode_count"] == 2
    assert report["sensor_replay"]["window_counts"]["qualifying"] == 4
    assert report["sensor_replay"]["peak_daily_candidate_episodes"] == 1
    assert [week["candidate_episode_count"] for week in report["weekly_summary"]] == [1, 1, 0, 0, 0]
    assert report["weekly_summary"][1]["slot_counts"]["usable"] == 4
    assert report["weekly_summary"][1]["scheduled_slots"] == 1_008
    assert report["acknowledgement"] is None
    assert report["historical_review_workload"] is None
