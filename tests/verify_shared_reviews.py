"""Independent, standard-library audit of the public shared review study (ADR-018)."""

import argparse
import csv
import io
import json
import math
import struct
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

STEP = timedelta(minutes=30)
LIMIT = 60.3
FROZEN = "16283fb8f268b17000f3415e53ec57681d346aff25b26c41170ae68279292f16"
TRACE = "a5934087b356c1b090a188c6523835b1155613a05abb5b92143ec80c9b00e9a3"
# Sorted, nonmissing, UTC ISO timestamps mapped to float FNU. 2025 comes from
# the original station trace. 2026 comes directly from three approved USGS files.
SOURCES = {
    "hackberry_2025": "ad401f9164344df89b3bcc29802d246e1a9d1e8c65d4954ce5e009aa4893da2c",
    "empire_2025": "32794970c4de4e9a451f6c3c83eb42ad6e63af0b5aa0a3c65338ad7ca7bd736f",
    "hackberry_2026": "479cdb16b3140768d676bce009d3cdb5ca8ed9c06c2b4aeea57e042b8c62083a",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checked(path, digest):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == digest, f"Digest mismatch for {path.name}")
    return raw


def stamp(text):
    t = datetime.fromisoformat(text)
    require(t.utcoffset() == timedelta(0), "Expected UTC")
    return t.astimezone(UTC)


def tensors(raw):
    """Read fixed, authenticated F32 tensors. No framework or ONNX inference runtime."""
    size = struct.unpack_from("<Q", raw)[0]
    data = {}
    for key, header in json.loads(raw[8 : 8 + size]).items():
        if key == "__metadata__":
            continue
        require(header["dtype"] == "F32", "Unexpected model precision")
        dims = header["shape"]
        values = struct.unpack_from(f"<{math.prod(dims)}f", raw, 8 + size + header["data_offsets"][0])
        data[key] = values if len(dims) == 1 else list(zip(*[iter(values)] * dims[-1], strict=True))
    return data


def load_models(folder):
    spec = json.loads(checked(folder / "frozen.json", FROZEN))
    require(spec["cutoff_fnu"] == LIMIT, "Cutoff drift")
    models = spec["models"]
    for h, m in models.items():
        stem = f"rise-{h}m"
        checked(folder / f"{stem}-field.onnx", m["onnx"]["sha256"])
        m["params"] = {}
        for part in ("base", "adapter"):
            raw = checked(folder / f"{stem}-{part}.safetensors", m[part]["sha256"])
            m["params"].update(tensors(raw))
    return models


def rescore(model, x):
    def dot(a, b):
        return sum(i * j for i, j in zip(a, b, strict=True))

    def scale(p):
        return [(v - m) / s for v, m, s in zip(x, p["mean"], p["scale"], strict=True)]

    def sigmoid(z):
        return 1 / (1 + math.exp(-z))

    p = model["params"]
    lr = model["logistic"]
    linear = sigmoid(dot(scale(lr), lr["coefficient"]) + lr["intercept"])
    f = scale(p)
    hidden = [max(0, dot(w, f) + b) for w, b in zip(p["input_layer.weight"], p["input_layer.bias"], strict=True)]
    down = [dot(w, hidden) for w in p["hidden.lora_down.weight"]]
    layer = [
        max(0, dot(w, hidden) + b + model["adapter"]["scale"] * dot(u, down))
        for w, b, u in zip(p["hidden.weight"], p["hidden.bias"], p["hidden.lora_up.weight"], strict=True)
    ]
    return sigmoid(dot(p["output_layer.weight"][0], layer) + p["output_layer.bias"][0]), linear


