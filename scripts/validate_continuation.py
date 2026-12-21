"""Score a pinned research candidate on Paraguay only, without touching the US test split."""

import argparse
import json
from pathlib import Path

from scripts.optical_continuation import ADAPTER, MANIFEST, verify


def validate(data, candidate, digest, full=False):
    import torch
    from safetensors.torch import load
    from hydroshield.cli.train_sen1 import build, configure, features, upsample
    from scripts.water_fusion import stats
    from hydroshield.pipelines.sen1_optical import read_pair, selected

    root = data / "models/segformer-b0-sen1-optical-v1"
    raw = data / "data/raw/sen1floods11-optical-v1"
    rows = selected(
        json.loads(verify((root / "manifest.json").read_bytes(), MANIFEST)),
        "validation",
    )
    if len(rows) != 65 or any(r["event"] != "Paraguay" for r in rows):
        raise ValueError("Validation split mismatch")
    configure()
    model = build(data / "models/segformer-b0-pretrained", True)
    expected = {
        n for n in model.state_dict() if n.startswith("decode_head.") or "lora_" in n
    }
    xs, ys = [], []
    tp = union = 0
    for row in rows:
        for kind, entry in row["files"].items():
            verify((raw / f"{row['id']}_{kind}.tif").read_bytes(), entry["sha256"])
        rgb, y, bands, _ = read_pair(raw, row["id"])
        xs.append(features(rgb))
        ys.append(torch.from_numpy(y))
        water = (bands[1] > bands[4]) & (y != 255)
        tp += int((water & (y == 1)).sum())
        union += int((water | (y == 1)).sum())
    validation = torch.stack(xs), torch.stack(ys)
    scores = {"mndwi": tp / union}
    candidates = {}
    for name, path, pin in [
        ("parent", root / "adapter.safetensors", ADAPTER),
        ("candidate", candidate, digest),
    ]:
        weights = load(verify(path.read_bytes(), pin))
        required = set(model.state_dict()) if full and name == "candidate" else expected
        if set(weights) != required or not all(
            torch.isfinite(t).all() for t in weights.values()
        ):
            raise ValueError("Invalid adapter")
        model.load_state_dict({**model.state_dict(), **weights})
        model.eval()
        tp = fp = fn = 0
        with torch.inference_mode():
            for x, y in zip(
                validation[0].split(4), validation[1].split(4), strict=True
            ):
                logits = upsample(model, x)
                if not torch.isfinite(logits).all():
                    raise ValueError("Nonfinite predictions")
                pred = logits[:, 1] >= logits[:, 0]
                tp += int((pred & (y == 1)).sum())
                fp += int((pred & (y == 0)).sum())
                fn += int((~pred & (y == 1)).sum())
        candidates[name] = stats(dict(tp=tp, fp=fp, fn=fn))
        scores[name] = candidates[name]["iou"]
    return dict(
        validation="Paraguay",
        chips=len(rows),
        valid_pixels=int((validation[1] != 255).sum()),
        water_iou=scores,
        counts=candidates,
        parent_sha256=ADAPTER,
        candidate_sha256=digest,
        status="research only",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--data", type=Path, default=Path("../HydroShield-data"))
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            validate(args.data, args.candidate, args.digest, args.full),
            sort_keys=True,
            allow_nan=False,
        )
    )
