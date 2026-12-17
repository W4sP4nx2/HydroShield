"""Train SegFormer-B0 with its encoder unfrozen, and compare it with MNDWI. Local research only.

By default it uses the ADR-019 split: 85 training images from two floods. With --external it uses the official Sen1Floods11 split
of all hand-labelled images. The USA flood stays our own test, so its images are taken out of that training and validation list.

The arms run in turn inside one time budget. Each changes one thing:
  small    three colours, every image shrunk to 256 pixels, as for the LoRA model, but every weight can learn
  crops    three colours at full resolution. It learns from 256-pixel crops, which fit in 8 GB of memory
  indices  the same crops, with NDWI and MNDWI as two extra input channels

The validation images pick the epoch, and the arm that counts. The test images are opened once, after all training has ended.
"""

from __future__ import annotations

import argparse
import copy
import json
import time
from collections import Counter
from pathlib import Path
from typing import NamedTuple

import numpy as np
import torch
from safetensors.torch import load_file, save_file
from torch import nn
from torch.nn import functional as F

from hydroshield.cli.train_sen1 import build, loss_fn
from hydroshield.evaluation.metrics import metrics_from_counts
from hydroshield.evaluation.sentinel_water import _groups, _metrics
from hydroshield.pipelines.sen1_optical import read_pair, save, selected

MEAN, STD = (.485, .456, .406), (.229, .224, .225)  # ImageNet, as in the first weights.
BATCH, SEED, PATIENCE = 8, 42, 20
RATES = {"encoder": 6e-5, "new": 6e-4}  # The new layers learn ten times faster than the trained encoder.
Folders = tuple[Path, ...]
COUNTS = ("true_positive", "false_positive", "true_negative", "false_negative", "valid_pixels")


class Arm(NamedTuple):
    name: str
    indices: bool
    shrink: bool
    share: float  # Of the time budget.


ARMS = (Arm("small", False, True, .2), Arm("crops", False, False, .4), Arm("indices", True, False, .4))
HELD_OUT = "USA"  # ADR-019's test event. No image of it may be used for training or for choosing an epoch.


def water_indices(bands: np.ndarray) -> np.ndarray:
    """NDWI and MNDWI from red, green, blue, near infrared and shortwave infrared. Zero where a pixel is not valid."""
    green, *others = (bands[i].astype("float32") for i in (1, 3, 4))
    return np.stack([(green - other) / np.maximum(green + other, 1) for other in others])


class Split(NamedTuple):
    train: list[str]
    validation: list[str]
    tests: dict[str, list[str]]


def study_split(manifest: Path) -> Split:
    """Two training floods, one for validation and one for the test."""
    saved = json.loads(manifest.read_bytes())
    train, validation, test = ([row["id"] for row in selected(saved, name)] for name in ("train", "validation", "test"))
    return Split(train, validation, {"USA flood": test})


def official_split(folders: Folders, manifest: Path) -> Split:
    """The published chip lists. Images with less than half of their pixels usable are left out, as in the first study."""
    def listed(name: str, held_out: bool) -> list[str]:
        lines = (folders[0] / f"flood_{name}_data.csv").read_text(encoding="utf-8").split()
        keys = [line.split(",")[0].removesuffix("_S1Hand.tif") for line in lines]
        return [key for key in keys if (held_out or not key.startswith(HELD_OUT)) and (pair(folders, key)[1] != 255).mean() >= .5]
    split = Split(listed("train", False), listed("valid", False), {
        **study_split(manifest).tests, "Official test": listed("test", True), "Bolivia flood": listed("bolivia", True)})
    learned = {*split.train, *split.validation}
    if any(key.startswith(HELD_OUT) for key in learned) or any(learned & set(keys) for keys in split.tests.values()):
        raise ValueError("A test image is in the training list.")
    return split