def lead(values, i, minutes):
    for n in range(1, minutes // 30 + 1):
        if i + n >= len(values) or values[i + n] is None:
            return -1
        if values[i + n] > LIMIT:
            return n * 30
    return 0


def inspect_grid(cohort, rows, models, ref):
    year = int(cohort[-4:])
    start = datetime(year, 1, 1, 0, 15 if cohort == "empire_2025" else 0, tzinfo=UTC)
    require(len(rows) == (13104 if year == 2026 else 17520), "Grid length mismatch")
    times = [stamp(r["at_utc"]) for r in rows]
    require(all(t == start + i * STEP for i, t in enumerate(times)), "Gap, duplicate or grid shift")
    values = [float(r["fnu"]) if r["fnu"] else None for r in rows]
    measured = {t.isoformat(): v for t, v in zip(times, values, strict=True) if v is not None}
    digest = sha256(json.dumps(measured, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(digest == SOURCES[cohort], "Published reading or timestamp changed")
    signals = {k: {} for k in ("both", "current", "logistic", "short", "long")}
    errors = {"lora": 0.0, "logistic": 0.0}
    calls = Counter()
    for i, row in enumerate(rows):
        scores = [row[f"{k}_{h}"] for k in errors for h in ("30", "120")]
        if i < 4 or None in values[i - 4 : i + 1] or values[i] > LIMIT:
            require(not any(scores), f"Score at ineligible check {i}")
            continue
        v = math.log1p(values[i])
        x = struct.unpack("<3f", struct.pack("<3f", v, v - math.log1p(values[i - 1]), v - math.log1p(values[i - 4])))
        for h, m in models.items():
            for k, expected in zip(errors, rescore(m, x), strict=True):
                score = float(row[f"{k}_{h}"])
                delta = abs(score - expected)
                require(
                    0 <= score <= 1 and delta <= (1e-5 if k == "lora" else 1e-12), f"{k} score mismatch at check {i}"
                )
                errors[k] = max(errors[k], delta)
                limit = m["triggers"][k]
                require((score >= limit) == (expected >= limit), "Threshold decision drift")
                if score >= limit:
                    name = "both" if k == "lora" else "logistic"
                    side = "short" if h == "30" else "long"
                    signals[name][i] = "both" if i in signals[name] else side
                    if k == "lora":
                        signals[side][i] = side
        if values[i] >= models["30"]["triggers"]["current"]:
            signals["current"][i] = "current"
        calls["eligible"] += 1
        if ref is not None:
            original = ref["rows"][i]
            require([values[i], float(scores[0]), float(scores[1])] == original[:3], "Trace score drift")
            flags = []
            for method in ("short", "long", "current"):
                flags.append(0 if i not in signals[method] else 2 if calls[method, times[i].date()] else 1)
                calls[method, times[i].date()] += i in signals[method]
            require(flags + [lead(values, i, h) for h in (30, 120)] == original[3:], "Original decision or lead drift")
    info = dict(
        observations=len(measured), eligible=calls["eligible"], observation_sha256=digest, max_score_error=errors
    )
    return times, values, signals, info


def schedules(signals, receipts):
    daily = {}
    budgets = {}
    for method, hits in signals.items():
        days = {}
        for i in hits:
            days.setdefault(receipts[i].date(), i)
        daily[method] = list(days.values())
        budgets[method] = Counter(day.strftime("%Y-%m") for day in days)
        yield "native", method, daily[method]
    common = budgets["both"] & budgets["logistic"] & budgets["current"]
    for method in ("both", "logistic", "current"):
        left = common.copy()
        kept = []
        for i in daily[method]:
            month = receipts[i].strftime("%Y-%m")
            if left[month]:
                kept.append(i)
                left[month] -= 1
        yield "monthly", method, kept


def recount(selected, values, lag, h):
    seen = set()
    stat = dict.fromkeys(("detected", "useful", "late", "false", "unknown", "repeat", "jumps", "early_jumps"), 0)
    for i in selected:
        d = lead(values, i, h)
        event = i + d // 30
        if d <= 0:
            stat["unknown" if d < 0 else "false"] += 1
        elif event in seen:
            stat["repeat"] += 1
        else:
            seen.add(event)
            stat["detected"] += 1
            stat["useful" if d > lag else "late"] += 1
            if max(values[event - 5 : event]) <= LIMIT and round(values[event - 1] - values[event - 2], 6) >= 10:
                stat["jumps"] += 1
                stat["early_jumps"] += d - lag >= 60
    return dict(reviews=len(selected), **stat)


def keyed(rows, extra):
    data = {}
    for r in rows:
        key = (r["cohort"], int(r["delay_min"]), r["policy"], r["method"], extra(r))
        require(key not in data, f"Duplicate row {key}")
        data[key] = r
    return data


def validate(root, folder):
    models = load_models(folder)
    raw = {name: (root / f"{name}.csv").read_bytes() for name in ("grid", "reviews", "metrics")}
    tables = {name: csv.DictReader(io.StringIO(b.decode())) for name, b in raw.items()}
    review = keyed(tables["reviews"], lambda r: stamp(r["at_utc"]))
    metrics = keyed(tables["metrics"], lambda r: int(r["horizon_min"]))
    grids = defaultdict(list)
    for r in tables["grid"]:
        grids[r["cohort"]].append(r)
    require(set(grids) == set(SOURCES), "Unexpected cohort set")
    trace = root.parent / "HydroShield-station-replay.json"
    reference = {}
    if trace.exists():
        for series in json.loads(checked(trace, TRACE))["stations"]:
            reference["hackberry_2025" if series["id"] == "USGS-073802512" else "empire_2025"] = series
    result = dict(
        cohorts={},
        reviews=len(review),
        metric_rows=len(metrics),
        model_manifest_sha256=FROZEN,
        reference_sha256=TRACE if reference else None,
        sha256={n + ".csv": sha256(b).hexdigest() for n, b in raw.items()},
    )
    for cohort, rows in grids.items():
        times, values, signals, info = inspect_grid(cohort, rows, models, reference.get(cohort))
        result["cohorts"][cohort] = info
        for lag in (0, 15, 30, 60, 120):
            receipts = [t + timedelta(minutes=lag) for t in times]
            for policy, method, chosen in schedules(signals, receipts):
                key = (cohort, lag, policy, method)
                for i in chosen:
                    row = review.pop((*key, times[i]), None)
                    require(
                        row
                        and stamp(row["receipt_utc"]) == receipts[i]
                        and row["signal"] == signals[method][i]
                        and all(int(row[f"lead_{h}"]) == lead(values, i, h) for h in (30, 120)),
                        f"Review mismatch {key} {times[i]}",
                    )
                for h in (30, 120):
                    row = metrics.pop((*key, h), None)
                    require(row is not None, f"Missing metric {key} {h}")
                    for k, v in recount(chosen, values, lag, h).items():
                        require(int(row[k]) == v, f"Metric mismatch {key} {h} {k}")
    require(not review and not metrics, "Unexpected reviews or metric rows")
    return {"status": "pass", "deployment_authorized": False, **result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "models", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = validate(args.root, args.models)
    with args.output.open("x", encoding="utf-8") as fp:
        json.dump(report, fp, indent=2, sort_keys=True, allow_nan=False)
        fp.write("\n")
    print(f"Verified {report['reviews']} reviews and {report['metric_rows']} metric rows.")
