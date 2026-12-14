from __future__ import annotations

from datetime import UTC, datetime
import json
import socket

import httpx
import numpy as np
import pytest

from backend.app.rag.qdrant_store import QdrantEvidenceStore
from hydroshield.evaluation.local_optical import (
    sentinel_water,
    aggregate,
    METHODS,
    verify,
)
from hydroshield.pipelines import local_cases as cases, local_review as runner
from hydroshield.telemetry import RobustRule


def optical():
    return {
        "model": {"revision": "sample"},
        "satellite": {"scene": "test", "coverage": 0.1},
        "camera": {
            "group": "separate-camera",
            "frame_sha256": "a" * 64,
            "mask_sha256": "b" * 64,
            "water_fraction": 0.5,
        },
    }


@pytest.fixture
def example(monkeypatch):
    def no_network(*a, **kw):
        raise AssertionError("Unexpected network request")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    store = QdrantEvidenceStore(
        ":memory:", text_embedder=lambda text: [float("turbidity" in text), 1.0]
    )
    rule = RobustRule(
        **cases.SCOPE,
        rule_id="test",
        source_kind="iot",
        measurement="turbidity",
        unit="FNU",
        baseline_median=10,
        baseline_mad=1,
        robust_z_threshold=4,
        required_observations=3,
        minimum_breaches=2,
    )
    release = cases.build_release(store, rule)

    def make(values):
        samples = [{"time": str(i), "value": v} for i, v in enumerate(values)]
        item = cases.assemble("trigger", samples, optical(), release)
        item["camera_example_water_fraction"] = 0.5
        return item

    yield make, release, store
    store.close()


def mocked(mode, calls):
    def respond(request):
        assert request.url.host == "127.0.0.1"
        calls.append(request.url.path)
        if mode == "timeout":
            raise httpx.ReadTimeout("test")
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": runner.MODEL,
                            "digest": runner.MODEL_SHA
                            if mode != "wrong-model"
                            else "other",
                        }
                    ]
                },
            )
        body = json.loads(request.content)
        assert not body["think"] and not body["stream"] and "tools" not in body
        prompt = json.loads(body["messages"][-1]["content"])
        assert len(prompt["excerpts"]) == 3
        assert prompt["sample"]["sensor_FNU"] == [25, 10, 30]
        assert prompt["sample"]["satellite_usable_fraction"] == 0.1
        assert prompt["sample"]["camera_example_water_fraction"] == 0.5
        assert not any(
            x in str(prompt)
            for x in ["EXPIRED", "OTHER", "frame_sha256", "images_base64"]
        )
        answer = {
            "answer": cases.PROCEDURES["CHECK"],
            "citations": ["CHECK@v1#chunk-0000"],
        }
        if mode == "invent":
            answer["answer"] = "unsupported instruction"
        if mode == "wrong-source":
            answer["citations"] = ["CLOUD@v1#chunk-0000"]
        if mode == "none":
            answer = {"answer": None, "citations": []}
        return httpx.Response(
            200,
            json={
                "done": True,
                "done_reason": "stop",
                "model": runner.MODEL,
                "message": {
                    "content": json.dumps(answer) if mode != "invalid" else "not json"
                },
            },
        )

    return httpx.Client(
        base_url="http://127.0.0.1:11489", transport=httpx.MockTransport(respond)
    )


def test_fixture_traverses_three_streams_qdrant_and_citation(example):
    make, release, store = example
    calls = []
    item = make([25, 10, 30])
    assert item["case"]["trigger_source_kinds"] == ["iot"]
    assert item["case"]["vision_context_status"] == "NEEDS_HUMAN_REVIEW"
    with mocked("valid", calls) as client:
        result = runner.retrieve(item, release, store, client)
    assert calls == ["/api/tags", "/api/chat"]
    assert result["status"] == "formatted" and result["ollama"]["accepted"]
    assert result["response"]["cited_chunk_ids"] == ("CHECK@v1#chunk-0000",)
    assert result["response"]["text"] == result["excerpts"][0]["text"]


@pytest.mark.parametrize(
    "mode", ["wrong-source", "invent", "none", "timeout", "wrong-model", "invalid"]
)
def test_bad_generation_preserves_only_evidence(mode, example):
    make, release, store = example
    calls = []
    with mocked(mode, calls) as client:
        result = runner.retrieve(make([25, 10, 30]), release, store, client)
    assert result["response"] is None and len(result["excerpts"]) == 3
    assert not result["ollama"]["accepted"]
    if mode == "wrong-model":
        assert calls == ["/api/tags"]


def test_control_and_single_breach_skip_retrieval(example, monkeypatch):
    make, release, store = example

    def fail(*args):
        pytest.fail("An ineligible case reached Qdrant")

    monkeypatch.setattr(store, "query_sops", fail)
    for values in ([10, 10, 10], [10, 15, 30]):
        result = runner.retrieve(make(values), release, store, None)
        assert result["status"] == "skipped" and not result["ollama"]["attempted"]


def test_time_and_basin_filter_before_model(example):
    make, release, store = example
    for fields in (
        {"basin_id": "outside"},
        {"case_time_utc": datetime(2030, 1, 1, tzinfo=UTC).isoformat()},
    ):
        item = make([25, 10, 30])
        item["case"].update(fields)
        result = runner.retrieve(item, release, store, None)
        assert result["excerpts"] == [] and not result["ollama"]["attempted"]


def test_missing_pixels_and_low_contrast():
    truth = np.zeros((12, 12), dtype="uint8")
    truth[:, 6:] = 1
    truth[3, 3] = 255
    groups = sentinel_water._groups(np.full((4, 12, 12), 120, np.float32), truth)
    low = groups["low"]
    assert not low[3, 4] and not low[0, 1]
    result = sentinel_water._metrics(truth, truth, groups)
    assert result["water_iou"] == 1 and result["valid_pixels"] == 143
    assert result["low_support"] > 0 and result["low_hits"] == result["low_support"]
    totals = aggregate(
        [{"comparison": dict.fromkeys(METHODS, result)}, {"status": "excluded"}]
    )
    assert totals["scored"] == 1 and totals["attempted"] == 2
    assert totals["methods"]["SegFormer-B0"]["low_contrast_recall"] == 1


def test_input_change_stops(tmp_path):
    sample = tmp_path / "sample"
    sample.write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        verify(sample, "0" * 64)


def test_refuse_existing_outputs_and_non_ports(tmp_path):
    with pytest.raises(FileExistsError):
        runner.run(tmp_path, tmp_path, 11489)
    with pytest.raises(ValueError):
        runner.run(tmp_path, tmp_path, 0)
