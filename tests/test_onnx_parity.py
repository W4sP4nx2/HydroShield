from pathlib import Path

import numpy as np
import pytest

from hydroshield.evaluation.onnx_parity import compare_outputs


def outputs(offset: float = 0.0) -> dict[str, np.ndarray]:
    return {
        "logits": np.asarray([[[[0.0, 1.0]]]], dtype=np.float32) + offset,
        "embedding": np.asarray([[0.6, 0.8]], dtype=np.float32) + offset,
    }


def test_parity_passes_at_recorded_tolerance() -> None:
    report = compare_outputs(
        outputs(),
        outputs(5e-6),
        absolute_tolerance=1e-5,
    )
    assert report.passed
    assert {item.name for item in report.outputs} == {"logits", "embedding"}


def test_parity_fails_above_recorded_tolerance() -> None:
    report = compare_outputs(
        outputs(),
        outputs(2e-3),
        absolute_tolerance=1e-4,
    )
    assert not report.passed
    assert max(item.max_absolute_delta for item in report.outputs) > 1e-4


def test_parity_requires_identical_output_contract() -> None:
    with pytest.raises(ValueError, match="output names differ"):
        compare_outputs(
            {"logits": outputs()["logits"]},
            outputs(),
            absolute_tolerance=1e-4,
        )


def test_parity_rejects_shape_drift() -> None:
    candidate = outputs()
    candidate["logits"] = np.zeros((1, 2, 2, 2), dtype=np.float32)
    with pytest.raises(ValueError, match="shapes differ"):
        compare_outputs(outputs(), candidate, absolute_tolerance=1e-4)


def test_compact_export_preserves_fp32_interface_and_reference_file(tmp_path: Path) -> None:
    import onnx
    import onnxruntime as ort
    from onnx import TensorProto, helper, numpy_helper

    from hydroshield.evaluation.compact_onnx import write_fp16_weight_variant

    original = tmp_path / "original.onnx"
    compact = tmp_path / "compact.onnx"
    inputs = [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 2])]
    outputs = [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 2])]
    weight = numpy_helper.from_array(np.array([[0.5, 1], [-0.25, 2]], dtype=np.float32), "w")
    graph = helper.make_graph(
        [helper.make_node("MatMul", ["x", "w"], ["y"])], "fp32", inputs, outputs, [weight],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 18)], ir_version=9)
    onnx.save_model(model, original)
    original_bytes = original.read_bytes()
    assert write_fp16_weight_variant(original, compact) == 1
    assert original.read_bytes() == original_bytes

    compact_graph = onnx.load(compact).graph
    assert compact_graph.initializer[0].data_type == TensorProto.FLOAT16
    assert [node.op_type for node in compact_graph.node] == ["Cast", "MatMul"]
    assert list(compact_graph.input) == list(graph.input)
    assert list(compact_graph.output) == list(graph.output)
    settings = ort.SessionOptions()
    settings.intra_op_num_threads = 1
    session = ort.InferenceSession(str(compact), settings, providers=["CPUExecutionProvider"])
    output, = session.run(["y"], {"x": np.array([[2, 4]], dtype=np.float32)})
    np.testing.assert_array_equal(output, np.array([[0, 10]], dtype=np.float32))


def test_compact_export_rejects_unrepresentable_weights(tmp_path: Path) -> None:
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    from hydroshield.evaluation.compact_onnx import write_fp16_weight_variant

    source, target = tmp_path / "large.onnx", tmp_path / "rounded.onnx"
    x = helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 1])
    y = helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 1])
    w = numpy_helper.from_array(np.array([[100_000]], dtype=np.float32), "w")
    model = helper.make_model(
        helper.make_graph([helper.make_node("MatMul", ["x", "w"], ["y"])], "range", [x], [y], [w]),
        opset_imports=[helper.make_opsetid("", 18)],
    )
    onnx.save_model(model, source)
    with pytest.raises(ValueError, match="finite FP16 range"):
        write_fp16_weight_variant(source, target)
    assert not target.exists()


def test_int16_storage_reconstructs_each_matmul_output_separately(tmp_path: Path) -> None:
    import onnx
    import onnxruntime as ort
    from onnx import TensorProto, helper, numpy_helper

    from hydroshield.evaluation.compact_onnx import write_int16_weight_variant

    source, target = tmp_path / "source.onnx", tmp_path / "storage.onnx"
    weight = np.array([[0.123, 0.00002, 0.0], [100.0, -0.000008, 0.0]], dtype=np.float32)
    graph = helper.make_graph(
        [helper.make_node("MatMul", ["x", "w"], ["y"])],
        "matmul",
        [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 2])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1, 3])],
        [numpy_helper.from_array(weight, "w")],
    )
    onnx.save_model(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 18)], ir_version=9), source)
    original = source.read_bytes()
    assert write_int16_weight_variant(source, target) == 1
    assert source.read_bytes() == original

    converted = onnx.load(target).graph
    assert list(converted.input) == list(graph.input)
    assert list(converted.output) == list(graph.output)
    assert [node.op_type for node in converted.node] == ["Cast", "Mul", "MatMul"]
    initializers = {value.name: value for value in converted.initializer}
    assert initializers["w__stored_int16"].data_type == TensorProto.INT16
    assert list(initializers["w__scale_fp32"].dims) == [1, 3]
    settings = ort.SessionOptions()
    settings.intra_op_num_threads = 1
    session = ort.InferenceSession(str(target), settings, providers=["CPUExecutionProvider"])
    sample = np.array([[1, 2]], dtype=np.float32)
    predicted, = session.run(["y"], {"x": sample})
    expected = sample @ weight
    np.testing.assert_allclose(predicted[:, :1], expected[:, :1], rtol=1e-5)
    np.testing.assert_allclose(predicted[:, 1:], expected[:, 1:], atol=1e-9, rtol=0)
