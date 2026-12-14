"""Pinned Hackberry data, past-only joins, frozen-score corrections."""

import csv
import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from math import isfinite

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logit

from hydroshield.cli.audit_rise_errors import FROZEN, pinned
from hydroshield.cli.replay_public_onnx import load_model, score
from hydroshield.evaluation.rise_feature_probes import CUTOFF, SPLIT, pattern
from hydroshield.evaluation.rise_replay import STEP, origins, outcome

START = datetime(2024, 1, 1, tzinfo=UTC)
TEST = datetime(2025, 1, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)
ARM = {
    "level": ("level",),
    "flow": ("flow",),
    "gao": ("gao",),
    "nbg": ("nbg",),
    "mud": ("mud",),
    "hydro": ("level", "flow"),
    "all_gao": ("level", "flow", "gao"),
    "all_nbg": ("level", "flow", "nbg"),
}
UNITS = {"level": "ft", "mud": "ft", "flow": "cfs", "gao": "mm", "nbg": "mm"}
INPUTS = {
    "level": ("level/measurements.csv", "level_ft"),
    "flow": ("flow/measurements.csv", "flow_cfs"),
    "mud": ("level/mud-lake/measurements.csv", "level_ft"),
    "gao": ("rain/screened.csv", "value_mm"),
    "nbg": ("rain/screened_nbg.csv", "value_mm"),
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read_series(path, field):
    points = {}
    with path.open(newline="") as f:
        for r in csv.DictReader(f):
            at = datetime.fromisoformat(r["time_utc"])
            v = float(r[field])
            grid = at.minute == 55 if field == "value_mm" else at.minute % 15 == 0
            if (
                at.tzinfo != UTC
                or not grid
                or at.second
                or at.microsecond
                or at in points
                or not isfinite(v)
                or (field == "value_mm" and v < 0)
            ):
                raise ValueError(f"Bad observation {path.name} at {at}")
            points[at] = v
    if not points or sorted(points) != list(points):
        raise ValueError("Empty or unordered series")
    return points


def development(folder):
    source = json.loads((folder / "sources.json").read_bytes())
    for item in source["files"]:
        if digest(folder / item["name"]) != item["sha256"]:
            raise ValueError("Turbidity source changed")
    points = {}
    check = {
        "monitoring_location_id": "USGS-073802512",
        "time_series_id": "ff35c1e5697d45f8bcb183b0689a81ee",
        "parameter_code": "63680",
        "statistic_id": "00011",
        "unit_of_measure": "_FNU",
        "approval_status": "Approved",
        "qualifier": "",
    }
    for q in range(1, 5):
        with (folder / f"2024-Q{q}.csv").open(newline="") as f:
            for r in csv.DictReader(f):
                t = datetime.fromisoformat(r["time"])
                if (
                    t.tzinfo != UTC
                    or t.year != 2024
                    or (t.month - 1) // 3 + 1 != q
                    or t in points
                    or (t - START) % STEP
                    or any(r[k] != v for k, v in check.items())
                    or [float(r[k]) for k in ("x", "y")] != [-90.04119470791454, 29.398580280129266]
                ):
                    raise ValueError("Invalid development observation")
                points[t] = float(r["value"])
    if len(points) != 15378 or len(points) != json.loads((folder / "counts.json").read_bytes())["numberMatched"]:
        raise ValueError("Incomplete development archive")
    return [{t: v for t, v in points.items() if t < SPLIT}, {t: v for t, v in points.items() if t >= SPLIT}]


def align(at, sources, lag, start):
    """Fixed anchors avoid substituting a stale sample after an outage."""
    if at.tzinfo != UTC or at < start or (at - START) % STEP or lag not in (1, 4):
        raise ValueError("Wrong analysis clock")
    cutoff = at - HOUR * lag
    record = {"check_utc": at.isoformat(), "lag_h": lag}
    for key, points in sources.items():
        rain = key in ("gao", "nbg")
        end = cutoff.replace(minute=55) - HOUR if rain else cutoff
        offsets = range(6) if rain else (0, 1, 6)
        readings = [points.get(end - k * HOUR) if end - (k + int(rain)) * HOUR >= start else None for k in offsets]
        # Anchor is the required timestamp. Only report an observation time if it exists.
        record[key + "_required_utc"] = end.isoformat()
        record[key + "_observed_utc"] = end.isoformat() if readings[0] is not None else None
        record[key + "_age_min"] = int((at - end).total_seconds() / 60) if readings[0] is not None else None
        record[key + "_" + UNITS[key]] = readings[0]
        for h in (3, 6) if rain else (1, 6):
            if rain:
                v = sum(readings[:h]) if None not in readings[:h] else None
                name = f"{key}_{h}h_mm"
            else:
                earlier = readings[1 if h == 1 else 2]
                v = readings[0] - earlier if earlier is not None and readings[0] is not None else None
                name = f"{key}_delta_{h}h_{UNITS[key]}"
            record[name] = round(v, 6) if v is not None else None
    return record


def features(records):
    columns = {}
    for key, u in UNITS.items():
        names = [key + "_" + u] + (
            [f"{key}_{h}h_mm" for h in (3, 6)] if u == "mm" else [f"{key}_delta_{h}h_{u}" for h in (1, 6)]
        )
        a = np.asarray([[r[n] for n in names] for r in records], float)
        columns[key] = np.log1p(a) if u == "mm" else a
    return {arm: np.column_stack([columns[k] for k in keys]) for arm, keys in ARM.items()}


def labels(queue, points, horizon):
    rows = []
    for q in queue:
        y = outcome(q.at, points, CUTOFF, horizon)
        if not y.known:
            rows.append([-1, -1])
        elif y.crossing is None:
            rows.append([0, 0])
        else:
            kind = pattern([points[y.crossing - k * STEP] for k in (5, 4, 3, 2, 1)])
            rows.append([1, int(kind == "jump")])
    return dict(zip(("rise", "jump"), np.array(rows).T, strict=True))


def prepare(root, parts):
    run = root / "models/usgs-rise-study-v1"
    frozen = pinned(run / "frozen.json", FROZEN)
    if frozen["cutoff_fnu"] != CUTOFF:
        raise ValueError("Wrong threshold")
    queues = [origins(p, CUTOFF) for p in parts]
    dev = {}
    for h in (30, 120):
        spec = frozen["models"][str(h)]
        engine = load_model(run, f"rise-{h}m", spec)
        train, cal = [np.asarray([score(engine, q.features) for q in queue]) for queue in queues]
        dev[h] = (train, cal, labels(queues[0], parts[0], h))
    return [[q.at for q in qlist] for qlist in queues], dev


def logodds(p):
    return logit(np.clip(p, 1e-7, 1 - 1e-7))


def fit_correction(p, y, x):
    ok = (y >= 0) & np.isfinite(x).all(axis=1)
    z = x[ok]
    offset = logodds(p[ok])
    train = y[ok]
    if len(np.unique(train)) < 2:
        raise ValueError("Insufficient covered training cases")
    center, scale = z.mean(axis=0), z.std(axis=0)
    scale[scale == 0] = 1.0
    z = np.column_stack([np.ones(len(z)), (z - center) / scale])

    def loss(b):
        s = offset + z @ b
        return (np.logaddexp(0, s) - train * s).sum() + 0.5 * b[1:] @ b[1:], z.T @ (expit(s) - train) + np.r_[
            0.0, b[1:]
        ]

    result = minimize(
        loss,
        np.zeros(z.shape[1]),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": 1000, "ftol": 1e-13, "gtol": 1e-8},
    )
    if not result.success or not np.isfinite(result.x).all():
        raise ValueError(result.message)
    return dict(
        train_checks=int(ok.sum()),
        train_positive_checks=int(train.sum()),
        mean=center.tolist(),
        scale=scale.tolist(),
        intercept=float(result.x[0]),
        coef=result.x[1:].tolist(),
    )


def corrected(p, x, fit):
    ok = np.isfinite(x).all(axis=1)
    s = logodds(p[ok]) + fit["intercept"] + ((x[ok] - fit["mean"]) / fit["scale"]) @ fit["coef"]
    return ok, s


def calibrate(p, x, fit, trigger):
    ok, s = corrected(p, x, fit)
    count = int((p[ok] >= trigger).sum())
    if not 0 < count < len(s):
        raise ValueError("Insufficient calibration support")
    sorted_scores = np.sort(s)
    low, high = sorted_scores[-count - 1 : -count + 1] if count > 1 else sorted_scores[-2:]
    if high <= low:
        raise ValueError("Unable to preserve trigger rate with ties")
    shift = float(logodds(trigger) - (low + high) / 2)
    if int((expit(s + shift) >= trigger).sum()) != count:
        raise ValueError("Calibration count drift")
    return dict(**fit, calibration_checks=int(ok.sum()), calibration_qualified=count, shift=shift)


def apply(p, x, fit):
    ok, s = corrected(p, x, fit)
    result = p.copy()
    result[ok] = expit(s + fit["shift"])
    return result


def build_fits(matrices, dev, triggers):
    train, cal = matrices
    fits = {}
    for h, (p, q, ys) in dev.items():
        for target, y in ys.items():
            for arm in ARM:
                fitted = fit_correction(p, y, train[arm])
                fits[h, target, arm] = calibrate(q, cal[arm], fitted, triggers[str(h)])
    return fits
