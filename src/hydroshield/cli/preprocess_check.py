from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from backend.app.vision.preprocess import (
    PreprocessConfig,
    letterbox_mask,
    overlay_water_mask,
    preprocess_bgr_image,
    read_bgr_image,
)
from hydroshield.data_contract import DataContract
from hydroshield.manifest import load_binary_mask


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify shared preprocessing and write a reverse-normalized overlay"
    )
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--mask", type=Path, required=True)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--overlay", type=Path, required=True)
    parser.add_argument("--image-size", type=int, default=512)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config = PreprocessConfig(image_size=args.image_size)
    image_bgr = read_bgr_image(args.image)
    prepared = preprocess_bgr_image(image_bgr, config)
    contract = DataContract.from_yaml(args.contract)
    if args.dataset not in contract.mask_mappings:
        raise ValueError(f"dataset {args.dataset!r} has no declared mask mapping")
    source_mask = load_binary_mask(args.mask, contract.mask_mappings[args.dataset])
    resized_mask = letterbox_mask(
        source_mask,
        prepared.transform,
        ignore_value=config.mask_ignore_value,
    )
    overlay_rgb = overlay_water_mask(prepared.tensor, resized_mask)
    args.overlay.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(
        str(args.overlay),
        cv2.cvtColor(overlay_rgb, cv2.COLOR_RGB2BGR),
    ):
        raise OSError(f"failed to write overlay to {args.overlay}")

    tensor = prepared.tensor
    valid_mask_values = sorted(
        int(value) for value in np.unique(resized_mask[resized_mask != 255])
    )
    report = {
        "tensor_shape": list(tensor.shape),
        "tensor_dtype": str(tensor.dtype),
        "tensor_min": float(tensor.min()),
        "tensor_max": float(tensor.max()),
        "finite": bool(np.isfinite(tensor).all()),
        "valid_mask_values": valid_mask_values,
        "padding_uses_ignore_255": bool(np.any(resized_mask == 255)),
        "input_variance": prepared.quality.variance,
        "input_white_fraction": prepared.quality.white_fraction,
        "source_channel_order": "BGR",
        "model_channel_order": "RGB",
        "overlay": str(args.overlay),
    }
    expected_shape = [1, 3, args.image_size, args.image_size]
    if report["tensor_shape"] != expected_shape:
        raise RuntimeError(f"unexpected tensor shape: {report['tensor_shape']}")
    if report["tensor_dtype"] != "float32" or not report["finite"]:
        raise RuntimeError("tensor dtype or finite-value invariant failed")
    if report["tensor_min"] < -2.5 or report["tensor_max"] > 2.7:
        raise RuntimeError("normalized tensor is outside the declared ImageNet bounds")
    if not set(valid_mask_values) <= {0, 1}:
        raise RuntimeError("valid mask content is not binary")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
