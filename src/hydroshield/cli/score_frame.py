"""Score one RGB frame with its reference mask. No requests or model downloads."""

import argparse
import json
import tarfile
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from hydroshield.evaluation.binary_score import score_counts, score_pixels
from hydroshield.evaluation.photi_lakeice_baselines import (
    _fixed_members,
    _water_mask,
    verified_archive,
    verified_pairs,
)
from hydroshield.evaluation.photi_lakeice_onnx_reference import REFERENCE_SHA256
from hydroshield.models.segformer import PublishedSegFormer


def select_frame(labels: dict):
    # Choose before any model execution. Both labels must be visible.
    for key in sorted(labels):
        with Image.open(BytesIO(labels[key])) as im:
            truth, _ = _water_mask(im)
        if truth is not None:
            valid = int((truth != 255).sum())
            water = int((truth == 1).sum())
            if valid and min(water, valid - water) * 10 >= valid:
                return key, truth
    raise ValueError("no scored frame has at least 10% of each class")


def photi_example(archive: Path):
    with verified_archive(archive) as stream:
        images, labels = verified_pairs(stream)
        key, truth = select_frame(labels)
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r|xz") as tar:
            for current, _, data in _fixed_members(tar, "Data"):
                if current == key:
                    if sha256(data).hexdigest() != images[key]:
                        raise ValueError("source frame changed after inventory")
                    return "/".join(key), data, truth
    raise ValueError("verified image missing")


def pooled_reference(path: Path) -> dict:
    data = path.read_bytes()
    if sha256(data).hexdigest() != REFERENCE_SHA256:
        raise ValueError("expected the pinned Photi reference report")
    record = json.loads(data)
    pooled = record["pooled"]
    if record["model"]["revision"] != PublishedSegFormer.revision:
        raise ValueError("unexpected reference revision")
    return {
        "receipt_sha256": REFERENCE_SHA256,
        "frames": pooled["scored_frames"],
        **score_counts(pooled["rules"]["model"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--photi-archive", type=Path)
    inputs.add_argument("--image", type=Path)
    parser.add_argument(
        "--mask", type=Path, help="Aligned single-channel labels 0, 1 or 255 (ignore)"
    )
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--reference", type=Path, help="Optional pinned aggregate Photi receipt")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if bool(args.image) != bool(args.mask):
        parser.error("--image and --mask must be provided together")
    if args.output.exists() or args.output.is_symlink():
        parser.error("choose a new output directory")
    if args.photi_archive:
        name, data, truth = photi_example(args.photi_archive)
    else:
        name, data = args.image.name, args.image.read_bytes()
        with Image.open(args.mask) as im:
            truth = np.asarray(im)
    report = {
        "checkpoint": PublishedSegFormer.checkpoint,
        "revision": PublishedSegFormer.revision,
        "input": name,
        "image_sha256": sha256(data).hexdigest(),
        "deployment_authorized": False,
    }
    if args.reference:
        report["photi_pooled"] = pooled_reference(args.reference)
    prediction = PublishedSegFormer(args.model_dir).predict(data)
    report["single_input"] = score_pixels(truth, prediction)
    result = json.dumps(report, allow_nan=False, indent=2)
    args.output.mkdir(parents=True, exist_ok=False)
    with Image.open(BytesIO(data)) as frame:
        frame.convert("RGB").save(args.output / "input.png")
    Image.fromarray(truth.astype("uint8")).save(args.output / "reference.png")
    Image.fromarray(prediction.astype("uint8")).save(args.output / "prediction.png")
    (args.output / "scores.json").write_text(result + "\n")
    print(result)


if __name__ == "__main__":
    main()
