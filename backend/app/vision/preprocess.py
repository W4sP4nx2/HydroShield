from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

IMAGENET_MEAN = np.asarray([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.asarray([0.229, 0.224, 0.225], dtype=np.float32)


@dataclass(frozen=True)
class PreprocessConfig:
    image_size: int = 512
    image_height: int | None = None
    image_width: int | None = None
    normalization: Literal["imagenet", "unit"] = "imagenet"
    minimum_variance: float = 5.0
    maximum_white_fraction: float = 0.95
    white_level: int = 250
    image_pad_value: int = 0
    mask_ignore_value: int = 255

    def __post_init__(self) -> None:
        if self.image_size < 4:
            raise ValueError("image_size must be at least four pixels")
        if self.target_height < 4 or self.target_width < 4:
            raise ValueError("target dimensions must be at least four pixels")
        if self.normalization not in {"imagenet", "unit"}:
            raise ValueError("normalization must be 'imagenet' or 'unit'")
        if self.minimum_variance < 0:
            raise ValueError("minimum_variance must be non-negative")
        if not 0.0 <= self.maximum_white_fraction <= 1.0:
            raise ValueError("maximum_white_fraction must be between zero and one")
        if not 0 <= self.white_level <= 255:
            raise ValueError("white_level must be between zero and 255")
        if not 0 <= self.image_pad_value <= 255:
            raise ValueError("image_pad_value must be between zero and 255")
        if not 0 <= self.mask_ignore_value <= 255:
            raise ValueError("mask_ignore_value must be between zero and 255")

    @property
    def target_height(self) -> int:
        return self.image_height if self.image_height is not None else self.image_size

    @property
    def target_width(self) -> int:
        return self.image_width if self.image_width is not None else self.image_size


@dataclass(frozen=True)
class AugmentationConfig:
    horizontal_flip_probability: float = 0.0
    brightness: float = 0.0
    contrast: float = 0.0
    gaussian_noise_std: float = 0.0
    sun_glint_probability: float = 0.0
    shadow_probability: float = 0.0

    def __post_init__(self) -> None:
        probabilities = (
            self.horizontal_flip_probability,
            self.sun_glint_probability,
            self.shadow_probability,
        )
        if any(not 0.0 <= value <= 1.0 for value in probabilities):
            raise ValueError("augmentation probabilities must be between zero and one")
        if not 0.0 <= self.brightness <= 0.5:
            raise ValueError("brightness magnitude must be between zero and 0.5")
        if not 0.0 <= self.contrast <= 0.5:
            raise ValueError("contrast magnitude must be between zero and 0.5")
        if not 0.0 <= self.gaussian_noise_std <= 0.25:
            raise ValueError("gaussian_noise_std must be between zero and 0.25")


@dataclass(frozen=True)
class FrameQuality:
    variance: float
    white_fraction: float
    degraded_reasons: tuple[str, ...]

    @property
    def degraded(self) -> bool:
        return bool(self.degraded_reasons)

    def require_usable(self) -> None:
        if self.degraded:
            raise SensorDegradedError("; ".join(self.degraded_reasons), self)


@dataclass(frozen=True)
class SpatialTransform:
    original_height: int
    original_width: int
    target_size: int
    resized_height: int
    resized_width: int
    pad_top: int
    pad_left: int
    target_height: int | None = None
    target_width: int | None = None

    @property
    def resolved_height(self) -> int:
        return self.target_height if self.target_height is not None else self.target_size

    @property
    def resolved_width(self) -> int:
        return self.target_width if self.target_width is not None else self.target_size

    @property
    def pad_bottom(self) -> int:
        return self.resolved_height - self.resized_height - self.pad_top

    @property
    def pad_right(self) -> int:
        return self.resolved_width - self.resized_width - self.pad_left


@dataclass(frozen=True)
class PreprocessedFrame:
    tensor: np.ndarray
    quality: FrameQuality
    transform: SpatialTransform


class SensorDegradedError(ValueError):
    def __init__(self, reason: str, quality: FrameQuality | None = None) -> None:
        super().__init__(reason)
        self.quality = quality


def read_bgr_image(path: Path) -> np.ndarray:
    return _decoded_bgr_image(cv2.imread(str(path), cv2.IMREAD_COLOR))


def decode_bgr_image(data: bytes) -> np.ndarray:
    if not data:
        raise SensorDegradedError("frame cannot be decoded as a three-channel image")
    try:
        image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    except cv2.error as exc:
        raise SensorDegradedError("frame cannot be decoded as a three-channel image") from exc
    return _decoded_bgr_image(image)


def _decoded_bgr_image(image: np.ndarray | None) -> np.ndarray:
    if image is None or image.ndim != 3 or image.shape[2] != 3 or image.size == 0:
        raise SensorDegradedError("frame cannot be decoded as a three-channel image")
    return image


def bgr_to_rgb(image_bgr: np.ndarray) -> np.ndarray:
    _validate_color_image(image_bgr)
    return cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)


def inspect_frame_quality(
    image_rgb: np.ndarray,
    config: PreprocessConfig = PreprocessConfig(),
) -> FrameQuality:
    _validate_color_image(image_rgb)
    gray = cv2.cvtColor(image_rgb, cv2.COLOR_RGB2GRAY)
    variance = float(np.var(gray.astype(np.float32)))
    white_fraction = float(np.mean(gray >= config.white_level))
    reasons: list[str] = []
    if variance < config.minimum_variance:
        reasons.append(
            f"pixel variance {variance:.3f} is below {config.minimum_variance:.3f}"
        )
    if white_fraction > config.maximum_white_fraction:
        reasons.append(
            f"white fraction {white_fraction:.4f} exceeds "
            f"{config.maximum_white_fraction:.4f}"
        )
    return FrameQuality(variance, white_fraction, tuple(reasons))


def letterbox_transform(
    image_shape: tuple[int, ...],
    target_size: int,
    *,
    target_height: int | None = None,
    target_width: int | None = None,
) -> SpatialTransform:
    dst_h = target_height if target_height is not None else target_size
    dst_w = target_width if target_width is not None else target_size
    if dst_h < 1 or dst_w < 1:
        raise ValueError("target dimensions must be positive")
    if len(image_shape) < 2:
        raise ValueError("image shape must include height and width")
    height, width = int(image_shape[0]), int(image_shape[1])
    if height < 1 or width < 1:
        raise ValueError("image height and width must be positive")
    scale = min(dst_w / width, dst_h / height)
    resized_width = min(dst_w, max(1, round(width * scale)))
    resized_height = min(dst_h, max(1, round(height * scale)))
    return SpatialTransform(
        original_height=height,
        original_width=width,
        target_size=max(dst_h, dst_w),
        resized_height=resized_height,
        resized_width=resized_width,
        pad_top=(dst_h - resized_height) // 2,
        pad_left=(dst_w - resized_width) // 2,
        target_height=dst_h,
        target_width=dst_w,
    )


def letterbox_image(
    image_rgb: np.ndarray,
    transform: SpatialTransform,
    *,
    pad_value: int = 0,
) -> np.ndarray:
    _validate_color_image(image_rgb)
    _validate_transform_source(image_rgb.shape, transform)
    resized = cv2.resize(
        image_rgb,
        (transform.resized_width, transform.resized_height),
        interpolation=cv2.INTER_LINEAR,
    )
    canvas = np.full(
        (transform.resolved_height, transform.resolved_width, 3),
        pad_value,
        dtype=np.uint8,
    )
    row_slice = slice(transform.pad_top, transform.pad_top + transform.resized_height)
    column_slice = slice(transform.pad_left, transform.pad_left + transform.resized_width)
    canvas[row_slice, column_slice] = resized
    return canvas


def letterbox_mask(
    mask: np.ndarray,
    transform: SpatialTransform,
    *,
    ignore_value: int = 255,
) -> np.ndarray:
    values = np.asarray(mask)
    if values.ndim != 2:
        raise ValueError("segmentation mask must be two-dimensional")
    _validate_transform_source(values.shape, transform)
    unexpected = set(int(value) for value in np.unique(values)) - {0, 1, ignore_value}
    if unexpected:
        raise ValueError(f"mask contains values outside 0, 1 and {ignore_value}: {sorted(unexpected)}")
    resized = cv2.resize(
        values.astype(np.uint8),
        (transform.resized_width, transform.resized_height),
        interpolation=cv2.INTER_NEAREST,
    )
    canvas = np.full(
        (transform.resolved_height, transform.resolved_width),
        ignore_value,
        dtype=np.uint8,
    )
    row_slice = slice(transform.pad_top, transform.pad_top + transform.resized_height)
    column_slice = slice(transform.pad_left, transform.pad_left + transform.resized_width)
    canvas[row_slice, column_slice] = resized
    return canvas


def normalize_rgb(image_rgb: np.ndarray) -> np.ndarray:
    _validate_color_image(image_rgb)
    # Allocate the serving layout once, then normalize each contiguous plane.
    tensor = image_rgb.transpose(2, 0, 1).astype(np.float32, order="C")[None]
    tensor /= np.float32(255.0)
    tensor -= IMAGENET_MEAN[None, :, None, None]
    tensor /= IMAGENET_STD[None, :, None, None]
    if not np.isfinite(tensor).all():
        raise ValueError("preprocessed tensor contains NaN or infinite values")
    return tensor


def normalize_rgb_unit(image_rgb: np.ndarray) -> np.ndarray:
    """Scale RGB uint8 [0, 255] into contiguous NCHW float32 [0.0, 1.0] for YOLO-seg."""
    _validate_color_image(image_rgb)
    tensor = image_rgb.transpose(2, 0, 1).astype(np.float32, order="C")[None]
    tensor /= np.float32(255.0)
    if not np.isfinite(tensor).all():
        raise ValueError("preprocessed tensor contains NaN or infinite values")
    return tensor


def preprocess_rgb_image(
    image_rgb: np.ndarray,
    config: PreprocessConfig = PreprocessConfig(),
    *,
    reject_degraded: bool = True,
) -> PreprocessedFrame:
    quality = inspect_frame_quality(image_rgb, config)
    if reject_degraded:
        quality.require_usable()
    return prepare_rgb_image(image_rgb, config, quality)


def prepare_rgb_image(
    image_rgb: np.ndarray,
    config: PreprocessConfig,
    quality: FrameQuality,
) -> PreprocessedFrame:
    """Build the serving tensor after frame quality has been evaluated."""
    transform = letterbox_transform(
        image_rgb.shape,
        config.image_size,
        target_height=config.target_height,
        target_width=config.target_width,
    )
    resized = letterbox_image(
        image_rgb,
        transform,
        pad_value=config.image_pad_value,
    )
    tensor = (
        normalize_rgb_unit(resized)
        if config.normalization == "unit"
        else normalize_rgb(resized)
    )
    return PreprocessedFrame(tensor, quality, transform)


def preprocess_bgr_image(
    image_bgr: np.ndarray,
    config: PreprocessConfig = PreprocessConfig(),
    *,
    reject_degraded: bool = True,
) -> PreprocessedFrame:
    return preprocess_rgb_image(
        bgr_to_rgb(image_bgr),
        config,
        reject_degraded=reject_degraded,
    )


def restore_probability_map(
    probability: np.ndarray,
    transform: SpatialTransform,
) -> np.ndarray:
    values = np.asarray(probability, dtype=np.float32)
    if values.ndim != 2 or not np.isfinite(values).all():
        raise ValueError("probability map must be a finite two-dimensional array")
    target = cv2.resize(
        values,
        (transform.resolved_width, transform.resolved_height),
        interpolation=cv2.INTER_LINEAR,
    )
    cropped = target[
        transform.pad_top : transform.pad_top + transform.resized_height,
        transform.pad_left : transform.pad_left + transform.resized_width,
    ]
    restored = cv2.resize(
        cropped,
        (transform.original_width, transform.original_height),
        interpolation=cv2.INTER_LINEAR,
    )
    return np.clip(restored, 0.0, 1.0).astype(np.float32, copy=False)


def denormalize_tensor(tensor: np.ndarray) -> np.ndarray:
    values = np.asarray(tensor, dtype=np.float32)
    if values.shape[:2] == (1, 3):
        values = values[0]
    if values.ndim != 3 or values.shape[0] != 3:
        raise ValueError("normalized tensor must have shape [3,H,W] or [1,3,H,W]")
    rgb = np.transpose(values, (1, 2, 0)) * IMAGENET_STD + IMAGENET_MEAN
    return np.rint(np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8)


def overlay_water_mask(
    tensor: np.ndarray,
    mask: np.ndarray,
    *,
    alpha: float = 0.4,
) -> np.ndarray:
    if not 0.0 <= alpha <= 1.0:
        raise ValueError("overlay alpha must be between zero and one")
    rgb = denormalize_tensor(tensor)
    labels = np.asarray(mask)
    if labels.shape != rgb.shape[:2]:
        raise ValueError("overlay mask and image must have equal spatial shape")
    unexpected = set(int(value) for value in np.unique(labels)) - {0, 1, 255}
    if unexpected:
        raise ValueError(f"overlay mask contains unexpected values: {sorted(unexpected)}")
    water = labels == 1
    color = np.zeros_like(rgb)
    color[..., 0] = 255
    result = rgb.astype(np.float32)
    result[water] = (1.0 - alpha) * result[water] + alpha * color[water]
    return np.rint(result).astype(np.uint8)


def augment_training_pair(
    image_rgb: np.ndarray,
    mask: np.ndarray,
    config: AugmentationConfig,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray]:
    _validate_color_image(image_rgb)
    labels = np.asarray(mask, dtype=np.uint8)
    if labels.shape != image_rgb.shape[:2]:
        raise ValueError("training image and mask must have equal spatial shape")
    image = image_rgb.copy()
    labels = labels.copy()
    if rng.random() < config.horizontal_flip_probability:
        image = cv2.flip(image, 1)
        labels = cv2.flip(labels, 1)

    working = image.astype(np.float32) / 255.0
    if config.contrast > 0:
        contrast = rng.uniform(1.0 - config.contrast, 1.0 + config.contrast)
        working = (working - 0.5) * contrast + 0.5
    if config.brightness > 0:
        working += rng.uniform(-config.brightness, config.brightness)
    if config.gaussian_noise_std > 0:
        working += rng.normal(0.0, config.gaussian_noise_std, working.shape).astype(
            np.float32
        )
    if rng.random() < config.sun_glint_probability:
        working = _apply_sun_glint(working, rng)
    if rng.random() < config.shadow_probability:
        working = _apply_shadow(working, rng)
    return np.rint(np.clip(working, 0.0, 1.0) * 255.0).astype(np.uint8), labels


def _apply_sun_glint(
    image: np.ndarray,
    rng: np.random.Generator,
) -> np.ndarray:
    height, width = image.shape[:2]
    center_x = rng.uniform(0.15 * width, 0.85 * width)
    center_y = rng.uniform(0.15 * height, 0.85 * height)
    radius_x = max(1.0, rng.uniform(0.08 * width, 0.25 * width))
    radius_y = max(1.0, rng.uniform(0.04 * height, 0.16 * height))
    y_coordinates, x_coordinates = np.ogrid[:height, :width]
    distance = (
        ((x_coordinates - center_x) / radius_x) ** 2
        + ((y_coordinates - center_y) / radius_y) ** 2
    )
    strength = rng.uniform(0.15, 0.35) * np.exp(-0.5 * distance)
    return image * (1.0 - strength[..., None]) + strength[..., None]


def _apply_shadow(
    image: np.ndarray,
    rng: np.random.Generator,
) -> np.ndarray:
    height, width = image.shape[:2]
    maximum_x = max(0, width - 1)
    polygon = np.asarray(
        [
            [round(rng.uniform(0.0, 0.4) * maximum_x), 0],
            [round(rng.uniform(0.6, 1.0) * maximum_x), 0],
            [round(rng.uniform(0.6, 1.0) * maximum_x), height - 1],
            [round(rng.uniform(0.0, 0.4) * maximum_x), height - 1],
        ],
        dtype=np.int32,
    )
    shadow_mask = np.zeros((height, width), dtype=np.uint8)
    cv2.fillPoly(shadow_mask, [polygon], 1)
    factor = np.float32(rng.uniform(0.55, 0.80))
    result = image.copy()
    result[shadow_mask.astype(bool)] *= factor
    return result


def _validate_color_image(image: np.ndarray) -> None:
    values = np.asarray(image)
    if values.ndim != 3 or values.shape[2] != 3 or values.dtype != np.uint8:
        raise ValueError("color image must be a uint8 array with shape [H,W,3]")
    if values.shape[0] < 1 or values.shape[1] < 1:
        raise ValueError("color image must not be empty")


def _validate_transform_source(
    shape: tuple[int, ...],
    transform: SpatialTransform,
) -> None:
    if tuple(shape[:2]) != (transform.original_height, transform.original_width):
        raise ValueError("spatial transform does not match source dimensions")