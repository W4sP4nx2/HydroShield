from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Any, Literal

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


def _nms_xyxy(boxes: np.ndarray, scores: np.ndarray, iou_threshold: float, max_det: int = 100) -> np.ndarray:
    """Vectorized pure-NumPy Non-Maximum Suppression on [x1, y1, x2, y2] boxes."""
    if boxes.shape[0] == 0:
        return np.empty((0,), dtype=np.int64)
    order = np.argsort(scores)[::-1][:300]
    x1 = boxes[:, 0]
    y1 = boxes[:, 1]
    x2 = boxes[:, 2]
    y2 = boxes[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)

    keep: list[int] = []
    while order.size > 0 and len(keep) < max_det:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(x1[i], x1[rest])
        yy1 = np.maximum(y1[i], y1[rest])
        xx2 = np.minimum(x2[i], x2[rest])
        yy2 = np.minimum(y2[i], y2[rest])
        inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
        union = areas[i] + areas[rest] - inter
        iou = np.where(union > 0.0, inter / union, 0.0)
        order = rest[iou <= iou_threshold]
    return np.asarray(keep, dtype=np.int64)


class OnnxSegmenter:
    """Lazy ONNX water segmentation supporting SegFormer and YOLO11n-seg graphs."""

    def __init__(
        self,
        model_path: Path,
        conformal_qhat: float | None,
        image_size: int = 512,
        logits_output_name: str = "logits",
        embedding_output_name: str = "embedding",
        water_class_index: int | None = None,
        mask_threshold: float = 0.5,
        preprocess_config: PreprocessConfig | None = None,
        model_sha256: str | None = None,
        cpu_threads: int | None = None,
        max_concurrent_inferences: int | None = None,
        architecture: Literal["auto", "segformer", "yolo_seg"] = "auto",
        conf_threshold: float = 0.25,
        nms_iou_threshold: float = 0.45,
        yolo_detections_output_name: str = "output0",
        yolo_prototypes_output_name: str = "output1",
    ):
        if preprocess_config is not None and preprocess_config.image_size != image_size:
            raise ValueError("image_size must match preprocess_config.image_size")
        if conformal_qhat is not None and not 0.0 <= conformal_qhat <= 1.0:
            raise ValueError("conformal_qhat must be between zero and one")
        if not 0.0 <= mask_threshold <= 1.0:
            raise ValueError("mask_threshold must be between zero and one")
        if not 0.0 <= conf_threshold <= 1.0:
            raise ValueError("conf_threshold must be between zero and one")
        if not 0.0 <= nms_iou_threshold <= 1.0:
            raise ValueError("nms_iou_threshold must be between zero and one")
        if architecture not in {"auto", "segformer", "yolo_seg"}:
            raise ValueError("architecture must be 'auto', 'segformer', or 'yolo_seg'")

        self.model_path = Path(model_path)
        self.model_sha256 = model_sha256
        self.conformal_qhat = conformal_qhat
        self.image_size = image_size
        self.logits_output_name = logits_output_name
        self.embedding_output_name = embedding_output_name
        self.yolo_detections_output_name = yolo_detections_output_name
        self.yolo_prototypes_output_name = yolo_prototypes_output_name
        self._explicit_water_class_index = water_class_index
        self.water_class_index = 1 if water_class_index is None else water_class_index
        self.mask_threshold = mask_threshold
        self.conf_threshold = conf_threshold
        self.nms_iou_threshold = nms_iou_threshold
        self._requested_architecture = architecture
        self.architecture: Literal["segformer", "yolo_seg"] = (
            "yolo_seg" if architecture == "yolo_seg" else "segformer"
        )
        self._explicit_preprocess = preprocess_config is not None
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

    def _configure_for_session(self, session: Any) -> None:
        output_names = {descriptor.name for descriptor in session.get_outputs()}
        if self._requested_architecture == "auto":
            if self.logits_output_name in output_names:
                self.architecture = "segformer"
            elif (
                self.yolo_detections_output_name in output_names
                and self.yolo_prototypes_output_name in output_names
            ):
                self.architecture = "yolo_seg"
            else:
                raise ValueError(
                    f"ONNX artifact must expose {self.logits_output_name!r} or "
                    f"({self.yolo_detections_output_name!r}, {self.yolo_prototypes_output_name!r})"
                )

        if self._explicit_water_class_index is None:
            self.water_class_index = 0 if self.architecture == "yolo_seg" else 1

        if self.architecture == "yolo_seg" and not self._explicit_preprocess:
            input_shape = session.get_inputs()[0].shape if session.get_inputs() else ()
            in_h = input_shape[2] if len(input_shape) >= 4 and isinstance(input_shape[2], int) else self.image_size
            in_w = input_shape[3] if len(input_shape) >= 4 and isinstance(input_shape[3], int) else self.image_size
            self.preprocess_config = replace(
                self.preprocess_config,
                image_height=in_h,
                image_width=in_w,
                normalization="unit",
                image_pad_value=114,
            )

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

        self._configure_for_session(session)
        probe_h = self.preprocess_config.target_height
        probe_w = self.preprocess_config.target_width
        probe = np.zeros((1, 3, probe_h, probe_w), dtype=np.float32)
        outputs = self._run_outputs(session, probe)
        probabilities = self._decode_raw_probabilities(outputs, (probe_h, probe_w))
        if not np.isfinite(probabilities).all():
            raise ValueError("ONNX startup probe returned unusable water scores")
        if self.embedding_output_name in outputs:
            self._pool_embedding(outputs[self.embedding_output_name])
        elif self.architecture == "yolo_seg" and self.yolo_prototypes_output_name in outputs:
            self._pool_embedding(outputs[self.yolo_prototypes_output_name])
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
            session = self._get_session()
            preprocessed = prepare_rgb_image(image_rgb, self.preprocess_config, quality)
            outputs = self._run_outputs(session, preprocessed.tensor)
        finally:
            if slots is not None:
                slots.release()

        embedding = self._extract_embedding(outputs)
        original_size = (
            preprocessed.transform.original_width,
            preprocessed.transform.original_height,
        )
        input_hw = (
            preprocessed.transform.resolved_height,
            preprocessed.transform.resolved_width,
        )
        raw_probabilities = self._decode_raw_probabilities(outputs, input_hw)
        water_probability_map = restore_probability_map(
            raw_probabilities, preprocessed.transform,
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
        if self.architecture == "yolo_seg":
            missing = [
                name
                for name in (self.yolo_detections_output_name, self.yolo_prototypes_output_name)
                if name not in outputs
            ]
            if missing:
                raise ValueError(f"ONNX artifact is missing YOLO-seg outputs: {missing}")
        elif self.logits_output_name not in outputs:
            raise ValueError(
                f"ONNX artifact must expose output {self.logits_output_name!r}"
            )
        return outputs

    def _extract_embedding(self, outputs: dict[str, Any]) -> list[float]:
        if self.embedding_output_name in outputs:
            return self._pool_embedding(outputs[self.embedding_output_name]).tolist()
        if self.architecture == "yolo_seg" and self.yolo_prototypes_output_name in outputs:
            return self._pool_embedding(outputs[self.yolo_prototypes_output_name]).tolist()
        return []

    def _decode_raw_probabilities(
        self, outputs: dict[str, Any], input_hw: tuple[int, int],
    ) -> np.ndarray:
        if self.architecture == "yolo_seg":
            return self._yolo_water_probability(
                outputs[self.yolo_detections_output_name],
                outputs[self.yolo_prototypes_output_name],
                input_hw=input_hw,
                water_class_index=self.water_class_index,
                conf_threshold=self.conf_threshold,
                iou_threshold=self.nms_iou_threshold,
            )
        return self._water_probability(outputs[self.logits_output_name], self.water_class_index)

    def restore_water_probability(
        self, logits: np.ndarray, transform: SpatialTransform,
    ) -> np.ndarray:
        return restore_probability_map(self._water_probability(logits, self.water_class_index), transform)

    @staticmethod
    def _yolo_water_probability(
        detections: Any,
        prototypes: Any,
        *,
        input_hw: tuple[int, int],
        water_class_index: int = 0,
        conf_threshold: float = 0.25,
        iou_threshold: float = 0.45,
    ) -> np.ndarray:
        det = np.asarray(detections, dtype=np.float32)
        proto = np.asarray(prototypes, dtype=np.float32)
        if det.ndim != 3 or det.shape[0] != 1 or not det.size:
            raise ValueError("YOLO-seg detections must have shape [1, channels, anchors]")
        if proto.ndim != 4 or proto.shape[0] != 1 or not proto.size:
            raise ValueError("YOLO-seg prototypes must have shape [1, protos, height, width]")
        if not np.isfinite(det).all() or not np.isfinite(proto).all():
            raise ValueError("YOLO-seg outputs must be finite")

        num_protos, proto_h, proto_w = int(proto.shape[1]), int(proto.shape[2]), int(proto.shape[3])
        preds = det[0]
        if preds.shape[0] < preds.shape[1]:
            preds = preds.T  # (num_anchors, 4 + num_classes + num_protos)

        num_classes = preds.shape[1] - 4 - num_protos
        if num_classes < 1 or not 0 <= water_class_index < num_classes:
            raise ValueError("water class index is outside the YOLO-seg model output")

        scores = preds[:, 4 + water_class_index]
        keep_conf = scores >= conf_threshold
        if not np.any(keep_conf):
            return np.zeros((proto_h, proto_w), dtype=np.float32)

        filtered = preds[keep_conf]
        filtered_scores = scores[keep_conf]
        cx, cy, w, h = filtered[:, 0], filtered[:, 1], filtered[:, 2], filtered[:, 3]
        boxes_xyxy = np.stack([cx - 0.5 * w, cy - 0.5 * h, cx + 0.5 * w, cy + 0.5 * h], axis=1)

        keep_nms = _nms_xyxy(boxes_xyxy, filtered_scores, iou_threshold)
        if keep_nms.size == 0:
            return np.zeros((proto_h, proto_w), dtype=np.float32)

        boxes_xyxy = boxes_xyxy[keep_nms]
        coeffs = filtered[keep_nms, 4 + num_classes :]
        raw_masks = coeffs @ proto[0].reshape(num_protos, proto_h * proto_w)
        prob_masks = 1.0 / (1.0 + np.exp(-np.clip(raw_masks, -30.0, 30.0)))
        prob_masks = prob_masks.reshape(-1, proto_h, proto_w)

        in_h, in_w = float(input_hw[0]), float(input_hw[1])
        sx, sy = proto_w / in_w, proto_h / in_h
        combined = np.zeros((proto_h, proto_w), dtype=np.float32)
        for box, inst_prob in zip(boxes_xyxy, prob_masks):
            px1 = max(0, int(np.floor(box[0] * sx)))
            py1 = max(0, int(np.floor(box[1] * sy)))
            px2 = min(proto_w, int(np.ceil(box[2] * sx)))
            py2 = min(proto_h, int(np.ceil(box[3] * sy)))
            if px2 > px1 and py2 > py1:
                combined[py1:py2, px1:px2] = np.maximum(
                    combined[py1:py2, px1:px2], inst_prob[py1:py2, px1:px2]
                )
        return combined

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