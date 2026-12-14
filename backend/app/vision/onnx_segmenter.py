from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Any

import numpy as np

from ..schemas import VisionConfidence, VisionResult
from .preprocess import (
    PreprocessConfig,
    SpatialTransform,
    bgr_to_rgb,
    decode_bgr_image,
    inspect_frame_quality,
    prepare_rgb_image,
    read_bgr_image,
    restore_probability_map,
)


@dataclass(frozen=True, slots=True)
class VisionFrame:
    result: VisionResult
    water_probability_map: np.ndarray
    water_mask: np.ndarray
    image_bgr: np.ndarray


class VisionBusyError(RuntimeError):
    """All inference slots are occupied."""


def _onnx_runtime_errors() -> tuple[type[Exception], ...]:
    from onnxruntime.capi.onnxruntime_pybind11_state import (
        Fail,
        InvalidArgument,
        InvalidGraph,
        InvalidProtobuf,
        NoSuchFile,
        NotImplemented as UnsupportedModel,
        RuntimeException,
    )

    return (Fail, InvalidArgument, InvalidGraph, InvalidProtobuf, NoSuchFile, UnsupportedModel, RuntimeException)


class OnnxSegmenter:
    """Lazy SegFormer ONNX inference with optional encoder-vector output."""

    def __init__(
        self,
        model_path: Path,
        conformal_qhat: float | None,
        image_size: int = 512,
        logits_output_name: str = "logits",
        embedding_output_name: str = "embedding",
        water_class_index: int = 1,
        mask_threshold: float = 0.5,
        preprocess_config: PreprocessConfig | None = None,
        model_sha256: str | None = None,
        cpu_threads: int | None = None,
        max_concurrent_inferences: int | None = None,
    ):
        if preprocess_config is not None and preprocess_config.image_size != image_size:
            raise ValueError("image_size must match preprocess_config.image_size")
        if conformal_qhat is not None and not 0.0 <= conformal_qhat <= 1.0:
            raise ValueError("conformal_qhat must be between zero and one")
        self.model_path = Path(model_path)
        self.model_sha256 = model_sha256
        self.conformal_qhat = conformal_qhat
        self.image_size = image_size
        self.logits_output_name = logits_output_name
        self.embedding_output_name = embedding_output_name
        self.water_class_index = water_class_index
        if not 0.0 <= mask_threshold <= 1.0:
            raise ValueError("mask_threshold must be between zero and one")
        self.mask_threshold = mask_threshold
        self.preprocess_config = preprocess_config or PreprocessConfig(image_size=image_size)
        if cpu_threads is not None and cpu_threads < 1:
            raise ValueError("cpu_threads must be positive")
        if max_concurrent_inferences is not None and max_concurrent_inferences < 1:
            raise ValueError("max_concurrent_inferences must be positive")
        self._cpu_threads = cpu_threads
        self._inference_slots = (
            BoundedSemaphore(max_concurrent_inferences) if max_concurrent_inferences is not None else None
        )
        self._session: Any | None = None
        self._session_lock = Lock()

    @property
    def loaded(self) -> bool:
        return self._session is not None

    def ensure_ready(self) -> None:
        """Check that the approved model accepts the serving tensor."""
        self._get_session()

    def _get_session(self) -> Any:
        if self._session is None:
            with self._session_lock:
                if self._session is None:
                    self._session = self._load_session()
        return self._session

    def _load_session(self) -> Any:
        if not self.model_path.is_file():
            raise FileNotFoundError(f"ONNX model not found: {self.model_path}")
        import onnxruntime as ort

        model_source: str | bytes = str(self.model_path)
        if self.model_sha256 is not None:
            # Run the exact model bytes approved by the release. Do not reopen
            # the path after checking its digest.
            model_source = self.model_path.read_bytes()
            if sha256(model_source).hexdigest() != self.model_sha256:
                raise ValueError("ONNX model changed after release validation")
        options = None
        if self._cpu_threads is not None:
            options = ort.SessionOptions()
            options.intra_op_num_threads = self._cpu_threads
            options.inter_op_num_threads = 1
        try:
            session = ort.InferenceSession(
                model_source, sess_options=options, providers=["CPUExecutionProvider"]
            )
        except _onnx_runtime_errors() as exc:
            raise ValueError("ONNX Runtime could not load the model") from exc
        probe = np.zeros((1, 3, self.image_size, self.image_size), dtype=np.float32)
        outputs = self._run_outputs(session, probe)
        probabilities = self._water_probability(outputs[self.logits_output_name], self.water_class_index)
        if not np.isfinite(probabilities).all():
            raise ValueError("ONNX startup probe returned unusable water scores")
        if self.embedding_output_name in outputs:
            self._pool_embedding(outputs[self.embedding_output_name])
        return session

    def analyze(
        self,
        image_path: Path,
        reference_line_y_px: float | None = None,
        meters_per_pixel: float | None = None,
    ) -> VisionResult:
        return self.inspect_frame(image_path, reference_line_y_px, meters_per_pixel).result

    def inspect_frame(
        self,
        image_path: Path,
        reference_line_y_px: float | None = None,
        meters_per_pixel: float | None = None,
    ) -> VisionFrame:
        return self._inspect_image(
            read_bgr_image(image_path), reference_line_y_px, meters_per_pixel,
        )

    def analyze_bytes(
        self,
        data: bytes,
        reference_line_y_px: float | None = None,
        meters_per_pixel: float | None = None,
    ) -> VisionResult:
        return self.inspect_frame_bytes(data, reference_line_y_px, meters_per_pixel).result

    def inspect_frame_bytes(
        self,
        data: bytes,
        reference_line_y_px: float | None = None,
        meters_per_pixel: float | None = None,
    ) -> VisionFrame:
        return self._inspect_image(decode_bgr_image(data), reference_line_y_px, meters_per_pixel)

    def _inspect_image(
        self,
        image_bgr: np.ndarray,
        reference_line_y_px: float | None,
        meters_per_pixel: float | None,
    ) -> VisionFrame:
        image_rgb = bgr_to_rgb(image_bgr)
        quality = inspect_frame_quality(image_rgb, self.preprocess_config)
        # A degraded frame should be reported even when every inference slot is busy.
        quality.require_usable()
        slots = self._inference_slots
        if slots is not None and not slots.acquire(blocking=False):
            raise VisionBusyError
        try:
            preprocessed = prepare_rgb_image(image_rgb, self.preprocess_config, quality)
            outputs = self._run_outputs(self._get_session(), preprocessed.tensor)
        finally:
            if slots is not None:
                slots.release()
        embedding = []
        if self.embedding_output_name in outputs:
            embedding = self._pool_embedding(outputs[self.embedding_output_name]).tolist()

        original_size = (
            preprocessed.transform.original_width,
            preprocessed.transform.original_height,
        )
        water_probability_map = self.restore_water_probability(
            outputs[self.logits_output_name], preprocessed.transform,
        )
        mask = water_probability_map >= self.mask_threshold
        # A waterline can occupy a small part of a frame. Use the mean of the
        # top probability decile as the frame-level water-presence score, then
        # calibrate qhat on the same statistic over a held-out geography.
        flat_probabilities = water_probability_map.reshape(-1)
        top_count = max(1, flat_probabilities.size // 10)
        water_probability = float(
            np.partition(flat_probabilities, -top_count)[-top_count:].mean()
        )
        conformal_set = self._conformal_set(water_probability)
        shoreline = self._shoreline(mask, original_size)
        waterline_y = float(np.median([point[1] for point in shoreline])) if shoreline else None
        delta = None
        if waterline_y is not None and reference_line_y_px is not None and meters_per_pixel:
            delta = (reference_line_y_px - waterline_y) * meters_per_pixel

        conformal_status = "uncalibrated"
        if self.conformal_qhat is not None:
            conformal_status = "singleton" if len(conformal_set) == 1 else "abstained"

        result = VisionResult(
            water_fraction=float(mask.mean()),
            water_probability=water_probability,
            conformal_set=conformal_set,
            confidence=VisionConfidence(
                mask_threshold=self.mask_threshold,
                conformal_status=conformal_status,
                conformal_qhat=self.conformal_qhat,
            ),
            shoreline_points=shoreline,
            waterline_y_px=waterline_y,
            water_level_delta_m=delta,
            embedding=embedding,
            frame_variance=preprocessed.quality.variance,
            blown_out_fraction=preprocessed.quality.white_fraction,
        )
        return VisionFrame(result, water_probability_map, mask, image_bgr)

    def _run_outputs(self, session: Any, tensor: np.ndarray) -> dict[str, Any]:
        inputs = session.get_inputs()
        if not inputs:
            raise ValueError("ONNX artifact must accept an image tensor")
        try:
            session_outputs = session.run(None, {inputs[0].name: tensor})
        except _onnx_runtime_errors() as exc:
            raise ValueError("ONNX Runtime could not run inference") from exc
        outputs = {
            descriptor.name: value
            for descriptor, value in zip(session.get_outputs(), session_outputs)
        }
        if self.logits_output_name not in outputs:
            raise ValueError(
                f"ONNX artifact must expose output {self.logits_output_name!r}"
            )
        return outputs

    def restore_water_probability(
        self, logits: np.ndarray, transform: SpatialTransform,
    ) -> np.ndarray:
        return restore_probability_map(self._water_probability(logits, self.water_class_index), transform)

    @staticmethod
    def _water_probability(logits: Any, water_class_index: int = 1) -> np.ndarray:
        values = np.asarray(logits, dtype=np.float32)
        if values.ndim != 4 or values.shape[0] != 1 or not values.size:
            raise ValueError("model logits must have shape [1, classes, height, width]")
        if not np.isfinite(values).all():
            raise ValueError("model logits must be finite")
        if values.shape[1] == 1:
            return 1.0 / (1.0 + np.exp(-np.clip(values[0, 0], -30.0, 30.0)))
        shifted = values[0] - values[0].max(axis=0, keepdims=True)
        probabilities = np.exp(shifted)
        probabilities /= probabilities.sum(axis=0, keepdims=True)
        if not 0 <= water_class_index < probabilities.shape[0]:
            raise ValueError("water class index is outside the model output")
        return probabilities[water_class_index]

    def _conformal_set(self, water_probability: float) -> list[str]:
        if self.conformal_qhat is None:
            return []
        probabilities = {"non_water": 1.0 - water_probability, "water": water_probability}
        return [
            label
            for label, probability in probabilities.items()
            if 1.0 - probability <= self.conformal_qhat
        ]

    @staticmethod
    def _pool_embedding(output: Any) -> np.ndarray:
        values = np.asarray(output, dtype=np.float32)
        if values.ndim < 2 or values.shape[0] != 1:
            raise ValueError("encoder output must have batch dimension 1")
        if not values.size or not np.isfinite(values).all():
            raise ValueError("encoder output must contain finite values")
        if values.ndim > 2:
            values = values.mean(axis=tuple(range(2, values.ndim)))
        vector = values[0].reshape(-1)
        norm = float(np.linalg.norm(vector))
        if not np.isfinite(norm):
            raise ValueError("encoder output has a nonfinite pooled norm")
        return vector / norm if norm > 0 else vector

    @staticmethod
    def _shoreline(mask: np.ndarray, original_size: tuple[int, int]) -> list[tuple[int, int]]:
        """Return the upper envelope of the largest OpenCV water contour."""
        height, width = mask.shape
        scale_x, scale_y = original_size[0] / width, original_size[1] / height
        try:
            import cv2

            contours, _ = cv2.findContours(
                mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
            if contours:
                largest = max(contours, key=cv2.contourArea).reshape(-1, 2)
                upper_by_x: dict[int, int] = {}
                for x_value, y_value in largest:
                    x, y = int(x_value), int(y_value)
                    upper_by_x[x] = min(y, upper_by_x.get(x, y))
                contour_points = sorted(upper_by_x.items())
                sample_step = max(1, len(contour_points) // 128)
                return [
                    (round(x * scale_x), round(y * scale_y))
                    for x, y in contour_points[::sample_step]
                ]
        except ImportError:
            pass

        # NumPy fallback keeps diagnostics usable when OpenCV is not installed.
        points: list[tuple[int, int]] = []
        step = max(1, width // 128)
        for x in range(0, width, step):
            water_rows = np.flatnonzero(mask[:, x])
            if water_rows.size:
                points.append((round(x * scale_x), round(int(water_rows[0]) * scale_y)))
        return points
