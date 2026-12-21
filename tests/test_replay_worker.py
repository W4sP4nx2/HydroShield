"""Reference equivalence, dispatch policy and local evidence gates for the optional worker."""

from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import random
from types import SimpleNamespace

import pytest

from hydroshield.evaluation import replay_worker as worker, replay_report
from hydroshield.evaluation.intake_capture import ReplayCapture
from hydroshield.evaluation.intake_replay import evaluate_intake
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput
from hydroshield.evaluation.turbidity_replay import replay_sensor

NATIVE = pytest.mark.skipif(not worker.available(), reason="Run scripts/build_replay.py for native parity")
SOURCE = Path("configs/mt_crosby_hydroshield.synthetic.json")


def test_modes_and_missing_build(monkeypatch, tmp_path):
    monkeypatch.setattr(worker, "WORKER", tmp_path / "absent")
    monkeypatch.setenv("HYDROSHIELD_REPLAY_ENGINE", "auto")
    assert not worker.enabled(True)
    assert not replay_report.status()["available"]
    monkeypatch.setenv("HYDROSHIELD_REPLAY_ENGINE", "python")
    assert not worker.enabled(True)
    monkeypatch.setenv("HYDROSHIELD_REPLAY_ENGINE", "rust")
    with pytest.raises(ValueError, match="unavailable"):
        worker.enabled(False)
    monkeypatch.setenv("HYDROSHIELD_REPLAY_ENGINE", "typo")
    with pytest.raises(ValueError, match="must be"):
        worker.enabled(True)


def test_auto_skips_small_batches_and_refuses_stale_manifest(monkeypatch, tmp_path):
    monkeypatch.setenv("HYDROSHIELD_REPLAY_ENGINE", "auto")
    monkeypatch.setattr(worker, "MANIFEST", tmp_path / "manifest.json")
    worker.MANIFEST.write_text("{}")
    assert not worker.enabled(True)
    monkeypatch.setattr(replay_report, "status", lambda: {"report": {"passed": False}})
    assert not worker.enabled(True)
    monkeypatch.setattr(replay_report, "status", lambda: {"report": {"passed": True}})
    assert worker.enabled(True) and not worker.enabled(False)


@pytest.mark.parametrize("bad", [b"wrong-version", b"HSR1", b"HSR1\x09", b"HSR1\x02\x02"])
def test_protocol_rejects_malformed_output(monkeypatch, bad):
    def fake(args, **kwargs):
        assert kwargs["env"] == {"LANG": "C"}
        assert kwargs["timeout"] and kwargs["input"].startswith(b"HSR1W")
        return SimpleNamespace(stdout=bad)

    monkeypatch.setattr(worker.subprocess, "run", fake)
    with pytest.raises(ValueError):
        worker.windows(b"\x02\x02", 2)


def test_worker_failure_never_becomes_an_empty_result(monkeypatch):
    def broken(*args, **kwargs):
        raise worker.subprocess.TimeoutExpired("worker", 15)

    monkeypatch.setattr(worker.subprocess, "run", broken)
    with pytest.raises(ValueError, match="No result"):
        worker.windows(b"\x02\x02", 2)


@NATIVE
@pytest.mark.parametrize("width", [1, 2, 3, 13, 60, 120])
@pytest.mark.parametrize("inclusive", [False, True])
def test_native_replay_full_objects(monkeypatch, width, inclusive):
    start = datetime(2024, 1, 1, tzinfo=UTC)
    step = timedelta(minutes=1)
    data = {start + i * step: [("usable", 31.0)] for i in range(420)}
    for i, samples in [
        (125, []),
        (138, [("usable", 30.0)]),
        (140, [("usable", None)]),
        (149, [("usable", 31.0)] * 2),
        (170, [("usable", 31.0), ("usable", 35.0)]),
        (199, [("suspect", 31.0)]),
        (201, [("usable", 29.0)]),
    ]:
        data[start + i * step] = samples
    options = dict(
        start=start,
        end=start + 420 * step,
        step=step,
        required_readings=width,
        threshold=30,
        inclusive=inclusive,
    )
    monkeypatch.setenv("HYDROSHIELD_REPLAY_ENGINE", "python")
    before = replay_sensor(data, **options)
    monkeypatch.setenv("HYDROSHIELD_REPLAY_ENGINE", "rust")
    after = replay_sensor(data, **options)
    assert before == after
    assert json.dumps(before.summary(), default=str) == json.dumps(after.summary(), default=str)


