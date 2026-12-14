from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import random

import numpy as np
import pandas as pd
from PIL import Image
import pytest
import torch

from hydroshield.pipelines import train_segformer_mvp as trainer
from hydroshield.pipelines.colab_cuda_runtime import (
    CUDA_RESUME_RANK_ENV,
    SYNTHETIC_RESUME_WIDTHS,
    synthetic_resume_ranks,
)
from hydroshield.run_authorization import REQUIRED_DECISIONS


class SimulatedInterruption(Exception):
    pass


def synthetic_manifest(root: Path, *, calibration_boundaries: tuple[bool, ...] = (True, True)) -> Path:
    rows = []
    train_count = 8
    splits = ("train",) * train_count + ("calibration",) * len(calibration_boundaries) + ("test",) * 2
    for index, split in enumerate(splits):
        pattern = np.random.default_rng(index).integers(0, 256, (32, 32, 3), dtype=np.uint8)
        mask = np.zeros((32, 32), dtype=np.uint8)
        if split != "calibration" or calibration_boundaries[index - train_count]:
            mask[10 + index // 2 :, :] = 1
        image_path, mask_path = root / f"sample-{index}.png", root / f"mask-{index}.png"
        Image.fromarray(pattern).save(image_path)
        Image.fromarray(mask).save(mask_path)
        rows.append({
            "sample_id": f"fixture-{index}", "manifest_version": "1", "modality": "image",
            "dataset": "binary", "source_revision": "fixture-v1", "license_id": "test-only",
            "authorization_status": "synthetic_fixture", "site_id": "fixture-site",
            "camera_id": f"fixture-camera-{split}", "sequence_id": f"sequence-{index}",
            "group_id": f"group-{index}", "condition_tags": "fixture",
            "file_path": image_path.name, "mask_path": mask_path.name,
            "content_sha256": sha256(image_path.read_bytes()).hexdigest(),
            "mask_sha256": sha256(mask_path.read_bytes()).hexdigest(),
            "label_provenance": "synthetic_test_mask", "quality_status": "accepted",
            "split": split, "split_rationale": "exploratory_similarity_guard_not_capture_independent",
        })
    manifest = root / "manifest.csv"
    pd.DataFrame(rows).to_csv(manifest, index=False)
    return manifest


def _fixture_ranks() -> tuple[int, ...]:
    if os.getenv("HYDROSHIELD_TEST_CUDA") == "1":
        selected = os.getenv(CUDA_RESUME_RANK_ENV)
        return synthetic_resume_ranks(int(selected) if selected is not None else None)
    # Preserve the compact rank-2 regression in addition to the selected profile.
    return tuple(dict.fromkeys((0, 2, *synthetic_resume_ranks())))


def _fixture_profiles():
    profiles = [
        pytest.param(rank, 1, "boundary_f1", id=f"lora-rank-{rank}" if rank else "full")
        for rank in _fixture_ranks()
    ]
    if os.getenv("HYDROSHIELD_TEST_CUDA") != "1":
        profiles.extend([
            pytest.param(8, 3, "boundary_f1", id="lora-rank-8-epoch-floor"),
            pytest.param(8, 1, "target_boundary_f1", id="lora-rank-8-target-boundary"),
        ])
    return profiles


@pytest.mark.parametrize(("lora_rank", "epoch_floor", "selection_metric"), _fixture_profiles())
def test_interrupted_segformer_training_matches_uninterrupted(
    tmp_path, monkeypatch, lora_rank, epoch_floor, selection_metric,
):
    from transformers import SegformerConfig, SegformerForSemanticSegmentation

    use_cuda = os.getenv("HYDROSHIELD_TEST_CUDA") == "1"
    if use_cuda:
        assert torch.cuda.is_available(), "CUDA resume test was requested without a GPU"
    device = torch.device("cuda" if use_cuda else "cpu")
    fixed_reference = selection_metric == "target_boundary_f1"
    calibration_boundaries = (True, True, False) if fixed_reference else (True, True)
    manifest = synthetic_manifest(tmp_path, calibration_boundaries=calibration_boundaries)
    authorization = tmp_path / "fixture-authorization.json"
    authorization.write_text(json.dumps({
        "authorized": True, "dataset": "binary", "dataset_revision": "fixture-v1",
        "dataset_license": "test-only", "checkpoint": "synthetic-segformer",
        "checkpoint_revision": "fixture-revision", "evidence_tier": "exploratory_learnability",
        "intended_use": "noncommercial_public_research_segmentation_learnability",
        "approved_by": "Synthetic test fixture", "approved_at": "2026-11-29T00:00:00Z",
        "decision_required": dict.fromkeys(REQUIRED_DECISIONS, True),
    }))
    settings = trainer.TrainSettings(
        checkpoint="synthetic-segformer", checkpoint_revision="fixture-revision",
        model_authorization_status="external_receipt_required", evidence_tier="exploratory_learnability",
        image_size=32, batch_size=2, epochs=3, decoder_learning_rate=5e-4, encoder_learning_rate=1e-4,
        weight_decay=0.01, freeze_encoder=False, seed=2718, num_workers=2 if use_cuda else 0,
        boundary_tolerance=2, augmentation={"horizontal_flip_probability": 0.5, "brightness": 0.2},
        require_cuda=use_cuda, mixed_precision=use_cuda, gradient_accumulation_steps=2,
        early_stopping_patience=4, early_stopping_metric=selection_metric,
        lora_rank=lora_rank,
    )
    interruption_epoch = 1
    if epoch_floor > 1:
        settings = replace(
            settings, epochs=4, early_stopping_patience=1, early_stopping_min_epochs=epoch_floor,
        )
        interruption_epoch = 2
        evaluate_model = trainer.evaluate_model

        def evaluate_with_plateau(*args, **kwargs):
            result = evaluate_model(*args, **kwargs)
            result["summary"]["macro"]["mean_boundary_f1"] = 0.5
            return result

        monkeypatch.setattr(trainer, "evaluate_model", evaluate_with_plateau)

    contract = Path(__file__).resolve().parents[1] / "configs/data_contract.yaml"
    monkeypatch.setattr(trainer, "build_binary_model", lambda *args, **kwargs:
        SegformerForSemanticSegmentation(SegformerConfig(
            num_labels=2, depths=[1, 1, 1, 1], hidden_sizes=list(SYNTHETIC_RESUME_WIDTHS),
            num_attention_heads=[1, 1, 2, 2], decoder_hidden_size=8,
            hidden_dropout_prob=0.1, classifier_dropout_prob=0.15,
        ))
    )
    train_epoch = trainer.train_epoch
    orders = []
    random_draws = []

    def trace_epoch(model, loader, *args, **kwargs):
        def traced_batches():
            for batch in loader:
                orders[-1].extend(batch["sample_id"])
                yield batch

        class TracedLoader:
            def __iter__(self):
                return traced_batches()

            def __len__(self):
                return len(loader)

        orders.append([])
        random_draws.append((random.random(), np.random.random(), torch.rand(()).item()))
        return train_epoch(model, TracedLoader(), *args, **kwargs)

    monkeypatch.setattr(trainer, "train_epoch", trace_epoch)
    before_threads = torch.get_num_threads()
    before_deterministic = torch.are_deterministic_algorithms_enabled()
    before_warn_only = torch.is_deterministic_algorithms_warn_only_enabled()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True, warn_only=use_cuda)
    try:
        def run(directory, *, options=settings, **kwargs):
            return trainer.run_training(
                manifest, contract, options, device_name=device.type, checkpoint_dir=directory,
                authorization_path=authorization, **kwargs,
            )

        if epoch_floor > 1:
            with pytest.raises(ValueError, match="early_stopping_min_epochs"):
                run(tmp_path / "invalid-overfit", overfit_samples=2)
        if fixed_reference:
            unsupported = tmp_path / "no-reference-boundary"
            unsupported.mkdir()
            no_reference = synthetic_manifest(unsupported, calibration_boundaries=(False, False))
            with monkeypatch.context() as no_support:
                no_support.setattr(
                    trainer, "build_binary_model",
                    lambda *_args, **_kwargs: pytest.fail("missing calibration support reached loading"),
                )
                with pytest.raises(ValueError, match="requires a calibration mask with a scored reference boundary"):
                    trainer.run_training(
                        no_reference, contract, settings, device_name=device.type,
                        checkpoint_dir=unsupported / "checkpoints", authorization_path=authorization,
                    )
            assert not (unsupported / "checkpoints/latest.pt").exists()

        continuous, expected = run(tmp_path / "continuous")
        assert expected["early_stopping"]["min_epochs"] == epoch_floor
        if fixed_reference:
            selection = expected["early_stopping"]
            boundary = expected["final_evaluation"]["target_boundary"]
            assert selection["metric"] == selection_metric
            assert selection["target_boundary_sample_ids"] == ["fixture-8", "fixture-9"]
            assert selection["target_boundary_group_count"] == 2
            assert boundary["sample_ids"] == ["fixture-8", "fixture-9"]
            assert boundary["scored_without_target_samples"] == 1
            assert selection["best_metric"] == pytest.approx(boundary["mean_boundary_f1"])
            assert selection["best_metric"] == max(row["selection_metric"] for row in expected["history"])
            assert all(row["predicted_without_target_samples"] in (0, 1) for row in expected["history"])
        if epoch_floor > 1:
            assert [row["selection_improved"] for row in expected["history"]] == [True, False, False]
            assert expected["early_stopping"]["best_epoch"] == 1
            assert expected["early_stopping"]["stopped_early"] is True

        continuous_order = orders.copy()
        continuous_draws = random_draws.copy()
        orders.clear()
        random_draws.clear()
        save_checkpoint = trainer._save_checkpoint

        def interrupt_after_save(*args, **kwargs):
            save_checkpoint(*args, **kwargs)
            if kwargs["epoch"] == interruption_epoch:
                raise SimulatedInterruption(f"epoch {interruption_epoch} was committed")

        with monkeypatch.context() as interruption:
            interruption.setattr(trainer, "_save_checkpoint", interrupt_after_save)
            with pytest.raises(SimulatedInterruption):
                run(tmp_path / "interrupted")

        if epoch_floor > 1 or fixed_reference:
            interrupted_checkpoint = tmp_path / "interrupted/latest.pt"
            interrupted_bytes = interrupted_checkpoint.read_bytes()
            if fixed_reference:
                changed_settings = replace(settings, early_stopping_metric="boundary_f1")
            else:
                saved = torch.load(interrupted_checkpoint, weights_only=True, map_location="cpu")
                assert saved["selection_state"]["epochs_without_improvement"] == 1
                assert saved["selection_state"]["stopped_early"] is False
                changed_settings = replace(settings, early_stopping_min_epochs=2)
            with pytest.raises(ValueError, match="different training settings or data contract"):
                run(tmp_path / "interrupted", options=changed_settings, resume=True)
            assert interrupted_checkpoint.read_bytes() == interrupted_bytes

        # Stand in for untracked random work between processes.
        random.random()
        np.random.random()
        torch.rand(4, device=device)
        resumed, actual = run(tmp_path / "interrupted", resume=True)
        assert actual["training_runtime"]["start_epoch"] == interruption_epoch
        assert orders == continuous_order
        assert random_draws == continuous_draws
        if use_cuda:
            # CUDA bilinear backward in the SegFormer decoder can differ in
            # floating point accumulation order. Decisions still match exactly.
            for got, want in zip(actual["history"], expected["history"], strict=True):
                assert got["loss"] == pytest.approx(want["loss"], rel=1e-4, abs=1e-5)
                skipped = {"loss", "gradient", "evaluation"}
                assert {key: got[key] for key in got.keys() - skipped} == {
                    key: want[key] for key in want.keys() - skipped
                }
                assert got["evaluation"]["pooled"] == want["evaluation"]["pooled"]
                assert got["evaluation"]["macro"] == pytest.approx(
                    want["evaluation"]["macro"], rel=1e-4, abs=1e-5,
                )
        else:
            assert actual["history"] == expected["history"]
        assert actual["early_stopping"] == expected["early_stopping"]
        if fixed_reference:
            assert actual["final_evaluation"]["target_boundary"] == expected["final_evaluation"]["target_boundary"]
        assert actual["gate_checks"]["finite_nonzero_gradients"]
        assert actual["lora_rank"] == lora_rank
        if lora_rank:
            encoder = resumed.segformer
            trainable = [name for name, value in encoder.named_parameters() if value.requires_grad]
            assert len(trainable) == len(actual["lora_targets"]) * 2
            assert all(".lora_" in name for name in trainable)
        tolerance = {"atol": 1e-5, "rtol": 1e-4} if use_cuda else {"atol": 0, "rtol": 0}
        torch.testing.assert_close(resumed.state_dict(), continuous.state_dict(), **tolerance)
        expected_saved = torch.load(tmp_path / "continuous/latest.pt", weights_only=True, map_location="cpu")
        actual_saved = torch.load(tmp_path / "interrupted/latest.pt", weights_only=True, map_location="cpu")
        torch.testing.assert_close(actual_saved["optimizer"], expected_saved["optimizer"], **tolerance)
        assert actual_saved["scaler"] == expected_saved["scaler"]
    finally:
        torch.use_deterministic_algorithms(before_deterministic, warn_only=before_warn_only)
        torch.set_num_threads(before_threads)
