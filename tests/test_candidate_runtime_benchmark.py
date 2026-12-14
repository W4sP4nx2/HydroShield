from hashlib import sha256
import json
from types import SimpleNamespace

import numpy as np
import pytest

from hydroshield.evaluation import benchmark_onnx, vision_preview


def test_published_graph_benchmark_preserves_the_binary_default(tmp_path):
    onnx = pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    outputs = {"logits": (1, 150, 1, 1), "embedding": (1, 256)}
    graph = onnx.helper.make_graph(
        [onnx.helper.make_node(
            "Constant", [], [name],
            value=onnx.numpy_helper.from_array(np.zeros(shape, dtype=np.float32)),
        ) for name, shape in outputs.items()],
        "published_reference_fixture",
        [onnx.helper.make_tensor_value_info("pixel_values", onnx.TensorProto.FLOAT, [1, 3, 4, 4])],
        [onnx.helper.make_tensor_value_info(name, onnx.TensorProto.FLOAT, shape)
         for name, shape in outputs.items()],
    )
    checkpoint = tmp_path / "reference.onnx"
    onnx.save(onnx.helper.make_model(graph, ir_version=9,
                                    opset_imports=[onnx.helper.make_opsetid("", 18)]), checkpoint)
    probe = tmp_path / "input.npy"
    np.save(probe, np.zeros((1, 3, 4, 4), dtype=np.float32), allow_pickle=False)
    options = {"warmups": 1, "runs": 20, "threads": 1, "fixture": True, "image_size": 4}
    with pytest.raises(ValueError, match="unexpected logits"):
        benchmark_onnx.benchmark(checkpoint, probe, **options)
    result = benchmark_onnx.benchmark(checkpoint, probe, num_classes=150, **options)
    assert result["num_classes"] == 150
    assert result["measured_runs"] == 20


@pytest.mark.parametrize("variant", ["fp32", "int16_weights"])
def test_candidate_benchmark_requires_the_verified_probe_and_locked_onnx_metrics(
    tmp_path, monkeypatch, variant
):
    probe = tmp_path / "onnx_verification/benchmark_input.npy"
    probe.parent.mkdir()
    probe.write_bytes(b"calibration fixture")
    digest = sha256(probe.read_bytes()).hexdigest()
    parity = probe.parent / "report.json"
    parity.write_text(json.dumps({"benchmark_input_sha256": digest}))
    locked = tmp_path / "locked_test_report.json"
    locked.write_text(json.dumps({
        "onnx_verification_sha256": sha256(parity.read_bytes()).hexdigest(),
    }))
    model = tmp_path / f"model_{variant}.onnx"
    segmenter = SimpleNamespace(model_path=model, image_size=512)
    monkeypatch.setattr(
        vision_preview, "open_candidate", lambda *_args, **_kwargs: (segmenter, None)
    )
    options = {"variant": variant, "warmups": 1, "runs": 20, "threads": 1}
    with pytest.raises(ValueError, match="complete locked ONNX test"):
        benchmark_onnx.benchmark_candidate(tmp_path, **options)
    metrics = SimpleNamespace(
        evaluation_scope="public_camera_grouped_onnx_test",
        model_sha256="a" * 64,
        locked_report_sha256=sha256(locked.read_bytes()).hexdigest(),
        source_manifest_sha256="c" * 64,
    )
    monkeypatch.setattr(
        vision_preview, "open_candidate", lambda *_args, **_kwargs: (segmenter, metrics)
    )
    monkeypatch.setattr(
        benchmark_onnx,
        "benchmark",
        lambda _model, input_path, **_settings: {
            "model_sha256": "a" * 64,
            "input_sha256": sha256(input_path.read_bytes()).hexdigest(),
            "evidence_class": "candidate_runtime",
        },
    )
    output = benchmark_onnx.benchmark_candidate(tmp_path, **options)
    assert output["variant"] == variant
    assert output["locked_test_report_sha256"] == metrics.locked_report_sha256
    probe.write_bytes(b"different tensor")
    with pytest.raises(ValueError, match="verified calibration probe"):
        benchmark_onnx.benchmark_candidate(tmp_path, **options)

    parity.write_text(json.dumps({"benchmark_input_sha256": sha256(probe.read_bytes()).hexdigest()}))
    with pytest.raises(ValueError, match="verification report differs from the locked test"):
        benchmark_onnx.benchmark_candidate(tmp_path, **options)

    locked.write_text(json.dumps({
        "onnx_verification_sha256": sha256(parity.read_bytes()).hexdigest(),
    }))
    with pytest.raises(ValueError, match="locked ONNX test report changed"):
        benchmark_onnx.benchmark_candidate(tmp_path, **options)
