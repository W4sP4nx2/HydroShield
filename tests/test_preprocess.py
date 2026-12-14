from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.app.vision.preprocess import (
    AugmentationConfig,
    IMAGENET_MEAN,
    IMAGENET_STD,
    PreprocessConfig,
    SensorDegradedError,
    augment_training_pair,
    bgr_to_rgb,
    denormalize_tensor,
    inspect_frame_quality,
    letterbox_mask,
    normalize_rgb,
    overlay_water_mask,
    preprocess_bgr_image,
    read_bgr_image,
    restore_probability_map,
)


def checkerboard(height: int = 10, width: int = 20) -> np.ndarray:
    pattern = (np.indices((height, width)).sum(axis=0) % 2 * 255).astype(np.uint8)
    return np.stack([pattern, np.roll(pattern, 1, axis=1), pattern], axis=2)


def test_bgr_to_rgb_swaps_red_and_blue_once() -> None:
    bgr = np.asarray([[[255, 20, 10]]], dtype=np.uint8)
    rgb = bgr_to_rgb(bgr)
    np.testing.assert_array_equal(rgb, [[[10, 20, 255]]])


def test_tensor_and_mask_invariants_use_letterbox_and_nearest_neighbor() -> None:
    image_bgr = checkerboard()
    prepared = preprocess_bgr_image(
        image_bgr,
        PreprocessConfig(image_size=16),
    )
    mask = np.zeros((10, 20), dtype=np.uint8)
    mask[:, 10:] = 1
    resized_mask = letterbox_mask(mask, prepared.transform)
    assert prepared.tensor.shape == (1, 3, 16, 16)
    assert prepared.tensor.dtype == np.float32
    assert np.isfinite(prepared.tensor).all()
    assert float(prepared.tensor.min()) >= -2.5
    assert float(prepared.tensor.max()) <= 2.7
    assert set(np.unique(resized_mask)) == {0, 1, 255}
    assert set(np.unique(resized_mask[resized_mask != 255])) == {0, 1}


@pytest.mark.parametrize("layout", ["interleaved", "planar", "strided"])
def test_normalization_preserves_exact_values_across_layouts(layout: str) -> None:
    values = np.arange(256, dtype=np.uint8).reshape(16, 16)
    rgb = np.stack((values, np.flipud(values), np.fliplr(values)), axis=-1)
    if layout == "planar":
        rgb = np.ascontiguousarray(rgb.transpose(2, 0, 1)).transpose(1, 2, 0)
    elif layout == "strided":
        rgb = rgb[::-2, 1::2]
    original = rgb.copy()
    rgb.setflags(write=False)

    scaled = rgb.astype(np.float32) / np.float32(255.0)
    reference = ((scaled - IMAGENET_MEAN) / IMAGENET_STD).transpose(2, 0, 1)[None]
    tensor = normalize_rgb(rgb)

    assert tensor.flags.c_contiguous
    np.testing.assert_array_equal(
        tensor.view(np.uint32), np.ascontiguousarray(reference).view(np.uint32)
    )
    np.testing.assert_array_equal(rgb, original)


def test_reverse_normalization_recovers_letterboxed_rgb() -> None:
    bgr = checkerboard()
    prepared = preprocess_bgr_image(bgr, PreprocessConfig(image_size=16))
    recovered = denormalize_tensor(prepared.tensor)
    assert recovered.shape == (16, 16, 3)
    # Letterbox padding is black and the center contains interpolated image data.
    assert np.all(recovered[: prepared.transform.pad_top] == 0)
    assert recovered[8].max() > 0


def test_low_variance_and_blown_white_frames_are_degraded() -> None:
    config = PreprocessConfig()
    black_quality = inspect_frame_quality(np.zeros((12, 12, 3), dtype=np.uint8), config)
    white = np.full((12, 12, 3), 255, dtype=np.uint8)
    white_quality = inspect_frame_quality(white, config)
    assert black_quality.degraded
    assert any("variance" in reason for reason in black_quality.degraded_reasons)
    assert white_quality.degraded
    assert white_quality.white_fraction == 1.0
    with pytest.raises(SensorDegradedError) as error:
        preprocess_bgr_image(white, config)
    assert error.value.quality == white_quality
    assert str(error.value) == "; ".join(white_quality.degraded_reasons)
    prepared = preprocess_bgr_image(white, config, reject_degraded=False)
    assert prepared.quality == white_quality
    assert prepared.tensor.shape == (1, 3, config.image_size, config.image_size)


def test_corrupt_frame_is_reported_as_sensor_degraded(tmp_path: Path) -> None:
    path = tmp_path / "corrupt.jpg"
    path.write_bytes(b"not an image")
    with pytest.raises(SensorDegradedError, match="cannot be decoded"):
        read_bgr_image(path)


def test_probability_restore_removes_letterbox_padding() -> None:
    prepared = preprocess_bgr_image(checkerboard(), PreprocessConfig(image_size=16))
    probability = np.ones((4, 4), dtype=np.float32)
    restored = restore_probability_map(probability, prepared.transform)
    assert restored.shape == (10, 20)
    np.testing.assert_allclose(restored, 1.0)


def test_training_augmentations_change_image_but_preserve_mask_labels() -> None:
    rgb = cv2.cvtColor(checkerboard(), cv2.COLOR_BGR2RGB)
    mask = np.zeros(rgb.shape[:2], dtype=np.uint8)
    mask[:, :5] = 1
    augmented, augmented_mask = augment_training_pair(
        rgb,
        mask,
        AugmentationConfig(
            horizontal_flip_probability=1.0,
            brightness=0.15,
            contrast=0.15,
            sun_glint_probability=1.0,
            shadow_probability=1.0,
        ),
        np.random.default_rng(11),
    )
    assert not np.array_equal(augmented, rgb)
    np.testing.assert_array_equal(augmented_mask, cv2.flip(mask, 1))
    assert set(np.unique(augmented_mask)) == {0, 1}


def test_reverse_normalized_overlay_marks_only_water_pixels() -> None:
    prepared = preprocess_bgr_image(checkerboard(), PreprocessConfig(image_size=16))
    mask = np.zeros((16, 16), dtype=np.uint8)
    mask[8:, :] = 1
    original = denormalize_tensor(prepared.tensor)
    overlay = overlay_water_mask(prepared.tensor, mask, alpha=0.5)
    np.testing.assert_array_equal(overlay[:8], original[:8])
    assert np.any(overlay[8:, :, 0] > original[8:, :, 0])
