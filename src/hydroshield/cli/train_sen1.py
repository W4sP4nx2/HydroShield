"""Fit the two optical arms offline. No evaluation on the final event in this command."""
import argparse
import copy
from importlib.metadata import version
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

import numpy as np
from safetensors.torch import save_file, load_file
from sklearn.linear_model import LogisticRegression
import torch
from torch import nn
from torch.nn import functional as F
from transformers import SegformerForSemanticSegmentation

from hydroshield.evaluation.photi_lakeice_ade20k import (
    CHECKPOINT, REVISION, MODEL_FILES, _verified_model_files,
)
from hydroshield.pipelines.segformer_lora import LoRALinear, inject_encoder_lora, save_adapter_and_merge
from hydroshield.pipelines.sen1_optical import digest, save, read_pair, selected, prepare


def configure():
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(42)


def build(base, lora):
    torch.manual_seed(42)
    with TemporaryDirectory() as tmp:
        _verified_model_files(base, Path(tmp))
        model = SegformerForSemanticSegmentation.from_pretrained(
            tmp, local_files_only=True, use_safetensors=True)
    model.config.id2label = {0: "other", 1: "water"}
    model.config.label2id = {"other": 0, "water": 1}
    model.decode_head.classifier = nn.Conv2d(256, 2, 1)
    model.segformer.requires_grad_(False)
    if lora:
        inject_encoder_lora(model.segformer, 8)
        if sum(isinstance(x, LoRALinear) for x in model.modules()) != 16:
            raise ValueError("Unexpected adapter count")
    return model


def features(rgb):
    x = F.avg_pool2d(torch.from_numpy(rgb), 2)
    return (x - torch.tensor([.485, .456, .406])[:, None, None]) / torch.tensor([.229, .224, .225])[:, None, None]


def dataset(root, rows, fit_rgb=False):
    pixels, labels, xs, ys = [], [], [], []
    rng = np.random.default_rng(42)
    for r in rows:
        if r["split"] == "test" or (fit_rgb and r["split"] != "train"):
            raise ValueError("Holdout access during fitting")
        rgb, mask, *_ = read_pair(root, r["id"])
        xs.append(features(rgb))
        ys.append(torch.from_numpy(mask))
        if fit_rgb:
            idx = rng.choice(np.flatnonzero(mask != 255), 2048, replace=False)
            pixels.append(rgb.reshape(3,-1).T[idx])
            labels.append(mask.ravel()[idx])
    if fit_rgb:
        clf = LogisticRegression(random_state=42, max_iter=500).fit(np.concatenate(pixels), np.concatenate(labels))
        if clf.n_iter_[0] == 500:
            raise ValueError("Logistic fit failed")
        linear = dict(intercept=float(clf.intercept_[0]), weights=clf.coef_[0].tolist(),
                      sample_count=len(rows)*2048, seed=42)
    else:
        linear = None
    return (torch.stack(xs), torch.stack(ys)), linear


def upsample(model, x):
    return F.interpolate(model(x).logits, (512,512), mode="bilinear", align_corners=False)


def loss_fn(logits, target):
    ce = F.cross_entropy(logits, target.long(), ignore_index=255)
    prob = logits.softmax(dim=1)[:,1] * (target != 255)
    water = target == 1
    dice = (2 * (prob * water).sum() + 1) / (prob.sum() + water.sum() + 1)
    return ce + 1 - dice


@torch.inference_mode()
def validate_iou(model, val):
    model.eval()
    tp = union = 0
    for x, y in zip(val[0].split(4), val[1].split(4)):
        logits = upsample(model,x)
        if not torch.isfinite(logits).all():
            raise ValueError("Nonfinite validation output")
        pred = (logits[:,1] >= logits[:,0]) & (y != 255)
        tp += (pred & (y == 1)).sum().item()
        union += (pred | (y == 1)).sum().item()
    return tp / union


