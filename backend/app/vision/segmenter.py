"""Deprecated prototype module.

HydroShield intentionally has one inference implementation:
``backend.app.vision.onnx_segmenter.OnnxSegmenter``. A second segmenter would
diverge from the shared preprocessing, release calibration and conformal gate.
"""

from .onnx_segmenter import OnnxSegmenter


__all__ = ["OnnxSegmenter"]
