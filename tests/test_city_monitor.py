"""Offline, native municipal exercises. No keys, network, external models or plant interfaces."""
import asyncio
import json
import socket

import pytest
from pydantic import ValidationError

from backend.cluster import city, city_monitor as monitor
from backend.cluster.river_engine import Energy, Engine
from tests.test_river_monitor import native


@pytest.mark.parametrize("raw", [
    dict(status="gap", hours=[], kwh=5),
    dict(status="matched", hours=[[0, 1, 1, 40]] * 3, kwh=3, m3=3, peak_kw=1, ratio=1),
    dict(status="gap", hours=[], ratio=float("nan")),
])
def test_invalid_pump_summaries_fail_closed(raw):
    with pytest.raises(ValidationError):
        Energy.model_validate_json(json.dumps(raw))


@native
def test_only_fresh_synthetic_frames_can_prompt_review():
    async def exercise():
        async with Engine() as engine:
            for command, step in [("DEMO 2", "review"), ("DEMO 34", "observe"), ("GAP 2", "withhold"),
                                  ("LOAD 0 -10800:-60 -7200:-40 -3600:-20 0:0", "withhold"),
                                  ("AGE 7200", "withhold")]:
                assert monitor.river_step(await engine.read(command))["action"] == step

    asyncio.run(exercise())


@native
def test_native_chain_and_adk_require_human_input_without_network(monkeypatch):
    monkeypatch.setenv("OTEL_SDK_DISABLED", "true")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    blocked, notices, frames = [], [], []

    def reject(*args, **kwargs):
        blocked.append(True)
        raise AssertionError("Unexpected external request")

    monkeypatch.setattr(socket.socket, "connect", reject)
    monkeypatch.setattr(socket, "getaddrinfo", reject)
    monkeypatch.setattr(city, "enqueue", lambda *args: notices.append(args))

    class Cache:
        def set(self, key, raw, ex):
            assert ex == 15
            frames.append(json.loads(raw))

    async def exercise():
        async with Engine() as engine:
            service = monitor.Monitor(engine, Cache())
            await service.update(6)
            assert service.assignments["energy"] == {"peak": "review_peak", "load": "match_load",
                                                      "idle": "check_flow", "gap": "check_meter"}
            await service.update(9)
            await service.update(102)
            assert frames[-1]["river"]["action"] == "observe"
            report = frames[0]["shifts"]
            assert report["peak"]["ratio"] == .5 and report["peak"]["change_pct"] == 25
            assert report["peak"]["peak_kw"] == 70 and report["peak"]["difference_kwh"] == 30
            assert report["reference"]["ratio"] == .4 and report["load"]["change_pct"] is None
            assert report["gap"]["kwh"] is None and report["idle"]["ratio"] is None
            assert len(notices) == 1 and notices[0][3] == 5
            await service.update(150)
            assert len(notices) == 2

    asyncio.run(exercise())
    assert not blocked