def fit(root, base, train, val, lora):
    start = time.monotonic()
    mode = "lora" if lora else "decoder"
    model = build(base, lora)
    frozen = {k:v.clone() for k,v in model.segformer.state_dict().items() if "lora_" not in k}
    head = list(model.decode_head.parameters())
    extra = [p for p in model.segformer.parameters() if p.requires_grad]
    opt = torch.optim.AdamW([dict(params=head,lr=.0005),dict(params=extra,lr=.001)], weight_decay=.01)
    gen = torch.Generator().manual_seed(42)
    torch.manual_seed(42)
    history, best, steps = [], -1., 0
    for epoch in range(1,9):
        model.train()
        model.segformer.eval()
        losses = []
        for ids in torch.randperm(len(train[0]), generator=gen).split(4):
            opt.zero_grad(set_to_none=True)
            logits = upsample(model,train[0][ids])
            loss = loss_fn(logits,train[1][ids])
            if not torch.isfinite(loss):
                raise ValueError("Nonfinite loss")
            loss.backward()
            if any(p.grad is None for p in head + extra):
                raise ValueError("Missing gradient")
            norm = nn.utils.clip_grad_norm_(head+extra, 1., error_if_nonfinite=True)
            if norm.item() <= 0:
                raise ValueError("Inactive gradient")
            opt.step()
            steps += 1
            losses.append(loss.item())
            if steps == 1:
                print(mode,"first step",loss.item(), time.monotonic()-start,flush=True)
        score = validate_iou(model,val)
        history.append(dict(epoch=epoch,train_loss=float(np.mean(losses)),validation_water_iou=score))
        print(mode,history[-1],round(time.monotonic()-start,1),flush=True)
        if score > best:
            best, chosen, state = score, epoch, copy.deepcopy(model.state_dict())
    model.load_state_dict(state)
    if any(not torch.equal(v,state["segformer."+k]) for k,v in frozen.items()):
        raise ValueError("Base encoder changed")
    model.eval()
    info = dict(epochs=history, selected_epoch=chosen, validation_water_iou=best,
                steps=steps, finite_loss_and_gradient_checks=steps, base_encoder_unchanged=True,
                decoder_parameters=sum(p.numel() for p in head), adapter_parameters=sum(p.numel() for p in extra))
    if lora:
        changed = sum((v != 0).any().item() for k,v in state.items() if "lora_up.weight" in k)
        if changed != 16:
            raise ValueError("Untrained adapter")
        info["changed_up_projections"] = changed
        with torch.inference_mode():
            probe = val[0][:4]
            before = model(probe).logits
            save_adapter_and_merge(model,root/"adapter.safetensors", CHECKPOINT+"@"+REVISION)
            restored = build(base,True)
            adapter = load_file(root/"adapter.safetensors")
            restored.load_state_dict({**restored.state_dict(), **adapter})
            torch.testing.assert_close(before,restored.eval()(probe).logits,rtol=0,atol=0)
            error = (before-model(probe).logits).abs().max().item()
            if not np.isfinite(error) or error > 1e-4:
                raise ValueError(f"Merge divergence {error}")
            info.update(adapter_exact_reload=True, merge_max_abs_error=error)
    save_file({k:v.contiguous() for k,v in model.state_dict().items()}, root/(mode+".safetensors"))
    save(root/(mode+".json"),info)
    return info


def sources():
    src = Path(__file__).resolve().parents[1]
    return {f:digest(src/f) for f in (
        "cli/train_sen1.py", "cli/fetch_sen1.py","pipelines/sen1_optical.py",
        "pipelines/segformer_lora.py","evaluation/sentinel_water.py","evaluation/metrics.py",
        "evaluation/local_optical.py","evaluation/photi_lakeice_ade20k.py")}


def train(raw,base,run,plan):
    configure()
    manifest = prepare(raw,plan)
    run.mkdir(parents=True, exist_ok=False)
    save(run/"manifest.json",manifest)
    trainset, linear = dataset(raw,selected(manifest,"train"),True)
    valset, _ = dataset(raw,selected(manifest,"validation"))
    save(run/"linear.json",linear)
    for flag in (True, False):
        fit(run,base,trainset,valset,flag)
    save(run/"lock.json",dict(base=CHECKPOINT, revision=REVISION, weights=MODEL_FILES, source=sources(),
        threshold=.5, spectral_threshold=0, seed=42, environment={x:version(x) for x in (
            "numpy","torch","transformers","rasterio","scikit-learn","safetensors")},
        artifacts={p.name:digest(p) for p in sorted(run.iterdir()) if p.is_file()}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("raw","base","run","plan"):
        parser.add_argument(name,type=Path)
    train(**vars(parser.parse_args()))
