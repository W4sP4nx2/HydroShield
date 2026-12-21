"""One research epoch on the original optical train split. Standalone for private Colab."""

import hashlib
import json
from pathlib import Path
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile
from concurrent.futures import ThreadPoolExecutor

BASE = {
    "config.json": "eea482dfd58ec2382474247c6ab6035d1399a23fe7c3dcad4cca0cc657cd9fe9",
    "model.safetensors": "6ae39addd01de6b1b8bde2cf677d43a5cd733424b8d186de3f95d1c51fee23f9",
}
ADAPTER = "c0694f2c2a64552fe1567d15d1bfe1eb10da87763cf8904e6c9352a4717e6ab7"
MANIFEST = "3442a3da56bd75a30cf15510732b7523a1e5bc8321f14a7f73cef5ee58eab42d"


def verify(data, wanted):
    if hashlib.sha256(data).hexdigest() != wanted:
        raise ValueError("Input changed")
    return data


def training_set(manifest):
    rows = json.loads(verify(manifest, MANIFEST))["pairs"]
    rows = [row for row in rows if row["included"] and row["split"] == "train"]
    if len(rows) != 85 or {row["event"] for row in rows} != {"India", "Pakistan"}:
        raise ValueError("Unexpected training set")
    return {
        row["id"]: {kind: entry["sha256"] for kind, entry in row["files"].items()}
        for row in rows
    }


def package(data, path):
    base = data / "models/segformer-b0-pretrained"
    root = data / "models/segformer-b0-sen1-optical-v1"
    rows = training_set((root / "manifest.json").read_bytes())
    members = {
        name: verify((base / name).read_bytes(), sha) for name, sha in BASE.items()
    }
    members["adapter.safetensors"] = verify(
        (root / "adapter.safetensors").read_bytes(), ADAPTER
    )
    members["train.json"] = json.dumps(rows, sort_keys=True).encode()
    raw = data / "data/raw/sen1floods11-optical-v1"
    for name, files in rows.items():
        for kind, sha in files.items():
            verify((raw / f"{name}_{kind}.tif").read_bytes(), sha)
    with ZipFile(path, "x") as archive:
        for name, contents in members.items():
            archive.writestr(name, contents)
    return hashlib.sha256(members["train.json"]).hexdigest()


def unpack(archive, root, train_digest):
    with ZipFile(archive) as z:
        allowed = {**BASE, "adapter.safetensors": ADAPTER, "train.json": train_digest}
        if (
            sorted(z.namelist()) != sorted(allowed)
            or sum(i.file_size for i in z.infolist()) > 20_000_000
        ):
            raise ValueError("Unexpected files")
        for name, sha in allowed.items():
            (root / name).write_bytes(verify(z.read(name), sha))
    return json.loads((root / "train.json").read_bytes())


def download(root, pairs):
    prefix = "https://storage.googleapis.com/sen1floods11/v1.1/data/flood_events/HandLabeled/"

    def one(task):
        name, kind, sha = task
        key = f"{name}_{kind}.tif"
        with urlopen(prefix + kind + "/" + key, timeout=90) as reply:
            (root / key).write_bytes(verify(reply.read(12_000_000), sha))

    with ThreadPoolExecutor(4) as pool:
        list(
            pool.map(
                one,
                [
                    (key, kind, sha)
                    for key, files in pairs.items()
                    for kind, sha in files.items()
                ],
            )
        )


