from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from PIL import Image
from torch.utils.data import DataLoader, Dataset

from hydroshield.models.backbones import build_torchvision_backbone, flatten_features
from hydroshield.device import choose_device

REQUIRED_COLUMNS = {"image_path", "label", "group", "split"}


class ManifestImages(Dataset):
    def __init__(
        self,
        frame: pd.DataFrame,
        root: Path,
        transform: Callable[[Image.Image], torch.Tensor],
    ) -> None:
        self.frame = frame.reset_index(drop=True)
        self.root = root
        self.transform = transform

    def __len__(self) -> int:
        return len(self.frame)

    def __getitem__(self, index: int) -> torch.Tensor:
        relative = Path(str(self.frame.iloc[index]["image_path"]))
        path = relative if relative.is_absolute() else self.root / relative
        with Image.open(path) as image:
            rgb = image.convert("RGB")
            return self.transform(rgb)


def validate_manifest(frame: pd.DataFrame) -> None:
    missing = REQUIRED_COLUMNS - set(frame.columns)
    if missing:
        raise ValueError(f"manifest is missing columns: {sorted(missing)}")
    if frame.empty:
        raise ValueError("manifest has no rows")
    allowed_splits = {"train", "val", "test"}
    unexpected = set(frame["split"].astype(str)) - allowed_splits
    if unexpected:
        raise ValueError(f"unexpected split values: {sorted(unexpected)}")

    group_splits = frame.groupby("group")["split"].nunique()
    leaking = group_splits[group_splits > 1].index.astype(str).tolist()
    if leaking:
        raise ValueError(f"groups occur in multiple splits: {leaking[:10]}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Cache frozen image embeddings")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--model", default="facebook/dinov2-small")
    parser.add_argument(
        "--image-size",
        type=int,
        default=224,
        help="square input size for torchvision:* models",
    )
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument(
        "--device", default="auto", choices=["auto", "cpu", "mps", "cuda"]
    )
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.batch_size < 1:
        raise ValueError("batch size must be at least 1")

    frame = pd.read_csv(args.manifest, dtype=str)
    validate_manifest(frame)
    root = args.manifest.parent
    missing_paths = []
    for value in frame["image_path"]:
        path = Path(value)
        resolved = path if path.is_absolute() else root / path
        if not resolved.is_file():
            missing_paths.append(str(resolved))
    if missing_paths:
        raise FileNotFoundError(f"missing image files: {missing_paths[:10]}")

    device = choose_device(args.device)
    print(f"Loading {args.model} on {device}")
    if args.model.startswith("torchvision:"):
        from torchvision import transforms

        backbone_name = args.model.split(":", maxsplit=1)[1]
        bundle = build_torchvision_backbone(backbone_name, pretrained=True)
        model = bundle.model.to(device).eval()
        transform = transforms.Compose(
            [
                transforms.Resize((args.image_size, args.image_size)),
                transforms.ToTensor(),
                transforms.Normalize(
                    mean=[0.485, 0.456, 0.406],
                    std=[0.229, 0.224, 0.225],
                ),
            ]
        )
        model_family = "torchvision"
    else:
        try:
            from transformers import AutoImageProcessor, AutoModel
        except ImportError as exc:
            raise SystemExit("transformers is missing; run: uv pip install -e .") from exc
        processor = AutoImageProcessor.from_pretrained(args.model)
        model = AutoModel.from_pretrained(args.model).to(device).eval()

        def transform(image: Image.Image) -> torch.Tensor:
            encoded = processor(images=image, return_tensors="pt")
            return encoded["pixel_values"].squeeze(0)

        model_family = "transformers"

    dataset = ManifestImages(frame, root=root, transform=transform)
    loader = DataLoader(dataset, batch_size=args.batch_size, shuffle=False)

    batches: list[np.ndarray] = []
    with torch.inference_mode():
        for pixel_values in loader:
            inputs = pixel_values.to(device)
            if model_family == "torchvision":
                vectors = flatten_features(model(inputs))
            else:
                outputs = model(pixel_values=inputs)
                vectors = outputs.last_hidden_state[:, 0]
            vectors = torch.nn.functional.normalize(vectors.float(), dim=1)
            batches.append(vectors.cpu().numpy().astype(np.float32))

    embeddings = np.concatenate(batches, axis=0)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        args.output,
        embeddings=embeddings,
        label=frame["label"].to_numpy(dtype=str),
        split=frame["split"].to_numpy(dtype=str),
        group=frame["group"].to_numpy(dtype=str),
        image_path=frame["image_path"].to_numpy(dtype=str),
        model=np.asarray(args.model),
    )
    print(f"Saved {embeddings.shape} embeddings to {args.output}")


if __name__ == "__main__":
    main()
