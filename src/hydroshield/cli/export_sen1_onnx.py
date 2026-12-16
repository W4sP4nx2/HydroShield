"""Export the trained satellite LoRA model to ONNX and prove it repeats the held-out result.

Writes a new folder with the model, its model card and two example scenes. Changes no training output.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import onnxruntime
import torch
from safetensors.torch import load_file
from torch.nn import functional as F

from hydroshield.cli.train_sen1 import build, configure
from hydroshield.pipelines.sen1_optical import digest, read_pair, save

COUNTS = ("true_positive", "false_positive", "true_negative", "false_negative")


class WaterMap(torch.nn.Module):
    """Include the training preparation, so a caller only supplies RGB between 0 and 1."""

    def __init__(self, net: torch.nn.Module) -> None:
        super().__init__()
        self.net = net
        self.register_buffer("mean", torch.tensor([.485, .456, .406])[None, :, None, None])
        self.register_buffer("std", torch.tensor([.229, .224, .225])[None, :, None, None])

    def forward(self, rgb: torch.Tensor) -> torch.Tensor:
        logits = self.net((F.avg_pool2d(rgb, 2) - self.mean) / self.std).logits
        return F.interpolate(logits, (512, 512), mode="bilinear", align_corners=False)


def counts(prediction: np.ndarray, label: np.ndarray) -> dict[str, int]:
    valid, water = label != 255, label == 1
    return {
        "true_positive": int((prediction & water).sum()),
        "false_positive": int((prediction & valid & ~water).sum()),
        "true_negative": int((~prediction & valid & ~water).sum()),
        "false_negative": int((~prediction & water).sum()),
    }


def iou(total: dict[str, int]) -> float:
    return total["true_positive"] / (total["true_positive"] + total["false_positive"] + total["false_negative"])


def write_scene(raw: Path, key: str, title: str, target: Path) -> None:
    _, label, bands, _ = read_pair(raw, key)
    np.savez_compressed(target, rgb=np.clip(bands[:3], 0, 3000).astype("uint16"), green=bands[1].astype("uint16"),
                        swir=bands[4].astype("uint16"), label=label, title=np.array(title))


def export(raw: Path, base: Path, run: Path, chips: Path, card: Path, out: Path) -> dict:
    configure()
    weights = run / "lora.safetensors"
    if digest(weights) != json.loads((run / "lock.json").read_bytes())["artifacts"][weights.name]:
        raise ValueError("The trained weights differ from the run lock.")
    net = build(base, False)
    net.load_state_dict(load_file(weights))
    model = WaterMap(net).eval()
    out.mkdir(parents=True, exist_ok=False)
    graph = out / "model.onnx"
    torch.onnx.export(model, (torch.rand(1, 3, 512, 512),), graph, input_names=["rgb"], output_names=["logits"],
                      opset_version=18, dynamo=False)
    session = onnxruntime.InferenceSession(graph, providers=["CPUExecutionProvider"])
    with chips.open(newline="") as stream:
        rows = [row for row in csv.DictReader(stream) if row["method"] == "lora"]
    total, expected, changed, largest = dict.fromkeys(COUNTS, 0), dict.fromkeys(COUNTS, 0), 0, 0.0
    for number, row in enumerate(rows):
        rgb, label, *_ = read_pair(raw, row["id"])
        logits = session.run(None, {"rgb": rgb[None]})[0][0]
        found = counts(logits[1] >= logits[0], label)
        for name in COUNTS:
            total[name] += found[name]
            expected[name] += int(row[name])
        changed += abs(found["true_positive"] - int(row["true_positive"])) + abs(
            found["false_positive"] - int(row["false_positive"]))
        if number < 5:
            with torch.inference_mode():
                largest = max(largest, float(np.abs(model(torch.from_numpy(rgb[None])).numpy()[0] - logits).max()))
    if abs(iou(total) - iou(expected)) > 1e-4 or largest > 1e-2:
        raise ValueError(f"ONNX does not repeat the held-out result: {iou(total)} and {largest}")
    (out / "scenes").mkdir()
    scored = [row for row in rows if int(row["true_positive"]) + int(row["false_negative"]) > 2000]
    best = max(scored, key=lambda row: float(row["water_iou"]))
    worst = max(scored, key=lambda row: int(row["false_positive"]))
    write_scene(raw, best["id"], "the model's best match", out / "scenes/SAT-01.npz")
    write_scene(raw, worst["id"], "the model's most false water", out / "scenes/SAT-02.npz")
    (out / "README.md").write_bytes(card.read_bytes())
    result = {
        "name": "segformer-b0-sen1floods11-lora", "status": "RESEARCH_ONLY",
        "sha256": digest(graph), "size_bytes": graph.stat().st_size,
        "weights_sha256": digest(weights), "held_out_images": len(rows),
        "held_out_water_iou": round(iou(total), 4), "index_water_iou": 0.7654,
        "pixels_changed_by_export": changed, "max_logit_difference": largest,
        "scenes": {path.stem: digest(path) for path in sorted((out / "scenes").iterdir())},
    }
    save(out / "manifest.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("raw", "base", "run", "chips", "card", "out"):
        parser.add_argument(name, type=Path)
    print(json.dumps(export(**vars(parser.parse_args())), indent=2))