def pair(folders: Folders, key: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One image and its hand-made mask, from the first folder that has it."""
    folder = next(item for item in folders if (item / f"{key}_S2Hand.tif").is_file())
    return read_pair(folder, key)[:3]


def load(folders: Folders, keys: list[str]) -> tuple[torch.Tensor, torch.Tensor]:
    """Colours are normalised as before. The indices already lie between -1 and 1."""
    images, labels = [], []
    for key in keys:
        rgb, label, bands = pair(folders, key)
        colour = (rgb - np.array(MEAN, "float32")[:, None, None]) / np.array(STD, "float32")[:, None, None]
        images.append(torch.from_numpy(np.concatenate([colour, water_indices(bands)])).half())
        labels.append(torch.from_numpy(label))
    return torch.stack(images), torch.stack(labels)


def network(base: Path, indices: bool) -> nn.Module:
    """The published weights with a new two-class layer. Extra channels start from the mean colour filter."""
    model = build(base, False)
    model.requires_grad_(True)
    if indices:
        old = model.segformer.stages[0].patch_embeddings.proj
        new = nn.Conv2d(5, old.out_channels, old.kernel_size, old.stride, old.padding)
        with torch.no_grad():
            new.weight[:, :3], new.bias[:] = old.weight, old.bias
            new.weight[:, 3:] = old.weight.mean(1, keepdim=True)
        model.segformer.stages[0].patch_embeddings.proj = new
        model.config.num_channels = 5
    return model


def for_apple_gpu(model: nn.Module) -> nn.Module:
    """Apple's GPU refuses a convolution whose input or gradient is not one block of memory. Copy those first."""
    def before(_: nn.Module, inputs: tuple) -> tuple:
        return tuple(item.contiguous() for item in inputs)

    def after(_: nn.Module, __: tuple, output: torch.Tensor) -> None:
        if output.requires_grad:
            output.register_hook(lambda gradient: gradient.contiguous())
    for part in model.modules():
        if isinstance(part, (nn.Conv2d, nn.BatchNorm2d)):
            part.register_forward_pre_hook(before)
            part.register_forward_hook(after)
    return model


def augment(image: torch.Tensor, label: torch.Tensor, arm: Arm, rng: np.random.Generator) -> tuple[torch.Tensor, torch.Tensor]:
    """A random crop with a small change of scale, a quarter turn and a flip. The result is always 256 pixels wide."""
    side = int(rng.integers(256, 513) if arm.shrink else rng.integers(192, 385))
    top, left = (int(rng.integers(0, 513 - side)) for _ in range(2))
    image, label = image[:, top:top + side, left:left + side], label[top:top + side, left:left + side]
    image = F.interpolate(image[None].float(), (256, 256), mode="bilinear", align_corners=False, antialias=side > 256)[0]
    label = F.interpolate(label[None, None].float(), (256, 256), mode="nearest")[0, 0].to(torch.uint8)
    turn = int(rng.integers(4))
    image, label = torch.rot90(image, turn, (1, 2)), torch.rot90(label, turn, (0, 1))
    return (image.flip(2), label.flip(1)) if rng.random() < .5 else (image, label)


def predict(model: nn.Module, image: torch.Tensor, arm: Arm) -> torch.Tensor:
    size = image.shape[-2:]
    image = image.float() if arm.indices else image[:, :3].float()
    if arm.shrink and size[0] == 512:
        image = F.avg_pool2d(image, 2)
    return F.interpolate(model(image).logits, size, mode="bilinear", align_corners=False)


@torch.inference_mode()
def masks(model: nn.Module, images: torch.Tensor, arm: Arm, device: str) -> torch.Tensor:
    model.eval()
    return torch.cat([predict(model, part.to(device), arm).argmax(1).to(torch.uint8).cpu() for part in images.split(2)])


def iou(found: torch.Tensor, labels: torch.Tensor) -> float:
    known, water = labels != 255, labels == 1
    return ((found == 1) & water).sum().item() / (((found == 1) & known) | water).sum().item()


def fit(arm: Arm, base: Path, train: tuple, val: tuple, device: str, seconds: float) -> tuple[nn.Module, dict]:
    """Stop when the validation score has not improved for PATIENCE epochs, or when the time is used."""
    started, rng = time.monotonic(), np.random.default_rng(SEED)
    model = for_apple_gpu(network(base, arm.indices)).to(device)
    first = model.segformer.stages[0].patch_embeddings.proj
    new = [*model.decode_head.parameters(), *(first.parameters() if arm.indices else ())]
    known = {id(item) for item in new}
    groups = [{"params": new, "lr": RATES["new"]},
              {"params": [item for item in model.parameters() if id(item) not in known], "lr": RATES["encoder"]}]
    optimiser = torch.optim.AdamW(groups, weight_decay=.01)
    history, best, chosen, state = [], -1., 0, {}
    stopped = "time"
    while time.monotonic() - started < seconds:
        tick, losses = time.monotonic(), []
        model.train()
        for ids in np.array_split(rng.permutation(len(train[0])), len(train[0]) // BATCH):
            pairs = [augment(train[0][i], train[1][i], arm, rng) for i in ids]
            optimiser.zero_grad(set_to_none=True)
            loss = loss_fn(predict(model, torch.stack([p[0] for p in pairs]).to(device), arm), torch.stack([p[1] for p in pairs]).to(device))
            if not torch.isfinite(loss):
                raise ValueError("The loss is not a number.")
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1., error_if_nonfinite=True)
            optimiser.step()
            losses.append(loss.item())
        if device == "mps":
            torch.mps.empty_cache()  # The computer shares this memory with everything else.
        score = iou(masks(model, val[0], arm, device), val[1])
        history.append({"epoch": len(history) + 1, "train_loss": float(np.mean(losses)), "validation_water_iou": score,
                        "seconds": round(time.monotonic() - tick, 1)})
        print(arm.name, history[-1], flush=True)
        if score > best:
            best, chosen = score, len(history)
            state = {name: value.detach().cpu().clone() for name, value in model.state_dict().items()}
        elif len(history) - chosen >= PATIENCE:
            stopped = "no improvement"
            break
    model.load_state_dict(state)
    return model, {"epochs": history, "selected_epoch": chosen, "validation_water_iou": best, "stopped": stopped,
                   "train_water_iou": iou(masks(model, train[0], arm, device), train[1]), "seconds": round(time.monotonic() - started),
                   "trainable_parameters": sum(item.numel() for item in model.parameters())}


def pooled(found: dict[str, torch.Tensor], labels: torch.Tensor, folders: Folders, keys: list[str]) -> dict[str, dict]:
    """The same counts and boundary score as the first study."""
    totals = {}
    groups = [_groups(pair(folders, key)[2], label.numpy()) for key, label in zip(keys, labels, strict=True)]
    for name, guess in found.items():
        chips = [_metrics(label.numpy(), mask.numpy(), group) for label, mask, group in zip(labels, guess, groups, strict=True)]
        counts = Counter()
        for chip in chips:
            counts.update({key: chip[key] for key in COUNTS})
        edges = [chip["boundary_f1"] for chip in chips if chip["boundary_f1"] is not None]
        totals[name] = {**metrics_from_counts(counts), "mean_boundary_f1": float(np.mean(edges)), "chips": len(chips)}
    return totals


def run(raw: Path, base: Path, manifest: Path, out: Path, minutes: float, device: str, external: Path | None = None,
        arms: list[str] | None = None, earlier: Path | None = None, train_only: bool = False) -> dict:
    begun = time.monotonic()
    out.mkdir(parents=True, exist_ok=False)
    torch.manual_seed(SEED)
    folders = (external, raw) if external else (raw,)
    split = official_split(folders, manifest) if external else study_split(manifest)
    train, val = load(folders, split.train), load(folders, split.validation)
    report = {"device": device, "seed": SEED, "batch": BATCH, "learning_rates": RATES, "patience": PATIENCE, "budget_minutes": minutes,
              "images": {"train": len(split.train), "validation": len(split.validation), **{name: len(keys) for name, keys in split.tests.items()}},
              "events": {name: dict(Counter(key.split("_")[0] for key in keys)) for name, keys in (("train", split.train), ("validation", split.validation))},
              "ids": split._asdict(), "arms": {},
              "mndwi_iou": {"train": iou(train[0][:, 4] > 0, train[1]), "validation": iou(val[0][:, 4] > 0, val[1])}}
    models = {}
    chosen = [arm for arm in ARMS if arms is None or arm.name in arms]
    for arm in chosen:
        models[arm], report["arms"][arm.name] = fit(arm, base, train, val, device, arm.share / sum(item.share for item in chosen) * minutes * 60)
        models[arm].cpu()
        save_file({name: value.contiguous() for name, value in models[arm].state_dict().items()}, out / f"{arm.name}.safetensors")
        save(out / "training.json", report)
    report["counts"] = max(report["arms"], key=lambda name: report["arms"][name]["validation_water_iou"])
    save(out / "training.json", report)  # The choice is on disk before a test image is opened.
    del train, val
    if train_only:
        return report
    learned_before: set[str] = set()
    if earlier:  # A run that was trained without opening the test, scored here beside the new one.
        learned_before = set(study_split(manifest).train)
        for arm in ARMS:
            if (weights := earlier / f"{arm.name}.safetensors").is_file():
                old = for_apple_gpu(network(base, arm.indices))
                old.load_state_dict(load_file(weights))
                models[arm._replace(name=f"{arm.name}, earlier run")] = old
    report["tests"] = {}
    for name, keys in split.tests.items():
        images, labels = load(folders, keys)
        found = {"MNDWI": (images[:, 4] > 0).to(torch.uint8)}
        for arm, model in models.items():
            if arm not in ARMS and learned_before & set(keys):
                continue  # The earlier run learned from some of these images, so a score here would flatter it.
            found[arm.name] = masks(model.to(device), images, arm, device)
        report["tests"][name] = pooled(found, labels, folders, keys)
    own = report["tests"]["USA flood"]
    report["beats_mndwi"] = own[report["counts"]]["water_iou"] > own["MNDWI"]["water_iou"]
    report["total_minutes"] = round((time.monotonic() - begun) / 60, 1)
    save(out / "report.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("raw", "base", "manifest", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--external", type=Path, help="a folder with the other Sen1Floods11 images and the four published lists")
    parser.add_argument("--arms", nargs="+", choices=[arm.name for arm in ARMS])
    parser.add_argument("--earlier", type=Path, help="the folder of an earlier run whose test is still unopened")
    parser.add_argument("--train-only", action="store_true", help="leave the test images unopened")
    parser.add_argument("--minutes", type=float, default=40, help="for training. Loading and scoring come on top")
    parser.add_argument("--device", default="mps" if torch.backends.mps.is_available() else "cpu", choices=("mps", "cpu", "cuda"))
    result = run(**vars(parser.parse_args()))
    for test, methods in result.get("tests", {}).items():
        for name, item in methods.items():
            print(f"{test:14} {name:12} IoU {item['water_iou']:.4f}  precision {item['water_precision']:.4f}  recall {item['water_recall']:.4f}")
