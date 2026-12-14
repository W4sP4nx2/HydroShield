"""Pinned RGB reference. The supervised two-class trainer has its own release gates."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from hydroshield.evaluation.photi_lakeice_ade20k import (
    CHECKPOINT,
    REVISION,
    WATER_CLASSES,
    _natural_open_water,
    _verified_model_files,
)


class PublishedSegFormer:
    """Run the original 150-class network and map natural water back to input pixels."""

    checkpoint = CHECKPOINT
    revision = REVISION

    def __init__(self, model_dir: Path):
        from transformers import (
            SegformerForSemanticSegmentation,
            SegformerImageProcessor,
        )

        with TemporaryDirectory(prefix="hs-segformer-") as directory:
            snapshot = Path(directory)
            _verified_model_files(model_dir, snapshot)
            self.processor = SegformerImageProcessor.from_pretrained(
                snapshot, local_files_only=True
            )
            self.model = SegformerForSemanticSegmentation.from_pretrained(
                snapshot, local_files_only=True, use_safetensors=True
            ).eval()
        labels = self.model.config.id2label
        if len(labels) != 150 or any(labels.get(i) != name for i, name in WATER_CLASSES.items()):
            raise ValueError("unexpected SegFormer class mapping")

    def predict(self, image: bytes) -> np.ndarray:
        import torch

        with Image.open(BytesIO(image)) as frame:
            shape = (frame.height, frame.width)
            inputs = self.processor(images=frame.convert("RGB"), return_tensors="pt")
        with torch.inference_mode():
            output = self.model(**inputs)
            if not torch.isfinite(output.logits).all():
                raise ValueError("non-finite segmentation logits")
            (labels,) = self.processor.post_process_semantic_segmentation(
                output, target_sizes=[shape]
            )
        return _natural_open_water(labels.numpy())
