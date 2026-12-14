import hashlib
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import torch
import cv2
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader

import hydroshield.pipelines.train_segformer_mvp as training_module
from backend.app.vision.preprocess import PreprocessConfig, preprocess_bgr_image
from hydroshield.data_contract import DataContract, MaskMapping
from hydroshield.pipelines.checks import (
    inspect_gradients,
    trivial_mask_baselines,
    validate_training_batch,
)
from hydroshield.pipelines.evaluate_ade_zero_shot import resolve_water_class_ids
from hydroshield.pipelines.train_segformer_mvp import (
    ManifestSegmentationDataset,
    SegformerEdgeExport,
    TrainSettings,
    combined_loss,
    configure_optimizer,
    run_smoke_check,
    select_overfit_samples,
    update_early_stopping,
    validate_overfit_report,
    validate_evidence_tier,
    validate_model_authorization,
    write_failure_report,
)


class TinySegformer(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.encoder = nn.Conv2d(3, 4, kernel_size=1)
        self.head = nn.Conv2d(4, 2, kernel_size=1)

    def forward(
        self,
        pixel_values: torch.Tensor,
        output_hidden_states: bool = False,
        return_dict: bool = True,
    ) -> SimpleNamespace:
        hidden = self.encoder(pixel_values)
        logits = self.head(hidden)
        return SimpleNamespace(
            logits=logits,
            hidden_states=(hidden,) if output_hidden_states else None,
        )


class EncoderContainer(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.encoder = nn.Conv2d(3, 4, kernel_size=1)


class TransformersFiveSegformerLayout(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.model = EncoderContainer()
        self.decode_head = nn.Conv2d(4, 2, kernel_size=1)


class TransformersFiveDirectSegformerLayout(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.segformer = nn.Module()
        self.segformer.stages = nn.ModuleList(
            [nn.Conv2d(3, 4, kernel_size=1)]
        )
        self.decode_head = nn.Conv2d(4, 2, kernel_size=1)


@pytest.mark.parametrize(
    ("batch_count", "expected_gradients"),
    [(3, [2.0]), (4, [2.5]), (7, [2.5, 6.0])],
)
def test_gradient_accumulation_averages_each_update_window(
    monkeypatch: pytest.MonkeyPatch,
    batch_count: int,
    expected_gradients: list[float],
) -> None:
    model = nn.Linear(1, 1, bias=False)
    nn.init.zeros_(model.weight)
    optimizer = torch.optim.SGD(model.parameters(), lr=0.1)
    gradients = []
    optimizer.register_step_pre_hook(
        lambda *_: gradients.append(model.weight.grad.item())
    )
    loader = DataLoader(
        [
            {
                "pixel_values": torch.full((3, 2, 2), float(index)),
                "labels": torch.zeros((2, 2), dtype=torch.long),
            }
            for index in range(1, batch_count + 1)
        ],
        batch_size=1,
    )
    monkeypatch.setattr(
        training_module, "_forward_logits", lambda model, pixels: model(pixels[:, :1, 0, 0])
    )
    monkeypatch.setattr(training_module, "combined_loss", lambda logits, labels: logits.mean())

    training_module.train_epoch(
        model, loader, optimizer, torch.device("cpu"), gradient_accumulation_steps=4
    )

    assert gradients == pytest.approx(expected_gradients)
    assert model.weight.item() == pytest.approx(-0.1 * sum(expected_gradients))


def test_repository_kaggle_config_loads_overfit_and_train_modes() -> None:
    root = Path(__file__).parents[1]
    config = root / "configs" / "kaggle_train.yaml"
    overfit = TrainSettings.from_yaml(config, "overfit_gate")
    warm = TrainSettings.from_yaml(config, "warm_training")
    assert overfit.batch_size == 10
    assert overfit.epochs == 50
    assert overfit.mixed_precision is True
    assert overfit.gradient_accumulation_steps == 1
    assert overfit.overfit_target_water_iou == 0.95
    assert overfit.lora_rank == warm.lora_rank == 8
    assert warm.image_size == 512
    assert warm.checkpoint == "nvidia/segformer-b0-finetuned-ade-512-512"
    assert warm.model_authorization_status == "external_receipt_required"
    assert warm.checkpoint_revision == "489d5cd81a0b59fab9b7ea758d3548ebe99677da"
    assert warm.evidence_tier == "exploratory_learnability"
    assert warm.mixed_precision is True
    assert warm.gradient_accumulation_steps == 4
    assert warm.checkpoint_every_epochs == 1
    assert warm.early_stopping_metric == "target_boundary_f1"
    assert warm.early_stopping_patience == 4
    assert warm.early_stopping_min_delta == 0.001


def test_early_stopping_tracks_best_state_and_patience() -> None:
    model = TinySegformer()
    state = {
        "best_metric": None,
        "best_epoch": None,
        "epochs_without_improvement": 0,
        "stopped_early": False,
        "best_model_state": None,
    }

    improved, stopped = update_early_stopping(
        state,
        metric=0.50,
        epoch=1,
        model=model,
        min_delta=0.01,
        patience=2,
    )
    assert improved is True
    assert stopped is False
    assert state["best_epoch"] == 1
    assert state["best_metric"] == 0.50
    assert state["best_model_state"]

    improved, stopped = update_early_stopping(
        state,
        metric=0.505,
        epoch=2,
        model=model,
        min_delta=0.01,
        patience=2,
    )
    assert improved is False
    assert stopped is False

    improved, stopped = update_early_stopping(
        state,
        metric=0.49,
        epoch=3,
        model=model,
        min_delta=0.01,
        patience=2,
    )
    assert improved is False
    assert stopped is True


def test_early_stopping_tracks_plateau_before_minimum_epoch() -> None:
    model = nn.Linear(1, 1, bias=False)
    state = {}
    results = []
    for epoch, metric in enumerate((0.5, 0.52, 0.52, 0.51, 0.51), start=1):
        with torch.no_grad():
            model.weight.fill_(epoch)
        improved, stopped = update_early_stopping(
            state, metric=metric, epoch=epoch, model=model,
            min_delta=0.01, patience=2, min_epochs=5,
        )
        results.append((improved, stopped, state["epochs_without_improvement"]))

    assert results == [
        (True, False, 0), (True, False, 0), (False, False, 1),
        (False, False, 2), (False, True, 3),
    ]
    assert state["best_epoch"] == 2
    assert state["best_metric"] == 0.52
    assert state["best_model_state"]["weight"].item() == 2


LEGACY_FIXTURE_FINGERPRINT = "0d50dc061b7fbc1a856b7da94c953358009e3241270d866c1fc55f12a0083c3b"


@pytest.fixture
def epoch_floor_config(tmp_path):
    config = tmp_path / "training.yaml"
    config.write_text(
        "training:\n"
        "  checkpoint: fixture\n"
        "  lora_rank: 8\n"
        "warm_training:\n"
        "  epochs: 6\n"
        "  early_stopping_patience: 2\n"
        "  gradient_accumulation_steps: 2\n",
    )
    return config


def test_early_stopping_default_keeps_legacy_checkpoint_fingerprint(epoch_floor_config) -> None:
    config = epoch_floor_config
    original = config.read_text()
    implicit = TrainSettings.from_yaml(config, "warm_training")
    config.write_text(original + "  early_stopping_min_epochs: 1\n")
    explicit = TrainSettings.from_yaml(config, "warm_training")
    config.write_text(original + "  early_stopping_min_epochs: 3\n")
    opted_in = TrainSettings.from_yaml(config, "warm_training")
    assert implicit.early_stopping_min_epochs == explicit.early_stopping_min_epochs == 1
    assert implicit == explicit
    assert opted_in.early_stopping_min_epochs == 3
    contract_digest = "b" * 64
    bound_report = {"overfit_report_sha256": "c" * 64}
    # Digests captured from this same generated YAML before the setting existed.
    assert training_module._settings_fingerprint(implicit, contract_digest) == LEGACY_FIXTURE_FINGERPRINT
    previous_bound = "d845cc9bc8f51ea94af52764c3a1f7f7b28d35953a3b2f9a8bad5a28a5c2cbb3"
    assert training_module._settings_fingerprint(explicit, contract_digest, bound_report) == previous_bound
    assert training_module._settings_fingerprint(opted_in, contract_digest, bound_report) != previous_bound


@pytest.mark.parametrize(
    ("yaml_value", "value"),
    (("true", True), ("2.0", 2.0), ('"2"', "2"), ("null", None), ("0", 0), ("-1", -1), ("7", 7)),
)
def test_early_stopping_min_epochs_rejects_invalid_values(epoch_floor_config, yaml_value, value) -> None:
    config = epoch_floor_config
    settings = TrainSettings.from_yaml(config, "warm_training")
    with pytest.raises(ValueError, match="early_stopping_min_epochs"):
        replace(settings, early_stopping_min_epochs=value)
    config.write_text(config.read_text() + f"  early_stopping_min_epochs: {yaml_value}\n")
    with pytest.raises(ValueError, match="early_stopping_min_epochs"):
        TrainSettings.from_yaml(config, "warm_training")


def test_early_stopping_min_epochs_requires_patience(epoch_floor_config) -> None:
    config = epoch_floor_config
    settings = TrainSettings.from_yaml(config, "warm_training")
    with pytest.raises(ValueError, match="early_stopping_min_epochs"):
        replace(settings, early_stopping_patience=None, early_stopping_min_epochs=2)
    config.write_text(
        config.read_text().replace("  early_stopping_patience: 2\n", "") + "  early_stopping_min_epochs: 2\n"
    )
    with pytest.raises(ValueError, match="early_stopping_min_epochs"):
        TrainSettings.from_yaml(config, "warm_training")


@pytest.mark.parametrize("section", ("training", "overfit_gate", "smoke_test"))
def test_early_stopping_min_epochs_is_warm_profile_only(tmp_path, section) -> None:
    config = tmp_path / "training.yaml"
    head = "training:\n  checkpoint: fixture\n"
    if section != "training":
        head += f"{section}:\n"
    config.write_text(head + "  early_stopping_min_epochs: 1\n")
    selected = "warm_training" if section == "training" else section
    with pytest.raises(ValueError, match="early_stopping_min_epochs"):
        TrainSettings.from_yaml(config, selected)


def test_early_stopping_rejects_non_finite_metric() -> None:
    with pytest.raises(RuntimeError, match="non-finite"):
        update_early_stopping(
            {},
            metric=float("nan"),
            epoch=1,
            model=TinySegformer(),
            min_delta=0.0,
            patience=1,
        )


def test_warm_training_verifies_bound_overfit_metrics_and_history(tmp_path: Path) -> None:
    from copy import deepcopy

    from hydroshield.training_artifacts import TrainingContract, write_training_artifact_manifest
    from test_training_artifacts import _inputs

    output, training_report, manifest, config, authorization = _inputs(tmp_path)
    report = output / "overfit_report.json"
    config.write_bytes((Path(__file__).parents[1] / "configs" / "kaggle_train.yaml").read_bytes())
    overfit = TrainSettings.from_yaml(config, "overfit_gate")
    warm = TrainSettings.from_yaml(config, "warm_training")
    frame = pd.DataFrame({
        "sample_id": [f"generated-{index}" for index in range(15)],
        "group_id": [f"sequence-{index // 2 if index < 8 else index}" for index in range(15)],
    })
    frame.to_csv(manifest, index=False)
    selected = select_overfit_samples(frame, sample_count=10, seed=overfit.seed)
    sample_ids = selected["sample_id"].tolist()
    manifest_sha = hashlib.sha256(manifest.read_bytes()).hexdigest()
    contract_sha = "a" * 64
    authorization_sha = "b" * 64
    reviewed_sha = "c" * 64
    training_contract = TrainingContract(
        checkpoint=overfit.checkpoint, checkpoint_revision=overfit.checkpoint_revision,
        image_size=overfit.image_size, batch_size=overfit.batch_size,
        epochs=overfit.epochs, decoder_learning_rate=overfit.decoder_learning_rate,
        encoder_learning_rate=overfit.encoder_learning_rate, weight_decay=overfit.weight_decay,
        seed=overfit.seed, mixed_precision_requested=overfit.mixed_precision,
        gradient_accumulation_steps=overfit.gradient_accumulation_steps,
    )
    adapter = output / "segformer_lora_and_head.safetensors"
    adapter.write_bytes(b"generated test fixture")
    payload = {
        "mode": "overfit", "overfit_gate_passed": True,
        "manifest_sha256": manifest_sha,
        "data_contract_sha256": contract_sha,
        "authorization_receipt_sha256": authorization_sha,
        "post_review_refreeze_receipt_sha256": reviewed_sha,
        "settings_fingerprint": training_module._settings_fingerprint(overfit, contract_sha),
        "lora_rank": overfit.lora_rank, "checkpoint": overfit.checkpoint,
        "checkpoint_revision": overfit.checkpoint_revision, "device": "cuda:0",
        "training_samples": 10, "validation_samples": 10, "test_samples": 0,
        "training_sample_ids": sample_ids, "training_group_ids": selected["group_id"].tolist(),
        "overfit_target_water_iou": 0.95,
        "history": [
            {"epoch": epoch, "loss": 0.08,
             "gradient": {"finite": True, "nonzero": True, "total_l2_norm": 0.2}}
            for epoch in range(1, overfit.epochs + 1)
        ],
        "final_evaluation": {
            "summary": {"sample_count": 10, "pooled": {"water_iou": 0.98}},
            "samples": [
                {"sample_id": sample, "true_positive": 98, "false_positive": 1, "false_negative": 1}
                for sample in sample_ids
            ],
        },
    }

    def write_gate(value):
        data = json.dumps(value).encode()
        report.write_bytes(data)
        training_report.write_bytes(data)
        write_training_artifact_manifest(
            output_dir=output, source_manifest_path=manifest, training_config_path=config,
            authorization_path=authorization, training_report_path=training_report,
            run_mode="overfit", training_contract=training_contract,
            test_role_status="not_applicable", claim_ceiling="generated fixture", adapter_path=adapter,
        )

    def verify(**changes):
        return validate_overfit_report(report, **({
            "manifest_sha256": manifest_sha, "contract_sha256": contract_sha,
            "config_path": config, "authorization_path": authorization,
            "authorization_receipt_sha256": authorization_sha, "refreeze_receipt_sha256": reviewed_sha,
            "warm_settings": warm, "train_frame": frame, "device_type": "cuda",
        } | changes))

    write_gate(payload)
    result = verify()
    assert result["overfit_report_sha256"] == hashlib.sha256(report.read_bytes()).hexdigest()
    assert len(result["overfit_artifact_receipt_sha256"]) == 64
    with pytest.raises(ValueError, match="different manifest"):
        verify(manifest_sha256="d" * 64)
    with pytest.raises(ValueError, match="current inputs and review"):
        verify(refreeze_receipt_sha256="d" * 64)
    with pytest.raises(ValueError, match="accelerator profile"):
        verify(device_type="cpu")

    report.write_text(json.dumps(payload | {"overfit_target_water_iou": 0.5}))
    with pytest.raises(ValueError, match="artifact receipt"):
        verify()

    for update, message in (
        ({"overfit_gate_passed": False}, "passed overfit gate"),
        ({"history": []}, "finite nonzero gradients"),
        ({"history": payload["history"][:-1]}, "complete epochs"),
        ({"training_sample_ids": ["from-calibration"] * 10}, "group-distinct cohort"),
    ):
        write_gate(payload | update)
        with pytest.raises(ValueError, match=message):
            verify()

    damaged = deepcopy(payload)
    damaged["history"][0]["gradient"]["total_l2_norm"] = 0
    write_gate(damaged)
    with pytest.raises(ValueError, match="finite nonzero gradients"):
        verify()

    weak = deepcopy(payload)
    for row in weak["final_evaluation"]["samples"]:
        row.update(true_positive=12, false_positive=87)
    write_gate(weak)
    with pytest.raises(ValueError, match="configured water IoU"):
        verify()
    weak["final_evaluation"]["summary"]["pooled"]["water_iou"] = 0.12
    write_gate(weak)
    with pytest.raises(ValueError, match="configured water IoU"):
        verify()


def test_failed_overfit_cli_keeps_report_without_exporting(tmp_path, monkeypatch):
    import sys

    config = Path(__file__).parents[1] / "configs" / "kaggle_train.yaml"
    outcome = {"mode": "overfit", "overfit_gate_passed": False}
    monkeypatch.setattr(training_module, "run_training", lambda *args, **kwargs: (object(), outcome))
    work = tmp_path / "overfit"
    monkeypatch.setattr(sys, "argv", [
        "train-segformer", "overfit", "--manifest", str(tmp_path / "manifest.csv"),
        "--contract", str(config.with_name("data_contract.yaml")), "--config", str(config),
        "--authorization", str(tmp_path / "authorization.json"), "--output-dir", str(work),
        "--export-onnx",
    ])
    with pytest.raises(ValueError, match="overfit learnability gate did not pass"):
        training_module.main()
    assert json.loads((work / "overfit_report.json").read_bytes()) == outcome
    assert not (work / "artifact_manifest.json").exists()
    assert not (work / "model_fp32.onnx").exists()

def test_checkpoint_resume_restores_bound_state(tmp_path: Path, epoch_floor_config: Path) -> None:
    model = TinySegformer()
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3)
    scaler = torch.amp.GradScaler("cuda", enabled=False)
    settings = TrainSettings.from_yaml(epoch_floor_config, "warm_training")
    fingerprint = training_module._settings_fingerprint(settings, "b" * 64)
    saved_state = {
        name: value.detach().clone() for name, value in model.state_dict().items()
    }
    history = [{"epoch": 1, "loss": 0.75}]
    selection_state = {
        "best_metric": 0.42,
        "best_epoch": 1,
        "epochs_without_improvement": 0,
    }
    training_module._save_checkpoint(
        tmp_path,
        model=model,
        optimizer=optimizer,
        scaler=scaler,
        epoch=1,
        history=history,
        manifest_sha256="a" * 64,
        checkpoint_id="fixture@revision",
        settings_fingerprint=LEGACY_FIXTURE_FINGERPRINT,
        selection_state=selection_state,
    )
    with torch.no_grad():
        for parameter in model.parameters():
            parameter.add_(1.0)

    with pytest.raises(ValueError, match="different training settings or data contract"):
        training_module._resume_checkpoint(
            tmp_path,
            model=model,
            optimizer=optimizer,
            scaler=scaler,
            manifest_sha256="a" * 64,
            checkpoint_id="fixture@revision",
            settings_fingerprint=training_module._settings_fingerprint(settings, "c" * 64),
            device=torch.device("cpu"),
        )

    epoch, resumed_history, resumed_selection = training_module._resume_checkpoint(
        tmp_path,
        model=model,
        optimizer=optimizer,
        scaler=scaler,
        manifest_sha256="a" * 64,
        checkpoint_id="fixture@revision",
        settings_fingerprint=fingerprint,
        device=torch.device("cpu"),
    )

    assert epoch == 1
    assert resumed_history == history
    assert resumed_selection == selection_state
    for name, value in model.state_dict().items():
        torch.testing.assert_close(value, saved_state[name])

    checkpoint = tmp_path / "latest.pt"
    legacy = torch.load(checkpoint, weights_only=True)
    legacy["schema_version"] = 1
    legacy.pop("random_state")
    torch.save(legacy, checkpoint)
    with pytest.raises(ValueError, match="no resumable random state"):
        training_module._resume_checkpoint(
            tmp_path,
            model=model,
            optimizer=optimizer,
            scaler=scaler,
            manifest_sha256="a" * 64,
            checkpoint_id="fixture@revision",
            settings_fingerprint=fingerprint,
            device=torch.device("cpu"),
        )


def test_training_rejects_unpinned_model_and_accepts_external_receipt_mode() -> None:
    configured = TrainSettings.from_yaml(
        Path(__file__).parents[1] / "configs" / "kaggle_train.yaml",
        "warm_training",
    )
    assert validate_model_authorization(configured).endswith(
        "@489d5cd81a0b59fab9b7ea758d3548ebe99677da"
    )

    blocked = TrainSettings(
        **{
            **configured.__dict__,
            "model_authorization_status": "blocked",
            "checkpoint_revision": None,
        }
    )
    with pytest.raises(RuntimeError, match="exact pinned model checkpoint"):
        validate_model_authorization(blocked)

    approved = TrainSettings(
        **{
            **configured.__dict__,
            "model_authorization_status": "approved",
            "checkpoint_revision": "0123456789abcdef",
        }
    )
    assert validate_model_authorization(approved).endswith("@0123456789abcdef")


def test_exploratory_evidence_tier_requires_explicit_claim_ceiling() -> None:
    settings = TrainSettings.from_yaml(
        Path(__file__).parents[1] / "configs/kaggle_train.yaml",
        "warm_training",
    )
    accepted = pd.DataFrame(
        {
            "split_rationale": [
                "exploratory_similarity_guard_not_capture_independent"
            ]
        }
    )
    assert validate_evidence_tier(accepted, settings) is False
    with pytest.raises(ValueError, match="explicit non-independent"):
        validate_evidence_tier(
            pd.DataFrame({"split_rationale": ["grouped_by_capture_sequence"]}),
            settings,
        )


def test_ade_water_mapping_uses_checkpoint_labels_not_fixed_ids() -> None:
    mapping = resolve_water_class_ids(
        {0: "wall", 4: "water", 17: "sea", 99: "river", 120: "lake"},
        ["water", "sea", "river", "lake"],
    )
    assert mapping == {4: "water", 17: "sea", 99: "river", 120: "lake"}


def test_ade_water_mapping_fails_when_checkpoint_semantics_drift() -> None:
    with pytest.raises(ValueError, match="absent from checkpoint"):
        resolve_water_class_ids({0: "wall", 1: "water"}, ["water", "river"])


def test_training_batch_contract_accepts_binary_ignore_masks() -> None:
    pixels = torch.zeros((2, 3, 16, 16), dtype=torch.float32)
    labels = torch.zeros((2, 16, 16), dtype=torch.long)
    labels[:, 8:, :] = 1
    labels[:, 0, 0] = 255
    validate_training_batch(pixels, labels)


def test_training_batch_contract_rejects_unknown_labels() -> None:
    pixels = torch.zeros((1, 3, 8, 8), dtype=torch.float32)
    labels = torch.full((1, 8, 8), 7, dtype=torch.long)
    with pytest.raises(ValueError, match="only 0, 1 and 255"):
        validate_training_batch(pixels, labels)


def test_combined_loss_produces_finite_nonzero_gradients() -> None:
    model = TinySegformer()
    pixels = torch.randn((2, 3, 8, 8), dtype=torch.float32)
    labels = torch.zeros((2, 8, 8), dtype=torch.long)
    labels[:, 4:, :] = 1
    loss = combined_loss(model(pixels).logits, labels)
    loss.backward()
    report = inspect_gradients(model)
    assert torch.isfinite(loss)
    assert report.finite
    assert report.nonzero
    assert report.tensors_with_gradients == report.trainable_tensors


def test_optimizer_accepts_transformers_five_model_encoder_layout() -> None:
    model = TransformersFiveSegformerLayout()
    settings = TrainSettings.from_yaml(
        Path(__file__).parents[1] / "configs/kaggle_train.yaml",
        "warm_training",
    )

    optimizer = configure_optimizer(model, replace(settings, lora_rank=0))

    encoder_ids = {id(parameter) for parameter in model.model.encoder.parameters()}
    grouped_ids = [
        {id(parameter) for parameter in group["params"]}
        for group in optimizer.param_groups
    ]
    assert encoder_ids == grouped_ids[1]
    assert optimizer.param_groups[0]["lr"] == settings.decoder_learning_rate
    assert optimizer.param_groups[1]["lr"] == settings.encoder_learning_rate


def test_optimizer_accepts_transformers_five_direct_stages_layout() -> None:
    model = TransformersFiveDirectSegformerLayout()
    settings = TrainSettings.from_yaml(
        Path(__file__).parents[1] / "configs/kaggle_train.yaml",
        "warm_training",
    )

    optimizer = configure_optimizer(model, replace(settings, lora_rank=0))

    backbone_ids = {id(parameter) for parameter in model.segformer.parameters()}
    grouped_ids = [
        {id(parameter) for parameter in group["params"]}
        for group in optimizer.param_groups
    ]
    assert backbone_ids == grouped_ids[1]
    assert optimizer.param_groups[0]["lr"] == settings.decoder_learning_rate
    assert optimizer.param_groups[1]["lr"] == settings.encoder_learning_rate


def test_failure_report_keeps_lineage_and_does_not_mask_error(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.csv"
    config = tmp_path / "config.yaml"
    manifest.write_text("sample_id\nexample\n", encoding="utf-8")
    config.write_text("version: 1\n", encoding="utf-8")

    target = write_failure_report(
        tmp_path / "run",
        mode="overfit",
        error=RuntimeError("non-finite gradient"),
        manifest_path=manifest,
        config_path=config,
    )
    payload = json.loads(target.read_text(encoding="utf-8"))

    assert payload["status"] == "failed"
    assert payload["mode"] == "overfit"
    assert payload["error_type"] == "RuntimeError"
    assert payload["message"] == "non-finite gradient"
    assert payload["manifest_sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert payload["config_sha256"] == hashlib.sha256(config.read_bytes()).hexdigest()


def test_trivial_baselines_are_explicit_comparators() -> None:
    labels = np.zeros((1, 8, 8), dtype=np.uint8)
    labels[:, 4:, :] = 1
    result = trivial_mask_baselines(labels)
    assert result["all_background"]["water_iou"] == 0.0
    assert result["all_water"]["water_iou"] == 0.5


def test_edge_export_wrapper_emits_named_contract_shapes() -> None:
    wrapper = SegformerEdgeExport(TinySegformer())
    logits, embedding = wrapper(torch.randn((1, 3, 16, 16)))
    assert logits.shape == (1, 2, 16, 16)
    assert embedding.shape == (1, 4)
    torch.testing.assert_close(torch.linalg.vector_norm(embedding, dim=1), torch.ones(1))


def test_training_normalization_matches_existing_edge_preprocess(tmp_path: Path) -> None:
    image_path = tmp_path / "frame.png"
    mask_path = tmp_path / "mask.png"
    image = Image.fromarray(
        np.arange(12 * 10 * 3, dtype=np.uint8).reshape(10, 12, 3), mode="RGB"
    )
    image.save(image_path)
    Image.new("L", image.size, 1).save(mask_path)
    frame = pd.DataFrame(
        [
            {
                "sample_id": "fixture",
                "dataset": "binary",
                "file_path": image_path.name,
                "mask_path": mask_path.name,
            }
        ]
    )
    contract = DataContract(
        version=1,
        mask_mappings={
            "binary": MaskMapping(background_values=(0,), water_values=(1,))
        },
    )
    dataset = ManifestSegmentationDataset(
        frame,
        tmp_path / "manifest.csv",
        contract,
        image_size=16,
        augment=False,
    )
    training_values = dataset[0]["pixel_values"].numpy()
    edge_values = preprocess_bgr_image(
        cv2.imread(str(image_path), cv2.IMREAD_COLOR),
        PreprocessConfig(image_size=16),
    ).tensor[0]
    np.testing.assert_allclose(training_values, edge_values, atol=1e-6)


def test_local_smoke_check_uses_ten_real_pairs_without_loading_a_model(
    tmp_path: Path,
) -> None:
    rows = []
    for index in range(10):
        image_path = tmp_path / f"frame-{index}.png"
        mask_path = tmp_path / f"mask-{index}.png"
        pattern = (np.indices((10, 12)).sum(axis=0) % 2 * 255).astype(np.uint8)
        rgb = np.stack([pattern, np.roll(pattern, index % 3, axis=1), pattern], axis=2)
        Image.fromarray(rgb, mode="RGB").save(image_path)
        Image.new("L", (12, 10), 1 if index % 2 else 0).save(mask_path)
        image_sha256 = hashlib.sha256(image_path.read_bytes()).hexdigest()
        mask_sha256 = hashlib.sha256(mask_path.read_bytes()).hexdigest()
        rows.append(
            {
                "sample_id": f"fixture-{index}",
                "manifest_version": "1",
                "modality": "image",
                "dataset": "binary",
                "source_revision": "fixture-v1",
                "license_id": "test-only",
                "authorization_status": "synthetic_fixture",
                "site_id": "fixture-site",
                "camera_id": "fixture-camera",
                "sequence_id": "fixture-sequence",
                "group_id": "fixture-sequence",
                "condition_tags": "fixture",
                "file_path": image_path.name,
                "mask_path": mask_path.name,
                "content_sha256": image_sha256,
                "mask_sha256": mask_sha256,
                "label_provenance": "synthetic_test_mask",
                "quality_status": "accepted",
                "split": "train",
                "split_rationale": "fixture_sequence_reserved_for_train",
            }
        )
    manifest_path = tmp_path / "manifest.csv"
    pd.DataFrame(rows).to_csv(manifest_path, index=False)
    settings = TrainSettings(
        checkpoint="unused",
        image_size=16,
        batch_size=10,
        epochs=0,
        decoder_learning_rate=1e-4,
        encoder_learning_rate=1e-5,
        weight_decay=0.0,
        freeze_encoder=True,
        seed=7,
        num_workers=0,
        boundary_tolerance=1,
        augmentation={},
        require_cuda=True,
    )
    contract_path = Path(__file__).parents[1] / "configs" / "data_contract.yaml"
    report = run_smoke_check(manifest_path, contract_path, settings)
    assert report["pixel_values_shape"] == [10, 3, 16, 16]
    assert report["raw_logits_shape"] == [10, 2, 4, 4]
    assert report["raw_logits_finite"] is True


def test_overfit_selection_is_deterministic_and_group_distinct() -> None:
    frame = pd.DataFrame(
        {
            "sample_id": [f"sample-{index}" for index in range(12)],
            "group_id": [f"group-{index}" for index in range(12)],
        }
    )
    first = select_overfit_samples(frame, sample_count=10, seed=20261126)
    second = select_overfit_samples(frame, sample_count=10, seed=20261126)
    assert first["sample_id"].tolist() == second["sample_id"].tolist()
    assert first["group_id"].is_unique

    repeated_groups = pd.concat([frame.iloc[[0]]] * 8 + [frame], ignore_index=True)
    first = select_overfit_samples(repeated_groups, sample_count=10, seed=20261126)
    second = select_overfit_samples(repeated_groups, sample_count=10, seed=20261126)
    assert first["sample_id"].tolist() == second["sample_id"].tolist()
    assert len(first) == first["group_id"].nunique() == 10


def test_overfit_selection_rejects_too_few_groups() -> None:
    frame = pd.DataFrame(
        {
            "sample_id": ["one", "two"],
            "group_id": ["same-sequence", "same-sequence"],
        }
    )
    with pytest.raises(ValueError, match="group-distinct"):
        select_overfit_samples(frame, sample_count=2, seed=7)


@pytest.mark.parametrize(
    ("dataset", "error", "message"),
    [
        ("binary", RuntimeError, "authorized CUDA environment"),
        ("mastr1325", FileNotFoundError, "POST_REVIEW_REFREEZE.json"),
    ],
)
def test_training_validates_refreeze_and_cuda_before_loading_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    dataset: str,
    error: type[Exception],
    message: str,
) -> None:
    frame = pd.DataFrame(
        [
            {
                "sample_id": "one",
                "group_id": "singleton-one",
                "modality": "image",
                "split": "train",
                "dataset": dataset,
                "source_revision": "fixture-v1",
                "license_id": "test-only",
            }
        ]
    )
    def accept_scoped_audit(audited_frame, manifest, contract, *, check_duplicates, asset_splits):
        assert audited_frame is frame
        assert check_duplicates and asset_splits == {"train"}
        return SimpleNamespace(ok=True)

    monkeypatch.setattr(training_module, "audit_manifest_frame", accept_scoped_audit)
    monkeypatch.setattr(training_module, "read_manifest", lambda path: frame)
    monkeypatch.setattr(
        training_module,
        "validate_evidence_tier",
        lambda images, settings: False,
    )
    monkeypatch.setattr(
        training_module,
        "validate_model_authorization",
        lambda settings: "fixture@revision",
    )
    monkeypatch.setattr(
        training_module,
        "validate_run_authorization",
        lambda *args, **kwargs: {
            "receipt_sha256": "fixture",
            "approved_at": "2026-11-30T00:00:00Z",
        },
    )
    monkeypatch.setattr(
        training_module,
        "choose_device",
        lambda name: torch.device("cpu"),
    )

    def loader_must_not_run(*args: object, **kwargs: object) -> None:
        pytest.fail("data loader was created before the CUDA gate")

    monkeypatch.setattr(training_module, "_make_loader", loader_must_not_run)
    settings = TrainSettings(
        checkpoint="fixture",
        checkpoint_revision="revision",
        model_authorization_status="approved",
        image_size=16,
        batch_size=1,
        epochs=1,
        decoder_learning_rate=1e-4,
        encoder_learning_rate=1e-5,
        weight_decay=0.0,
        freeze_encoder=True,
        seed=7,
        num_workers=0,
        boundary_tolerance=1,
        augmentation={},
        require_cuda=True,
        evidence_tier="exploratory_learnability",
        claim_ceiling="fixture only",
    )
    manifest_path = tmp_path / "manifest.csv"
    frame.to_csv(manifest_path, index=False)
    with pytest.raises(error, match=message):
        training_module.run_training(
            manifest_path,
            Path(__file__).parents[1] / "configs" / "data_contract.yaml",
            settings,
            device_name="cpu",
            overfit_samples=1,
            authorization_path=tmp_path / "authorization.json",
        )


def test_augmentation_is_rejected_for_calibration_rows(tmp_path: Path) -> None:
    frame = pd.DataFrame(
        [
            {
                "sample_id": "calibration-row",
                "dataset": "binary",
                "file_path": "unused.png",
                "mask_path": "unused-mask.png",
                "split": "calibration",
            }
        ]
    )
    contract = DataContract(
        version=1,
        mask_mappings={
            "binary": MaskMapping(background_values=(0,), water_values=(1,))
        },
    )
    with pytest.raises(ValueError, match="only for training rows"):
        ManifestSegmentationDataset(
            frame,
            tmp_path / "manifest.csv",
            contract,
            image_size=16,
            augment=True,
            augmentation={"horizontal_flip_probability": 0.5},
        )
