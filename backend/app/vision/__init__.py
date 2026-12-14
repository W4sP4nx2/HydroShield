"""Lazy export for the canonical release-bound ONNX segmenter."""

__all__ = ["OnnxSegmenter"]


def __getattr__(name: str):
    if name == "OnnxSegmenter":
        from .onnx_segmenter import OnnxSegmenter

        return OnnxSegmenter
    raise AttributeError(name)
