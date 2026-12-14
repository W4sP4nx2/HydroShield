from dataclasses import replace

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
import pytest
from fastapi.testclient import TestClient

from backend.app.main import build_services, create_app
from run_signed_vision_rehearsal import write_revision
from test_readiness import _test_settings


def write_frame_model(path, fault):
    logits = np.array([[[[-2, -2], [2, 2]]]], dtype=np.float32)
    variables = {"valid_logits": logits}
    nodes = []
    outputs = [helper.make_tensor_value_info("logits", TensorProto.FLOAT, logits.shape)]
    if fault and fault != "missing-input":
        variables["zero"] = np.array(0, dtype=np.float32)
        nodes.extend([
            helper.make_node("Abs", ["pixel_values"], ["input_magnitude"]),
            helper.make_node("ReduceMax", ["input_magnitude"], ["maximum"], keepdims=0),
            helper.make_node("Greater", ["maximum", "zero"], ["camera_frame"]),
        ])

    if fault == "nonfinite-logits":
        variables["invalid_logits"] = np.full_like(logits, np.inf)
        nodes.append(helper.make_node(
            "Where", ["camera_frame", "invalid_logits", "valid_logits"], ["logits"],
        ))
    elif fault == "runtime-error":
        variables.update({
            "logits_table": variables.pop("valid_logits")[None],
            "bad_index": np.array(1, dtype=np.int64),
            "good_index": np.array(0, dtype=np.int64),
        })
        nodes.extend([
            helper.make_node("Where", ["camera_frame", "bad_index", "good_index"], ["index"]),
            helper.make_node("Gather", ["logits_table", "index"], ["logits"]),
        ])
    else:
        nodes.append(helper.make_node("Identity", ["valid_logits"], ["logits"]))
        if fault == "nonfinite-embedding":
            variables.update({
                "valid_embedding": np.array([[3, 4]], dtype=np.float32),
                "invalid_embedding": np.array([[np.nan, 4]], dtype=np.float32),
            })
            nodes.append(helper.make_node(
                "Where", ["camera_frame", "invalid_embedding", "valid_embedding"], ["embedding"],
            ))
            outputs.append(helper.make_tensor_value_info("embedding", TensorProto.FLOAT, [1, 2]))

    inputs = [helper.make_tensor_value_info("pixel_values", TensorProto.FLOAT, [1, 3, 512, 512])]
    graph = helper.make_graph(
        nodes,
        "frame-dependent-test",
        [] if fault == "missing-input" else inputs,
        outputs,
        initializer=[numpy_helper.from_array(value, name) for name, value in variables.items()],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 18)], ir_version=9)
    onnx.checker.check_model(model)
    onnx.save_model(model, path)


@pytest.mark.parametrize(
    "fault",
    [
        pytest.param(None, id="finite-single-logit-without-embedding"),
        "nonfinite-logits",
        "nonfinite-embedding",
        "runtime-error",
        "missing-input",
    ],
)
def test_signed_graph_checks_actual_frame_before_evidence(tmp_path, monkeypatch, fault):
    model = tmp_path / "frame-model.onnx"
    write_frame_model(model, fault)
    release = tmp_path / "release"
    _, key = write_revision(release, "signed-frame-test", fixture_model=model)
    settings = replace(
        _test_settings(release, release / "release_bundle.json", key), vision_max_inferences=1,
    )
    services = build_services(settings)
    queried = []

    def query_sops(*args):
        queried.append("sops")
        return []

    def query_visual_incidents(_embedding, *_args):
        queried.append("visual")
        return []

    monkeypatch.setattr(services.evidence, "query_sops", query_sops)
    monkeypatch.setattr(services.evidence, "query_visual_incidents", query_visual_incidents)
    request = {
        "frame_path": "synthetic_frame.png",
        "basin_id": "basin-1",
        "jurisdiction": "utility-1",
        # Exercise both evidence stores with an active policy.
        "case_time_utc": "2025-01-01T00:00:00Z",
    }

    with TestClient(create_app(services), raise_server_exceptions=False) as client:
        ready = client.get("/ready")
        if fault == "missing-input":
            assert ready.status_code == 503
            assert ready.json()["detail"]["code"] == "VISION_RUNTIME_NOT_READY"
            assert not services.segmenter.loaded
            return

        assert ready.status_code == 200
        assert services.segmenter.loaded
        for route in ("/v1/vision/analyze", "/analyze"):
            result = client.post(route, json=request)
            if fault:
                assert result.status_code == 503, result.text
                assert result.json() == {"detail": "Vision model is unavailable or incompatible"}
            else:
                assert result.status_code == 200, result.text
                vision = result.json()["vision"]
                assert vision["water_probability"] == pytest.approx(0.880797, abs=1e-5)
                assert "embedding" not in vision
        assert queried == ([] if fault else ["sops", "visual", "sops", "visual"])
