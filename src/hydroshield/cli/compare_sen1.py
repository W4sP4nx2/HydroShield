"""Score the trained versions and MNDWI on the same test images again, and say how sure the comparison is. No training."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from safetensors.torch import load_file

from hydroshield.cli.finetune_sen1 import ARMS, for_apple_gpu, load, masks, network
from hydroshield.evaluation.intervals import image_intervals, paired, spread
from hydroshield.pipelines.sen1_optical import save


def image_counts(found: np.ndarray, label: np.ndarray) -> list[int]:
    """True positive, false positive and false negative pixels. Pixels without a label don't count."""
    water, said = label == 1, (found == 1) & (label != 255)
    return [int((said & water).sum()), int((said & ~water).sum()), int((~said & water).sum())]


def best_threshold(index: np.ndarray, labels: np.ndarray) -> float:
    """The MNDWI limit with the best pooled IoU on the validation images. The usual limit is 0."""
    known, water = labels != 255, labels == 1
    tried = [round(-.3 + step * .02, 2) for step in range(31)]
    return max(tried, key=lambda limit: ((index > limit) & water).sum() / (((index > limit) & known) | water).sum())


def main(run: Path, raw: Path, external: Path, base: Path, out: Path, device: str, earlier: Path | None) -> dict:
    report = json.loads((run / "report.json").read_bytes())
    weights = {arm.name: (arm, run / f"{arm.name}.safetensors") for arm in ARMS if (run / f"{arm.name}.safetensors").exists()}
    if earlier:
        weights["small, 85 images"] = (ARMS[0], earlier / "small.safetensors")
    models = {}
    for name, (arm, path) in weights.items():
        model = for_apple_gpu(network(base, arm.indices))
        model.load_state_dict(load_file(path))
        models[name] = (arm, model.to(device))
    images, labels = load((external, raw), report["ids"]["validation"])
    limit = best_threshold(images[:, 4].float().numpy(), labels.numpy())
    del images, labels
    result = {"mndwi_limit_tuned_on_validation": limit, "chosen_on_validation": report["counts"], "counts": ["true positive", "false positive", "false negative"], "tests": {}}
    for test, keys in report["ids"]["tests"].items():
        images, labels = load((external, raw), keys)
        found = {"MNDWI": (images[:, 4] > 0).numpy(), "MNDWI, tuned limit": (images[:, 4] > limit).numpy()}
        for name, (arm, model) in models.items():
            if name in report["arms"] or test != "Official test":  # The 85-image version learned from some of those images.
                found[name] = masks(model, images, arm, device).numpy()
        rows = {name: [image_counts(mask, label) for mask, label in zip(item, labels.numpy(), strict=True)] for name, item in found.items()}
        result["tests"][test] = {
            "images": keys, "rows": rows,
            "scores": {name: image_intervals(np.array(item)) for name, item in rows.items()},
            "spread": {name: spread(np.array(item)) for name, item in rows.items()},
            "against_mndwi": {name: paired(np.array(item), np.array(rows["MNDWI"])) for name, item in rows.items() if name != "MNDWI"},
            "against_tuned_mndwi": paired(np.array(rows[report["counts"]]), np.array(rows["MNDWI, tuned limit"]))}
    save(out, result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "raw", "external", "base", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--earlier", type=Path)
    parser.add_argument("--device", default="mps", choices=("mps", "cpu", "cuda"))
    for test, part in main(**vars(parser.parse_args()))["tests"].items():
        for method, item in part["scores"].items():
            print(test, method, {name: "{value:.4f} [{low:.4f}, {high:.4f}]".format(**score) for name, score in item.items()})
        for method, item in part["against_mndwi"].items():
            print("  ", method, "minus MNDWI", {name: round(value, 5) for name, value in item.items()})
