"""Store SegFormer convolution and linear weights compactly for an FP32 graph."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Literal

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper


INT16_PEAK = np.iinfo(np.int16).max
FLOAT32 = np.finfo(np.float32)
# Round down so FP32 reconstruction stays finite even at the largest stored value.
MAX_INT16_SCALE = np.nextafter(np.float32(FLOAT32.max / INT16_PEAK), np.float32(0))


def write_fp16_weight_variant(source: Path, output: Path) -> int:
    """Copy a single-file export with rounded weights and the same I/O types."""
    return _write_weight_variant(source, output, storage="fp16")


def write_int16_weight_variant(source: Path, output: Path) -> int:
    """Store weights as scaled INT16 per output channel and reconstruct in FP32."""
    return _write_weight_variant(source, output, storage="int16")


def _write_weight_variant(
    source: Path, output: Path, *, storage: Literal["fp16", "int16"],
) -> int:
    storage_label = storage.upper()
    model = onnx.load(source, load_external_data=False)
    graph = model.graph
    if any(tensor.data_location == TensorProto.EXTERNAL for tensor in graph.initializer):
        raise ValueError(f"{storage_label} weight storage requires a self-contained source")
    if model.functions or any(
        attribute.type in (onnx.AttributeProto.GRAPH, onnx.AttributeProto.GRAPHS)
        for node in graph.node for attribute in node.attribute
    ):
        raise ValueError(f"{storage_label} weight storage requires a flat export graph")

    boundaries = {item.name for item in (*graph.input, *graph.output)}
    names = boundaries | {item.name for item in graph.initializer}
    weight_uses: dict[str, set[str | None]] = defaultdict(set)
    for node in graph.node:
        names.update(node.output)
        for index, name in enumerate(node.input):
            eligible = (
                index == 1 and node.domain in ("", "ai.onnx") and node.op_type in ("Conv", "MatMul")
            )
            weight_uses[name].add(node.op_type if eligible else None)
        node.ClearField("metadata_props")
    for value in graph.value_info:
        value.ClearField("metadata_props")

    initializers: list[TensorProto] = []
    reconstruction: list[onnx.NodeProto] = []
    converted = 0
    for tensor in graph.initializer:
        uses = weight_uses[tensor.name]
        if (
            tensor.data_type != TensorProto.FLOAT or len(tensor.dims) < 2
            or tensor.name in boundaries or not uses or None in uses
            or (storage == "int16" and len(uses) != 1)
        ):
            initializers.append(tensor)
            continue
        original_name = tensor.name
        storage_name = f"{original_name}__stored_{storage}"
        result_name = original_name
        reserved_names = {storage_name}
        if storage == "int16":
            result_name = f"{original_name}__cast_fp32"
            scale_name = f"{original_name}__scale_fp32"
            reserved_names.update((result_name, scale_name))
        if collision := (reserved_names & names):
            raise ValueError(f"{storage_label} initializer name already exists: {min(collision)}")
        names.update(reserved_names)

        array = numpy_helper.to_array(tensor)
        if storage == "fp16":
            if not np.isfinite(array).all() or np.max(np.abs(array)) > np.finfo(np.float16).max:
                raise ValueError(f"ONNX weights exceed the finite FP16 range: {original_name}")
            encoded = array.astype(np.float16)
        else:
            if not array.size or not np.isfinite(array).all():
                raise ValueError(f"INT16 storage requires finite, nonempty weights: {original_name}")
            # Conv outputs are on the first axis. MatMul outputs are on the last axis.
            axes = tuple(range(1, array.ndim)) if uses == {"Conv"} else (-2,)
            peak = np.max(np.abs(array), axis=axes, keepdims=True)
            scale = np.clip(peak / INT16_PEAK, FLOAT32.tiny, MAX_INT16_SCALE)
            encoded = np.clip(np.rint(array / scale), -INT16_PEAK, INT16_PEAK).astype(np.int16)
            initializers.append(numpy_helper.from_array(scale, scale_name))

        initializers.append(numpy_helper.from_array(encoded, storage_name))
        reconstruction.append(helper.make_node("Cast", [storage_name], [result_name], to=TensorProto.FLOAT))
        if storage == "int16":
            reconstruction.append(helper.make_node("Mul", [result_name, scale_name], [original_name]))
        converted += 1

    if not converted:
        raise ValueError("no eligible FP32 Conv or MatMul weights were found")
    nodes = list(graph.node)
    del graph.node[:]
    graph.node.extend(reconstruction + nodes)
    del graph.initializer[:]
    graph.initializer.extend(initializers)
    onnx.checker.check_model(model, full_check=True)
    with output.open("xb") as stream:
        stream.write(model.SerializeToString())
    return converted