@NATIVE
@pytest.mark.parametrize("seed", range(32))
def test_random_arrival_prefixes_and_sealed_receipts(monkeypatch, seed):
    rng = random.Random(seed)
    start = datetime(2024, 2, 1, 23, 30, tzinfo=UTC)
    data = json.loads(SOURCE.read_bytes())
    data.update(
        local_timezone="UTC",
        verified_events=[],
        acknowledgement_entries=[],
        adjudicated_reviews=None,
        eligible_local_days=[start.date() + timedelta(days=1)]
        if seed % 4 == 0
        else [start.date(), start.date() + timedelta(days=1)],
        schedule=dict(start=start, end=start + timedelta(minutes=80), interval_seconds=60),
        observation_end=start + timedelta(minutes=90),
    )
    data["rule"].update(threshold=30, comparison=rng.choice([">", ">="]), consecutive_readings=1 + seed % 4)
    rows = []
    for i in range(80):
        stamp = start + timedelta(minutes=i)
        value = rng.choice([30, 29, 31, 31, 32, 33, 33, 33, None])
        row = dict(
            observed_at=stamp,
            point_id=data["point_id"],
            unit="NTU",
            value=value,
            quality="suspect" if i % 29 == 0 else "usable",
            ingested_at=stamp + timedelta(minutes=rng.randrange(15)),
        )
        rows.append(row)
        if i % 6 == 0:
            rows.append(
                dict(
                    row,
                    ingested_at=stamp + timedelta(minutes=rng.randrange(20)),
                    value=rng.choice([value, 0, 34]),
                )
            )
    rng.shuffle(rows)
    study = IntakeReplayInput.model_validate({**data, "readings": rows})

    def play(mode):
        monkeypatch.setenv("HYDROSHIELD_REPLAY_ENGINE", mode)
        cap = ReplayCapture(study, "diff-test")
        views = []
        for tick in (0, 14, 28, 30, 35, 40, 60, 77, 80, 86, 90):
            cap.advance(start + timedelta(minutes=tick))
            views.append(cap.view())
            if views[-1]["reviews"]:
                cap.acknowledge(views[-1]["reviews"][0]["review_id"])
        return views, cap.finish(), evaluate_intake(study)

    assert play("rust") == play("python")


def example_report(monkeypatch):
    monkeypatch.setattr(replay_report, "revision", lambda: "checked")
    monkeypatch.setattr(worker, "fingerprint", lambda: {"version": "1.97.1"})
    return {
        "schema": 1,
        "revision": "checked",
        "worker": {"version": "1.97.1"},
        "finished": "2026-12-20T13:00:00+00:00",
        "repeats": 5,
        "results": {
            name: {
                "size": size,
                "python_ns": [10_000_000] * 5,
                "rust_ns": [1_000_000] * 4 + [3_000_000],
                "digests": [expected or "2" * 64] * 10,
            }
            for name, (size, _, expected) in replay_report.WORKLOADS.items()
        },
    }


def test_report_rechecks_samples_threshold_and_identity(monkeypatch):
    report = example_report(monkeypatch)
    summary = replay_report.summarize(report)
    assert summary["passed"] and summary["rows"][0]["rust_p95"] == 3.0
    report["results"]["windows"]["digests"][-1] = "1" * 64
    assert not replay_report.summarize(report)["passed"]
    report = example_report(monkeypatch)
    report["results"]["capture"]["rust_ns"] = [10_000_000] * 5
    assert not replay_report.summarize(report)["passed"]
    report["results"]["capture"]["rust_ns"][0] = float("inf")
    with pytest.raises(ValueError):
        replay_report.summarize(report)


def test_stale_and_nonlocal_eval_is_never_served(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from backend.intake_demo import create_app

    report = example_report(monkeypatch)
    report["unexpected"] = "private-input-text"
    monkeypatch.setattr(worker, "available", lambda: True)
    monkeypatch.setattr(worker, "pinned_version", lambda: "1.97.1")
    monkeypatch.setattr(replay_report, "LATEST", tmp_path / "evaluation.json")
    replay_report.LATEST.write_text(json.dumps(report))
    app = create_app(tmp_path / "test.sqlite3")
    url = "/demo/replay/performance"
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 5555)) as client:
        reply = client.get(url)
        assert reply.status_code == 200 and reply.json()["report"]["passed"]
        assert "private-input-text" not in reply.text and "digests" not in reply.text
        assert reply.headers["cache-control"] == "no-store"
        report["revision"] = "different"
        replay_report.LATEST.write_text(json.dumps(report))
        assert client.get(url).json()["report"] is None
        monkeypatch.setenv("VERCEL", "1")
        assert client.get(url).status_code == 404
    monkeypatch.delenv("VERCEL")
    with TestClient(app, base_url="http://localhost", client=("192.0.2.1", 5555)) as client:
        assert client.get(url).status_code == 404


def test_event_search_matches_exhaustive_window_scan():
    from hydroshield.evaluation.intake_replay import event_clock

    start = datetime(2025, 1, 1, tzinfo=UTC)
    step = timedelta(minutes=1)
    data = {
        start + i * step: [("usable", 1.0 if i % 6 < 4 else 0)] for i in range(60) if i not in (10, 14, 22)
    }
    replay = replay_sensor(
        data,
        start=start,
        end=start + 60 * step,
        step=step,
        required_readings=2,
        threshold=0.5,
        inclusive=False,
    )
    for i in range(60):
        for j in range(i, 60):
            event = SimpleNamespace(search_start=replay.stamps[i], search_end=replay.stamps[j])
            matches = [e for e in replay.episodes if event.search_start <= e.qualified_at <= event.search_end]
            end = replay.stamps.index(matches[0].qualified_at) if matches else j
            if any(e.qualified_at < event.search_start <= e.last_qualified_at for e in replay.episodes):
                expected = ("EPISODE_CARRIED_IN", None)
            elif len(matches) > 1:
                expected = ("MULTIPLE_CANDIDATES", None)
            elif i == 0 or any(value is None for _, value in replay.slots[i - 1 : end + 1]):
                expected = ("INSUFFICIENT_READINGS", None)
            elif not matches:
                expected = ("NO_QUALIFICATION_ON_COMPLETE_WINDOW", None)
            else:
                expected = ("QUALIFIED", matches[0].qualified_at)
            assert event_clock(event, replay) == expected
