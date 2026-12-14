# Independent replay of the published 2025 USGS Hackberry Bay record.
# Read-only inputs. No imports from HydroShield.
import argparse
import csv
import hashlib
import json
import math
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

import numpy as np
import onnxruntime as ort
from safetensors.numpy import load_file

if __name__ != "__main__":
    raise RuntimeError("Use this independent verification script from the command line")
if not __debug__:
    raise RuntimeError("Run without Python optimization so assertions are enabled")
parser = argparse.ArgumentParser(description="Independently check the archived Hackberry Bay results.")
parser.add_argument("--data-root", type=Path, required=True)
parser.add_argument("--study", type=Path, default=Path("outputs/Station-replay"))
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
raw = args.data_root / "data/raw/usgs-073802512-2025"
run = args.data_root / "models/usgs-rise-study-v1"
staged = args.study
ort.disable_telemetry_events()


def load(f):
    return json.loads(f.read_text())


def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def sigmoid(logits):
    return 1 / (1 + np.exp(-logits))


assert sha(run / "frozen.json") == "16283fb8f268b17000f3415e53ec57681d346aff25b26c41170ae68279292f16"
assert sha(raw / "sources.json") == "8cce38aed517bf3db1a739c2f82a52900f092d744424411b321fc8c0d57114e3"
frozen = load(run / "frozen.json")
cap = frozen["cutoff_fnu"]
assert cap == 60.3
start = datetime(2025, 1, 1, tzinfo=UTC)
slots = 365 * 48
v = {}
for rec in load(raw / "sources.json")["files"]:
    p = raw / rec["name"]
    assert sha(p) == rec["sha256"]
    if p.suffix != ".csv":
        continue
    with p.open() as fh:
        for row in csv.DictReader(fh):
            assert (
                row["monitoring_location_id"],
                row["time_series_id"],
                row["approval_status"],
                row["qualifier"],
            ) == ("USGS-073802512", "ff35c1e5697d45f8bcb183b0689a81ee", "Approved", "")
            n = (datetime.fromisoformat(row["time"]) - start).total_seconds() / 1800
            assert n.is_integer() and 0 <= n < slots and n not in v
            v[int(n)] = float(row["value"])
assert len(v) == 13572
observed = {t for t in v if v.get(t - 1, math.inf) <= cap < v[t]}
eligible = [t for t in range(slots) if v.get(t, math.inf) <= cap and all(j in v for j in range(t - 4, t))]
log = {t: math.log1p(x) for t, x in v.items()}
features = np.array([[log[t], log[t] - log[t - 1], log[t] - log[t - 4]] for t in eligible])
trace = [[v.get(t)] + [None] * 7 for t in range(slots)]


def lead(t, h):
    for delay in range(30, h + 1, 30):
        at = t + delay // 30
        if at not in v:
            return -1
        if v[at] > cap:
            return delay
    return 0


