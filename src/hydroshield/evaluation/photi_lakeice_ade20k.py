"""Score the published SegFormer-B0 ADE20K checkpoint on the fixed Photi cohort."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from .photi_lakeice_baselines import score_pairs, verified_archive, verified_pairs


CHECKPOINT = "nvidia/segformer-b0-finetuned-ade-512-512"
REVISION = "489d5cd81a0b59fab9b7ea758d3548ebe99677da"
MODEL_FILES = {
    "config.json": "eea482dfd58ec2382474247c6ab6035d1399a23fe7c3dcad4cca0cc657cd9fe9",
    "preprocessor_config.json": "dbafe7a959475fb78f817e495f16a8180dd2c4cb8f5dd30ea1d702bb94f5fdd7",
    "model.safetensors": "6ae39addd01de6b1b8bde2cf677d43a5cd733424b8d186de3f95d1c51fee23f9",
}
WATER_CLASSES = {21: "water", 26: "sea", 60: "river", 128: "lake"}


def _verified_model_files(model_dir: Path, snapshot: Path) -> None:
    for name, digest in MODEL_FILES.items():
        data = (model_dir / name).read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Published model file differs from the pinned revision: {name}")
        (snapshot / name).write_bytes(data)


def _natural_open_water(segmentation: np.ndarray) -> np.ndarray:
    return np.isin(segmentation, tuple(WATER_CLASSES))


def evaluate(archive: Path, model_dir: Path, *, threads: int = 4) -> dict:
    import torch
    import transformers
    from transformers import SegformerForSemanticSegmentation, SegformerImageProcessor

    if threads < 1:
        raise ValueError("CPU threads must be positive")
    torch.set_num_threads(threads)
    with TemporaryDirectory(prefix="hydroshield-ade20k-") as directory:
        snapshot = Path(directory)
        _verified_model_files(model_dir, snapshot)
        processor = SegformerImageProcessor.from_pretrained(snapshot, local_files_only=True)
        model = SegformerForSemanticSegmentation.from_pretrained(
            snapshot, local_files_only=True, use_safetensors=True,
        ).eval()
        if model.config.num_labels != 150 or any(
            model.config.id2label.get(key) != name for key, name in WATER_CLASSES.items()
        ):
            raise ValueError("The published ADE20K labels differ from the frozen mapping")

        predictions = 0

        def predict(data: bytes) -> np.ndarray:
            nonlocal predictions
            with Image.open(BytesIO(data)) as frame:
                size = (frame.height, frame.width)
                inputs = processor(images=frame.convert("RGB"), return_tensors="pt")
            with torch.inference_mode():
                outputs = model(**inputs)
                labels, = processor.post_process_semantic_segmentation(outputs, target_sizes=[size])
            predictions += 1
            if predictions % 256 == 0:
                print(f"Scored {predictions} fixed-camera frames.", flush=True)
            return _natural_open_water(labels.numpy())

        with verified_archive(archive) as stream:
            images, labels = verified_pairs(stream)
            report = score_pairs(stream, images, labels, predict)

    if predictions != report["pooled"]["scored_frames"]:
        raise ValueError("Reference predictions and evaluation support differ")
    return {
        **report,
        "evidence_class": "published_model_noncommercial_reference",
        "scope": "Published ADE20K reference on the audited St. Moritz fixed-camera pairs",
        "evaluated_at_utc": datetime.now(UTC).isoformat(),
        "model": {"id": CHECKPOINT, "revision": REVISION, "files_sha256": MODEL_FILES},
        "water_classes": WATER_CLASSES,
        "inference": {
            "device": "CPU",
            "threads": threads,
            "torch": torch.__version__,
            "transformers": transformers.__version__,
            "processor": "Published SegFormer image processor",
            "prediction": "Native-size bilinear logits followed by ADE20K argmax and fixed class mapping",
        },
        "rule_definitions": {
            **report["rule_definitions"],
            "model": "Published ADE20K checkpoint mapped to water, sea, river and lake.",
        },
        "claim_scope": (
            "Published-model research reference on repeated webcam captures at one alpine lake. "
            "The checkpoint and mapping are fixed before scoring. Overlap with original checkpoint "
            "training images is unresolved. Authorized intake-camera evaluation remains pending."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("choose a new output path")
    report = evaluate(args.archive, args.model_dir, threads=args.threads)
    data = (json.dumps(report, indent=2, allow_nan=False) + "\n").encode()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".ade20k-result-", dir=args.output.parent) as directory:
        staged = Path(directory) / args.output.name
        staged.write_bytes(data)
        os.link(staged, args.output)
    print(args.output)


if __name__ == "__main__":
    main()
