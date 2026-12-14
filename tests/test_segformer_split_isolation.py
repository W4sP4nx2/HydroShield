from __future__ import annotations

import builtins
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import sys

import cv2
import numpy as np
import pandas as pd
from PIL import Image
import pytest
import torch
from transformers import SegformerConfig, SegformerForSemanticSegmentation
import yaml

from hydroshield.pipelines import train_segformer_mvp as trainer
from hydroshield.pipelines.colab_cuda_runtime import SYNTHETIC_RESUME_WIDTHS
from hydroshield.pipelines.refreeze_mastr_bundle import refreeze_reviewed_bundle
from hydroshield.run_authorization import REQUIRED_DECISIONS
from test_refreeze_mastr_bundle import _fixture as duplicate_review_fixture


@dataclass(frozen=True)
class FrozenTrainingFixture:
    manifest: Path
    contract: Path
    config: Path
    authorization: Path
    assets: dict[str, set[Path]]


@pytest.fixture
def frozen_training_fixture(tmp_path: Path) -> FrozenTrainingFixture:
    review = duplicate_review_fixture(tmp_path)
    base = review["base"]
    source_manifest = base / "manifest.csv"
    rows = pd.read_csv(source_manifest, dtype=str, keep_default_na=False)
    extra_rows = []
    for index in range(5, 14):
        sample_id = f"{index:04d}"
        image = base / "images" / f"{sample_id}.jpg"
        mask = base / "masks" / f"{sample_id}m.png"
        pixels = np.random.default_rng(index).integers(0, 256, (24, 32, 3), dtype=np.uint8)
        labels = np.zeros((24, 32), dtype=np.uint8)
        labels[8 + index % 8 :, :] = 1
        Image.fromarray(pixels).save(image)
        Image.fromarray(labels).save(mask)
        extra_rows.append({
            **rows.iloc[0].to_dict(),
            "sample_id": sample_id,
            "group_id": f"similarity:singleton-{sample_id}",
            "file_path": image.relative_to(base).as_posix(),
            "content_sha256": sha256(image.read_bytes()).hexdigest(),
            "mask_path": mask.relative_to(base).as_posix(),
            "mask_sha256": sha256(mask.read_bytes()).hexdigest(),
        })
    rows = pd.concat([rows, pd.DataFrame(extra_rows)], ignore_index=True)
    rows["split_rationale"] = "exploratory_similarity_guard_not_capture_independent"
    rows.to_csv(source_manifest, index=False)
    contract = Path(__file__).resolve().parents[1] / "configs/data_contract.yaml"
    bundle = tmp_path / "reviewed-bundle"
    refreeze_reviewed_bundle(
        base_bundle_root=base,
        review_csv=review["review_csv"],
        summary_path=review["summary"],
        decision_path=review["decision"],
        duplicate_review_receipt_path=review["receipt"],
        contract_path=contract,
        output_root=bundle,
    )
    manifest = bundle / "manifest.csv"
    assets = defaultdict(set)
    for row in pd.read_csv(manifest, dtype=str, keep_default_na=False).itertuples():
        assets[row.split].update((bundle / row.file_path, bundle / row.mask_path))

    config = tmp_path / "training.yaml"
    config.write_text(yaml.safe_dump({
        "runtime": {"require_cuda": False},
        "experiment": {
            "evidence_tier": "exploratory_learnability",
            "claim_ceiling": "Generated regression fixture",
        },
        "model_authorization": {
            "status": "external_receipt_required",
            "candidate_revision": "fixture-revision",
        },
        "training": {
            "checkpoint": "synthetic-segformer",
            "image_size": 32,
            "num_workers": 0,
            "lora_rank": 8,
        },
        # The trained fixture exercises the gate's wiring and digest binding.
        "overfit_gate": {"epochs": 1, "batch_size": 10, "target_water_iou": 0.0},
        "warm_training": {"epochs": 1, "batch_size": 2},
    }), encoding="utf-8")
    authorization = tmp_path / "fixture-authorization.json"
    authorization.write_text(json.dumps({
        "authorized": True,
        "dataset": "mastr1325",
        "dataset_revision": "fixture-v1",
        "dataset_license": "CC-BY-4.0",
        "checkpoint": "synthetic-segformer",
        "checkpoint_revision": "fixture-revision",
        "evidence_tier": "exploratory_learnability",
        "intended_use": "noncommercial_public_research_segmentation_learnability",
        "approved_by": "Synthetic test fixture",
        "approved_at": "2026-11-29T00:00:00Z",
        "decision_required": dict.fromkeys(REQUIRED_DECISIONS, True),
    }), encoding="utf-8")
    assert {split: len(paths) for split, paths in assets.items()} == {
        "train": 20, "calibration": 2, "test": 2,
    }
    return FrozenTrainingFixture(manifest, contract, config, authorization, dict(assets))


