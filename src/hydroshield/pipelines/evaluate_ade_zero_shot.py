from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Mapping

import torch
import torch.nn.functional as functional
import yaml
from torch.utils.data import DataLoader

from hydroshield.data_contract import DataContract
from hydroshield.device import choose_device
from hydroshield.evaluation.evaluator import EvaluationAccumulator
from hydroshield.manifest import audit_manifest, read_manifest
from hydroshield.pipelines.train_segformer_mvp import ManifestSegmentationDataset


def _normalized_label(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def resolve_water_class_ids(
    id2label: Mapping[int | str, str],
    requested_labels: list[str],
) -> dict[int, str]:
    available = {
        _normalized_label(label): (int(class_id), str(label))
        for class_id, label in id2label.items()
    }
    requested = [_normalized_label(label) for label in requested_labels]
    missing = sorted(label for label in requested if label not in available)
    if missing:
        raise ValueError(
            f"ADE water labels are absent from checkpoint id2label: {missing}"
        )
    return {available[label][0]: available[label][1] for label in requested}


def _load_settings(path: Path) -> dict[str, Any]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    settings = payload.get("zero_shot", {})
    required = {"checkpoint", "samples_per_dataset", "datasets", "ade_water_labels"}
    missing = sorted(required - set(settings))
    if missing:
        raise ValueError(f"zero_shot config is missing keys: {missing}")
    return settings


def run_zero_shot(
    manifest_path: Path,
    contract_path: Path,
    config_path: Path,
    *,
    device_name: str = "auto",
) -> dict[str, Any]:
    settings = _load_settings(config_path)
    if settings.get("decision_rule", "mapped_argmax") != "mapped_argmax":
        raise ValueError("only the auditable mapped_argmax decision rule is supported")
    contract = DataContract.from_yaml(contract_path)
    audit = audit_manifest(
        manifest_path,
        contract,
        check_files=True,
        check_duplicates=True,
    )
    if not audit.ok:
        raise ValueError(f"manifest audit failed: {audit.to_dict()}")
    device = choose_device(device_name)
    if device.type != "cuda":
        raise RuntimeError("the 200-image zero-shot benchmark must run on Kaggle CUDA")
    try:
        from transformers import AutoModelForSemanticSegmentation
    except ImportError as exc:
        raise RuntimeError("transformers is required for the ADE zero-shot benchmark") from exc
    model = AutoModelForSemanticSegmentation.from_pretrained(
        str(settings["checkpoint"])
    ).to(device).eval()
    water_classes = resolve_water_class_ids(
        model.config.id2label,
        [str(value) for value in settings["ade_water_labels"]],
    )
    water_ids = torch.as_tensor(sorted(water_classes), dtype=torch.long, device=device)

    frame = read_manifest(manifest_path)
    image_frame = frame[frame["modality"].eq("image")]
    sample_count = int(settings["samples_per_dataset"])
    evaluation_split = str(settings.get("evaluation_split", "test"))
    if evaluation_split not in contract.allowed_splits - {"train"}:
        raise ValueError("zero-shot evaluation_split must be calibration or test")
    dataset_reports: dict[str, Any] = {}
    observed_logit_shapes: set[tuple[int, ...]] = set()
    for dataset_name in [str(value) for value in settings["datasets"]]:
        source_rows = image_frame[image_frame["dataset"].eq(dataset_name)]
        eligible = source_rows[source_rows["split"].eq(evaluation_split)]
        if len(eligible) < sample_count:
            raise ValueError(
                f"dataset {dataset_name!r} has {len(eligible)} eligible held-out rows; "
                f"{sample_count} are required"
            )
        selected = eligible.sample(n=sample_count, random_state=20261126)
        dataset = ManifestSegmentationDataset(
            selected,
            manifest_path,
            contract,
            image_size=512,
            augment=False,
            seed=20261126,
        )
        loader = DataLoader(dataset, batch_size=4, shuffle=False, num_workers=2)
        accumulator = EvaluationAccumulator(boundary_tolerance=3)
        with torch.inference_mode():
            for batch in loader:
                labels = batch["labels"]
                logits = model(pixel_values=batch["pixel_values"].to(device)).logits
                observed_logit_shapes.add(tuple(int(value) for value in logits.shape[1:]))
                logits = functional.interpolate(
                    logits,
                    size=labels.shape[-2:],
                    mode="bilinear",
                    align_corners=False,
                )
                probabilities = torch.softmax(logits, dim=1)
                water_probability = probabilities.index_select(1, water_ids).sum(dim=1)
                ade_prediction = torch.argmax(probabilities, dim=1)
                prediction = torch.isin(ade_prediction, water_ids).to(torch.uint8)
                for index, sample_id in enumerate(batch["sample_id"]):
                    accumulator.add(
                        str(sample_id),
                        labels[index].numpy(),
                        prediction[index].cpu().numpy(),
                        water_probability=water_probability[index].cpu().numpy(),
                    )
        dataset_reports[dataset_name] = accumulator.to_dict()
    return {
        "checkpoint": settings["checkpoint"],
        "resolved_checkpoint_revision": getattr(model.config, "_commit_hash", None),
        "device": str(device),
        "decision_rule": "mapped_argmax",
        "water_classes": {str(key): value for key, value in water_classes.items()},
        "raw_logit_shapes_without_batch": [list(shape) for shape in sorted(observed_logit_shapes)],
        "samples_per_dataset": sample_count,
        "evaluation_split": evaluation_split,
        "datasets": dataset_reports,
        "limitations": [
            "public-dataset domain benchmark only",
            "MaSTr1325 and FloodNet results are not pooled",
            "no target fixed-camera validity claim",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate ADE SegFormer as a mapped zero-shot baseline")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=["auto", "cuda"], default="auto")
    args = parser.parse_args()
    report = run_zero_shot(
        args.manifest,
        args.contract,
        args.config,
        device_name=args.device,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = {
        name: values["summary"] for name, values in report["datasets"].items()
    }
    print(json.dumps(summary, indent=2))
    print(f"Wrote zero-shot report to {args.output}")


if __name__ == "__main__":
    main()
