"""Small one-feature probes for the frozen USGS study. No neural weights are fitted here."""

from datetime import UTC, datetime
from math import isfinite, log1p
from statistics import pstdev

import numpy as np
from scipy.special import expit, logit
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from hydroshield.cli.audit_rise_errors import FROZEN, pinned
from hydroshield.cli.replay_public_onnx import load_model, score
from hydroshield.evaluation.rise_replay import STEP, origins, outcome
from hydroshield.evaluation.usgs_buoy_transfer import year_source

CUTOFF = 60.3
SPLIT = datetime(2024, 10, 1, tzinfo=UTC)
FEATURES = (
    "gap",
    "positive_step",
    "acceleration",
    "volatility",
    "rising_run",
    "prior_peak",
    "recent_high",
    "position",
)
PATTERNS = ("recent_high", "jump", "sustained_rise", "rebound", "drop", "flat_or_falling")
BASE = (0, 1, 2)
EXPERIMENTS = {
    "control": BASE,
    **{name: (*BASE, j + 3) for j, name in enumerate(FEATURES)},
    "combined": tuple(range(3 + len(FEATURES))),
}


def transform(history):
    if len(history) != 5 or any(v is None or not isfinite(v) or v < 0 for v in history):
        raise ValueError("Need five observed nonnegative FNU readings")
    if history[-1] > CUTOFF:
        raise ValueError("Ineligible above-cutoff check")
    first, _, prev2, prev, x = history
    level = log1p(x)
    peak = max(history[:-1])
    span = max(history) - min(history)
    move = round(x - prev, 6)
    run = 0
    for j in (4, 3, 2, 1):
        if history[j] <= history[j - 1]:
            break
        run += 1
    extra = (
        CUTOFF - x,
        max(0.0, move),
        round(move - (prev - prev2), 6),
        pstdev(history),
        run,
        peak,
        int(peak > CUTOFF),
        (x - min(history)) / span if span else 0.5,
    )
    return (level, level - log1p(prev), level - log1p(first), *extra)


def pattern(history):
    transform(history)
    latest = round(history[-1] - history[-2], 6)
    if max(history[:-1]) > CUTOFF:
        return "recent_high"
    if latest >= 10:
        return "jump"
    if latest > 0:
        return "sustained_rise" if history[-2] > history[-3] else "rebound"
    return "drop" if latest <= -10 else "flat_or_falling"


def block(readings):
    queue = origins(readings, CUTOFF)
    histories = [[readings[q.at - k * STEP] for k in (4, 3, 2, 1, 0)] for q in queue]
    return queue, np.asarray([transform(x) for x in histories], dtype=np.float32)


def arm_scores(fits, x, frozen, fnu):
    values = {"lora": np.asarray(frozen, dtype=float), "current": np.asarray(fnu, dtype=float)}
    logits = {name: model.decision_function(x[:, EXPERIMENTS[name]]) for name, model in fits.items()}
    control = logits["control"]
    values["logistic"] = expit(control)
    base = logit(np.clip(values["lora"], 1e-7, 1 - 1e-7))
    for name in (*FEATURES, "combined"):
        values["logistic+" + name] = expit(logits[name])
        values["lora+" + name] = expit(base + (logits[name] - control))
    if any(not np.isfinite(s).all() for s in values.values()):
        raise ValueError("Nonfinite probe score")
    return values


def prepare(root):
    """Only Empire 2023 and 2024 are accessible to fitting and calibration."""
    run = root / "models/usgs-rise-study-v1"
    frozen = pinned(run / "frozen.json", FROZEN)
    if frozen["cutoff_fnu"] != CUTOFF:
        raise ValueError("Outcome cutoff changed")
    early, _, s1 = year_source(root, 2023)
    later, _, s2 = year_source(root, 2024)
    if [s1, s2] != frozen["sources"]:
        raise ValueError("Development archive mismatch")
    train = [early, {t: v for t, v in later.items() if t < SPLIT}]
    calibration = {t: v for t, v in later.items() if t >= SPLIT}
    cohorts = [block(data) for data in train]
    calibration_origins, calx = block(calibration)
    result = {}
    for h in (30, 120):
        original = frozen["models"][str(h)]
        samples, labels = [], []
        for data, (queue, features) in zip(train, cohorts, strict=True):
            for row, vector in zip(queue, features, strict=True):
                y = outcome(row.at, data, CUTOFF, h)
                if y.known:
                    samples.append(vector)
                    labels.append(int(y.crossing is not None))
        x, y = np.asarray(samples, dtype=np.float32), np.asarray(labels, dtype=np.float32)
        fits = {}
        for name, columns in EXPERIMENTS.items():
            pipe = make_pipeline(StandardScaler(), LogisticRegression(C=1, max_iter=1000))
            pipe.fit(x[:, columns], y)
            fits[name] = pipe
        engine = load_model(run, f"rise-{h}m", original)
        neural = [score(engine, q.features) for q in calibration_origins]
        cal = arm_scores(fits, calx, neural, [q.current for q in calibration_origins])
        triggers = {name: float(np.quantile(v, 0.95)) for name, v in cal.items()}
        for name in ("lora", "current", "logistic"):
            if not np.isclose(triggers[name], original["triggers"][name], rtol=0, atol=1e-6):
                raise ValueError(f"Unmatched historical calibration for {name}")
            triggers[name] = original["triggers"][name]
        details = {
            "training_windows": len(samples),
            "positive_windows": sum(labels),
            "calibration_checks": len(calibration_origins),
            "triggers": triggers,
            "logistic_probes": {},
        }
        for name, pipe in fits.items():
            scaler, model = pipe.steps[0][1], pipe.steps[1][1]
            details["logistic_probes"][name] = {
                "columns": EXPERIMENTS[name],
                "mean": scaler.mean_.tolist(),
                "scale": scaler.scale_.tolist(),
                "coef": model.coef_[0].tolist(),
                "intercept": float(model.intercept_[0]),
            }
        result[h] = fits, details
    return result