def stats(selected, leads, reachable):
    found = {}
    for t in sorted(selected):
        if leads[t] > 0:
            found.setdefault(t + leads[t] // 30, leads[t])
    assert set(found) <= reachable
    pos = sum(leads[t] > 0 for t in selected)
    unk = sum(leads[t] < 0 for t in selected)
    n = len(selected)
    return dict(
        reviews=n,
        detected=len(found),
        missed=len(reachable) - len(found),
        false=n - pos - unk,
        unknown=unk,
        repeated_hits=pos - len(found),
        median_first_lead_minutes=median(found.values()),
        positive_review_fraction_bounds=[pos / n, (pos + unk) / n],
    ), set(found)


def average_precision(scores, leads):
    count = Counter(scores[t] for t in scores if leads[t] >= 0)
    hits = Counter(scores[t] for t in scores if leads[t] > 0)
    n = p = 0
    terms = []
    for level in sorted(count, reverse=True):
        n += count[level]
        p += hits[level]
        terms.append(hits[level] * p / n)
    return math.fsum(terms) / p


out = {}
for idx, h in enumerate([30, 120]):
    m = frozen["models"][str(h)]
    graph = run / f"rise-{h}m-field.onnx"
    base = run / f"rise-{h}m-base.safetensors"
    adapt = run / f"rise-{h}m-adapter.safetensors"
    assert all(
        sha(path) == m[key]["sha256"] for path, key in [(graph, "onnx"), (base, "base"), (adapt, "adapter")]
    )
    model = ort.InferenceSession(str(graph), providers=["CPUExecutionProvider"])
    x = features.astype(np.float32)
    lora = np.asarray([model.run(["score"], {"fields": z.reshape(1, 3)})[0].item() for z in x])
    b = load_file(base)
    a = load_file(adapt)
    f = np.maximum(0, ((x - b["mean"]) / b["scale"]) @ b["input_layer.weight"].T + b["input_layer.bias"])
    g = f @ b["hidden.weight"].T + b["hidden.bias"]

    def final(g):
        return sigmoid((np.maximum(0, g) @ b["output_layer.weight"].T + b["output_layer.bias"]).flatten())

    merged = final(
        g + m["adapter"]["scale"] * (f @ a["hidden.lora_down.weight"].T @ a["hidden.lora_up.weight"].T)
    )
    err = float(np.abs(merged - lora).max())
    assert err < 1e-5 and np.all((merged >= m["triggers"]["lora"]) == (lora >= m["triggers"]["lora"]))
    z = m["logistic"]
    logistic = sigmoid(((x.astype(np.float64) - z["mean"]) / z["scale"]) @ z["coefficient"] + z["intercept"])
    all_scores = {
        "lora": lora,
        "logistic": logistic,
        "base": final(g),
        "current": [v[t] for t in eligible],
        "slope": features[:, 1],
    }
    forecast = {}
    hits_by_method = {}
    for name, values in all_scores.items():
        scores = {t: float(s) for t, s in zip(eligible, values)}
        trigger = m["triggers"][name]
        reviews = {}
        flags = {}
        for t, s in scores.items():
            flags[t] = 0 if s < trigger else (1 if reviews.setdefault(t // 48, t) == t else 2)
            if name == "lora":
                trace[t][1 + idx], trace[t][3 + idx] = s, flags[t]
            if name == "current":
                trace[t][5] = flags[t]
        top = sorted(eligible, key=lambda t: (-scores[t], t))[: len(eligible) // 20]
        leads = {t: lead(t, h) for t in eligible}
        for t, delay in leads.items():
            trace[t][6 + idx] = delay
        reachable = {t + d // 30 for t, d in leads.items() if d > 0}
        assert reachable <= observed
        known = sum(xlead >= 0 for xlead in leads.values())
        positive = sum(xlead > 0 for xlead in leads.values())
        verdict, hits = stats(reviews.values(), leads, reachable)
        hits_by_method[name] = hits
        forecast[name] = {
            **verdict,
            "equal_budget": stats(top, leads, reachable)[0],
            "ap": average_precision(scores, leads),
            "trigger": trigger,
        }
    intervals = {}
    for name in ("current", "logistic"):

        def count(method):
            return np.bincount([i // 336 for i in hits_by_method[method]], minlength=53)

        delta = count("lora") - count(name)
        totals = np.sort(delta[np.random.default_rng(42).integers(53, size=(2000, 53))].sum(axis=1))
        intervals[name] = {"difference": int(delta.sum()), "interval_95": totals[[49, 1949]].tolist()}
    out[str(h)] = {
        "eligible_origins": len(eligible),
        "eligible_days": len({t // 48 for t in eligible}),
        "unknown_windows": len(eligible) - known,
        "positive_windows": positive,
        "known_prevalence": positive / known,
        "observed_crossings": len(observed),
        "eligible_crossings": len(reachable),
        "unreachable_crossings": len(observed - reachable),
        "methods": forecast,
        "onnx_sha256": sha(graph),
        "paired_crossing_differences": intervals,
        "parity": dict(samples=len(eligible), maximum_absolute_error=err, changed_decisions=0),
    }
    print(h, "Max ONNX discrepancy vs independent NumPy safetensors:", err)
    print(
        h,
        "Eligible, unknown, positive windows, observed, reachable:",
        len(eligible),
        len(eligible) - known,
        positive,
        len(observed),
        len(reachable),
    )
    print(h, "LoRA:", forecast["lora"])

report = load(staged / "HydroShield-external-rise.json")
archive = load(staged / "HydroShield-station-replay.json")
stored = next(s for s in archive["stations"] if s["id"] == "USGS-073802512")
assert sha(run / "frozen.json") == report["frozen_sha256"] == archive["frozen_sha256"]
assert sha(raw / "sources.json") == report["test_source"]["manifest_sha256"] == stored["source_sha256"]
assert stored["observations"] == len(v) and datetime.fromisoformat(stored["start"]) == start
assert (
    stored["cutoff_fnu"] == cap
    and len(stored["rows"]) == slots
    and all(len(row) == 8 for row in stored["rows"])
)
assert len({t // 48 for t in v}) == report["test_source"]["dates_with_readings"]
diffs = []


def compare(a, b, k=""):
    if isinstance(a, dict):
        for key in a:
            compare(a[key], b[key], k + "/" + key)
    elif isinstance(a, float):
        if not math.isclose(a, b, rel_tol=0, abs_tol=1e-12):
            diffs.append([k, a, b])
    elif a != b:
        diffs.append([k, a, b])


compare(out, report["forecasts"])
disagreed = Counter(i for a, b in zip(trace, stored["rows"], strict=True) for i in range(8) if a[i] != b[i])
print("Report discrepancies:", diffs)
print("Trace discrepancies by field:", disagreed)
print("Trace flag counts:", [Counter(r[i] for r in trace) for i in range(3, 8)])
with args.output.open("x", encoding="utf-8") as stream:
    stream.write(
        json.dumps({"computed": out, "differences": diffs, "trace_field_mismatches": disagreed}, indent=2)
        + "\n"
    )
assert not diffs and not disagreed