def train(root, raw, pairs, target, smoke=False, unfreeze=False):
    from time import perf_counter
    import torch
    from torch import nn
    from torch.nn import functional as F
    from safetensors.torch import load_file, save_file
    from transformers import SegformerForSemanticSegmentation

    torch.manual_seed(42)
    torch.set_num_threads(2)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = SegformerForSemanticSegmentation.from_pretrained(
        str(root), local_files_only=True, use_safetensors=True
    )
    model.decode_head.classifier = nn.Conv2d(256, 2, 1)
    inject_encoder_lora(model.segformer, 8)
    state = load_file(root / "adapter.safetensors")
    expected = {
        n for n in model.state_dict() if n.startswith("decode_head.") or "lora_" in n
    }
    if set(state) != expected or len([n for n in state if "lora_up" in n]) != 16:
        raise ValueError("Adapter mismatch")
    model.load_state_dict({**model.state_dict(), **state})
    model.to(device).train()
    model.segformer.eval()
    head = list(model.decode_head.parameters())
    extra = [v for v in model.segformer.parameters() if v.requires_grad]
    if sum(p.numel() for p in extra) != 32768:
        raise ValueError("Encoder must stay frozen")
    groups = [dict(params=head, lr=5e-5), dict(params=extra, lr=1e-4)]
    # Keep encoder dropout off for both arms. eval() does not disable autograd.
    base = [p for p in model.segformer.parameters() if not p.requires_grad]
    before = base[0].detach().clone()
    if unfreeze:
        model.segformer.requires_grad_(True)
        groups.append(dict(params=base, lr=6e-6))
    params = [p for group in groups for p in group["params"]]
    opt = torch.optim.AdamW(groups, weight_decay=0.01)

    def pair(name):
        for kind, sha in pairs[name].items():
            verify((raw / f"{name}_{kind}.tif").read_bytes(), sha)
        rgb, mask, *_ = read_pair(raw, name)
        if not (mask != 255).any():
            raise ValueError("No labelled pixels")
        x = F.avg_pool2d(torch.from_numpy(rgb), 2)
        return (
            (x - torch.tensor([0.485, 0.456, 0.406])[:, None, None])
            / torch.tensor([0.229, 0.224, 0.225])[:, None, None],
            torch.from_numpy(mask),
        )

    names = sorted(pairs)
    if len(names) != 85 or any(
        not n.startswith(("India_", "Pakistan_")) for n in names
    ):
        raise ValueError("Split mismatch")
    trace = []
    started = perf_counter()
    for ids in torch.randperm(
        len(names), generator=torch.Generator().manual_seed(42)
    ).split(4):
        x, y = zip(*(pair(names[i]) for i in ids.tolist()))
        x, y = torch.stack(x).to(device), torch.stack(y).to(device)
        opt.zero_grad(set_to_none=True)
        out = F.interpolate(
            model(x).logits, (512, 512), mode="bilinear", align_corners=False
        )
        prob = out.softmax(dim=1)[:, 1] * (y != 255)
        wet = y == 1
        loss = (
            F.cross_entropy(out, y.long(), ignore_index=255)
            + 1
            - (2 * (prob * wet).sum() + 1) / (prob.sum() + wet.sum() + 1)
        )
        if not torch.isfinite(loss):
            raise ValueError("Nonfinite loss")
        loss.backward()
        if any(p.grad is None for p in params):
            raise ValueError("Missing gradient")
        norm = nn.utils.clip_grad_norm_(params, 1.0, error_if_nonfinite=True)
        if norm.item() <= 0:
            raise ValueError("Zero gradient")
        opt.step()
        trace.append([round(loss.item(), 6), round(norm.item(), 6)])
        if smoke:
            break
    elapsed = perf_counter() - started
    if torch.equal(base[0], before) == unfreeze:
        raise ValueError("Unexpected base encoder update")
    result = {
        k: v.detach().cpu().contiguous()
        for k, v in model.state_dict().items()
        if unfreeze or k in expected
    }
    if not all(torch.isfinite(t).all() for t in result.values()) or not any(
        not torch.equal(state[k], result[k]) for k in expected if "lora_up" in k
    ):
        raise ValueError("Invalid weights")
    if target.exists():
        raise FileExistsError(target)
    save_file(
        result,
        target,
        metadata={"parent": ADAPTER, "status": "smoke" if smoke else "candidate"},
    )
    return {
        "encoder": "unfrozen" if unfreeze else "frozen",
        "seconds": round(elapsed, 2),
        "trainable": sum(p.numel() for p in params),
        "device": device,
        "steps": len(trace),
        "training_chips": 4 if smoke else 85,
        "first_last_loss": [trace[0][0], trace[-1][0]],
        "min_gradient": min(r[1] for r in trace),
        "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "parent": ADAPTER,
        "status": "smoke" if smoke else "research only",
    }


if __name__ == "__main__":
    import argparse
    from hydroshield.pipelines.segformer_lora import inject_encoder_lora
    from hydroshield.pipelines.sen1_optical import read_pair

    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    data, work = args.data, args.work
    work.mkdir(parents=True, exist_ok=True)
    path = work / "hydroshield-optical-input.zip"
    if not path.exists():
        print("Verified split", package(data, path), flush=True)
    train_digest = hashlib.sha256(
        json.dumps(
            training_set(
                (
                    data / "models/segformer-b0-sen1-optical-v1/manifest.json"
                ).read_bytes()
            ),
            sort_keys=True,
        ).encode()
    ).hexdigest()
    with tempfile.TemporaryDirectory() as tmp:
        rows = unpack(path, Path(tmp), train_digest)
        for arm in ("frozen", "unfrozen") if args.compare else ("smoke",):
            result = train(
                Path(tmp),
                data / "data/raw/sen1floods11-optical-v1",
                rows,
                work / (arm + ".safetensors"),
                smoke=arm == "smoke",
                unfreeze=arm == "unfrozen",
            )
            with (work / (arm + ".json")).open("x") as f:
                json.dump(result, f, sort_keys=True)
            print(result, flush=True)