def _track_binary_reads(
    monkeypatch: pytest.MonkeyPatch, fixture: FrozenTrainingFixture,
) -> set[Path]:
    """Trace actual file reads underneath the hash, Pillow and OpenCV paths."""
    known_assets = set().union(*fixture.assets.values())
    reads: set[Path] = set()

    def record(file):
        if isinstance(file, (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(file))
            if path in known_assets:
                reads.add(path)

    def trace_binary_open(original):
        def traced(file, mode="r", *args, **kwargs):
            if "r" in mode and "b" in mode:
                record(file)
            return original(file, mode, *args, **kwargs)
        return traced

    imread = cv2.imread

    def traced_imread(filename, *args, **kwargs):
        record(filename)
        return imread(filename, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", trace_binary_open(builtins.open))
    monkeypatch.setattr(io, "open", trace_binary_open(io.open))
    monkeypatch.setattr(cv2, "imread", traced_imread)
    return reads


@pytest.fixture
def small_segformer(monkeypatch: pytest.MonkeyPatch):
    def build_model(*args, **kwargs):
        return SegformerForSemanticSegmentation(SegformerConfig(
            num_labels=2,
            depths=[1, 1, 1, 1],
            hidden_sizes=list(SYNTHETIC_RESUME_WIDTHS),
            num_attention_heads=[1, 1, 2, 2],
            decoder_hidden_size=8,
        ))

    monkeypatch.setattr(trainer, "build_binary_model", build_model)
    previous_threads = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        yield
    finally:
        torch.set_num_threads(previous_threads)


def _run_overfit(
    monkeypatch: pytest.MonkeyPatch, fixture: FrozenTrainingFixture, output: Path,
) -> Path:
    monkeypatch.setattr(sys, "argv", [
        "train-segformer", "overfit", "--manifest", str(fixture.manifest),
        "--contract", str(fixture.contract), "--config", str(fixture.config),
        "--authorization", str(fixture.authorization), "--output-dir", str(output),
        "--device", "cpu",
    ])
    trainer.main()
    return output / "overfit_report.json"


def _run_warm(fixture: FrozenTrainingFixture, overfit_report: Path):
    return trainer.run_training(
        fixture.manifest, fixture.contract,
        trainer.TrainSettings.from_yaml(fixture.config, "warm_training"),
        device_name="cpu", authorization_path=fixture.authorization,
        overfit_report_path=overfit_report, training_config_path=fixture.config,
    )


@pytest.mark.parametrize("phase", ("smoke", "overfit", "warm"))
def test_frozen_assets_are_read_by_phase(
    phase, frozen_training_fixture, small_segformer, monkeypatch, tmp_path,
):
    fixture = frozen_training_fixture
    if phase == "warm":
        overfit_report = _run_overfit(monkeypatch, fixture, tmp_path / "overfit")
    reads = _track_binary_reads(monkeypatch, fixture)
    if phase == "smoke":
        smoke = trainer.run_smoke_check(
            fixture.manifest, fixture.contract,
            trainer.TrainSettings.from_yaml(fixture.config, "smoke_test"),
        )
        assert smoke["samples"] == 10
    elif phase == "overfit":
        overfit_report = _run_overfit(monkeypatch, fixture, tmp_path / "overfit")
        overfit = json.loads(overfit_report.read_bytes())
        assert overfit["lora_rank"] == 8
        assert overfit["gate_checks"]["finite_nonzero_gradients"]
        assert overfit["overfit_gate_passed"] is True
    else:
        _, warm = _run_warm(fixture, overfit_report)
        assert warm["lora_rank"] == 8
        assert warm["gate_checks"]["finite_nonzero_gradients"]
        assert warm["test_role_status"] == "sealed_during_training"
        assert warm["test_evaluation"] is None

    expected = fixture.assets["train"].copy()
    if phase == "warm":
        expected.update(fixture.assets["calibration"])
    assert reads == expected


def test_frozen_used_assets_reject_changed_bytes(
    frozen_training_fixture, small_segformer, monkeypatch, tmp_path,
):
    fixture = frozen_training_fixture
    overfit_report = _run_overfit(monkeypatch, fixture, tmp_path / "overfit")

    def run_overfit():
        return trainer.run_training(
            fixture.manifest, fixture.contract,
            trainer.TrainSettings.from_yaml(fixture.config, "overfit_gate"),
            device_name="cpu", overfit_samples=10, authorization_path=fixture.authorization,
        )

    for split, run in (("train", run_overfit), ("calibration", lambda: _run_warm(fixture, overfit_report))):
        assets = fixture.assets[split]
        for path in (min(path for path in assets if path.suffix == ".jpg"),
                     min(path for path in assets if path.suffix == ".png")):
            original = path.read_bytes()
            path.write_bytes(original + b"changed after refreeze")
            try:
                with monkeypatch.context() as scoped_patch:
                    reads = _track_binary_reads(scoped_patch, fixture)
                    with pytest.raises(ValueError) as exc:
                        run()
                    message = str(exc.value)
                    assert path.name in message, message
                    assert "SHA-256" in message or "sha256_mismatch" in message, message
                    assert path in reads
                    assert reads.isdisjoint(fixture.assets["test"])
            finally:
                path.write_bytes(original)
