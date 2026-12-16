"""Run a normal-only defensive screen on public simulated BATADAL telemetry."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn import __version__ as sklearn_version
from sklearn.decomposition import PCA

from hydroshield.evaluation import replay_scores as scores
from hydroshield.evaluation.replay_scores import ReviewState, review_states


PUBLISHER = "https://www.batadal.net/data.html"
NORMAL_SOURCE = "BATADAL_dataset03.csv"
DIAGNOSTIC_SOURCE = "BATADAL_dataset04.csv"
SOURCE_SHA256 = {
    NORMAL_SOURCE: "8ca6cb851242254d2605b5a53ba3ba5009e2213a545d65396615f1ce0b426e1b",
    DIAGNOSTIC_SOURCE: "4746beab2cfcdb5e68c7fa197a7522aecb70189d61dcc3eb1f870d2ce387068b",
}
HOURS_PER_DAY = 24
FIT_DAYS, CALIBRATION_DAYS, NORMAL_EVALUATION_DAYS = 273, 46, 46
EXPECTED_NORMAL_ROWS = (FIT_DAYS + CALIBRATION_DAYS + NORMAL_EVALUATION_DAYS) * HOURS_PER_DAY + 1
EXPECTED_DIAGNOSTIC_ROWS = 4_177
CALIBRATION_QUANTILE = 0.995
PCA_VARIANCE = 0.95
MAD_SCALE = 1.4826
UNKNOWN_FLAG = -999


@dataclass(frozen=True)
class Series:
    time: pd.DatetimeIndex
    signals: pd.DataFrame
    flags: np.ndarray


def read_series(path: Path) -> Series:
    source = SOURCE_SHA256.get(path.name)
    if source is None:
        raise ValueError("expected one of the registered BATADAL development files")
    payload = path.read_bytes()
    if sha256(payload).hexdigest() != source:
        raise ValueError(f"{path.name} differs from the registered source digest")
    frame = pd.read_csv(BytesIO(payload))
    frame.columns = frame.columns.str.strip()
    time = pd.DatetimeIndex(pd.to_datetime(frame["DATETIME"], format="%d/%m/%y %H"))
    step = np.diff(time.to_numpy(dtype="datetime64[s]"))
    if len(time) < 2 or not (step == np.timedelta64(1, "h")).all():
        raise ValueError("BATADAL input must be in complete chronological hourly order")
    signals = frame.loc[:, frame.columns.str.startswith(("L_", "P_"))]
    if not frame.columns.is_unique or signals.empty or not np.isfinite(signals.to_numpy(dtype=float)).all():
        raise ValueError("BATADAL input must have unique columns and finite measured pressure and level")
    return Series(time, signals.astype(float), frame["ATT_FLAG"].to_numpy())


def sustained_reviews(scores: np.ndarray, threshold: float) -> tuple[np.ndarray, np.ndarray]:
    exceeded = scores > threshold
    confirmed = np.r_[False, exceeded[:-1] & exceeded[1:]]
    starts = np.flatnonzero(confirmed & ~np.r_[False, confirmed[:-1]])
    return confirmed, starts


def score_positive_windows(flags: np.ndarray, starts: np.ndarray) -> dict:
    positive = flags == 1
    boundaries = np.flatnonzero(np.diff(np.r_[False, positive, False])).reshape(-1, 2)
    delays = []
    for onset, end in boundaries:
        position = np.searchsorted(starts, onset)
        if position < len(starts) and starts[position] < end:
            delays.append(int(starts[position] - onset))
    detected, total = len(delays), len(boundaries)
    return {
        "labelled_positive_windows": total,
        "detected_windows": detected,
        "missed_windows": total - detected,
        "positive_window_recall": detected / total if total else None,
        "delays_hours_from_first_known_positive": sorted(delays),
        "median_delay_hours_among_detected_windows": float(np.median(delays)) if delays else None,
    }


def validate_development(normal: Series, diagnostic: Series) -> None:
    if len(normal.time) != EXPECTED_NORMAL_ROWS or set(normal.flags) != {0}:
        raise ValueError("normal development source has unexpected coverage or labels")
    if len(diagnostic.time) != EXPECTED_DIAGNOSTIC_ROWS or set(diagnostic.flags) != {1, UNKNOWN_FLAG}:
        raise ValueError("diagnostic development source has unexpected coverage or labels")
    if normal.time[-1] >= diagnostic.time[0] or normal.time[0] != normal.time[0].normalize():
        raise ValueError("source periods must be disjoint and the normal period begin at a day boundary")
    if not normal.signals.columns.equals(diagnostic.signals.columns):
        raise ValueError("normal and diagnostic measurement columns must match")


def evaluate_screen(calibration: np.ndarray, normal_evaluation: np.ndarray,
                    diagnostic: np.ndarray, flags: np.ndarray) -> dict:
    threshold = float(np.quantile(calibration, CALIBRATION_QUANTILE, method="higher"))
    normal_confirmed, normal_starts = sustained_reviews(normal_evaluation, threshold)
    diag_confirmed, diag_starts = sustained_reviews(diagnostic, threshold)
    positive = flags == 1
    known_starts = int(np.count_nonzero(positive[diag_starts]))
    eligible_days = len(normal_evaluation) // HOURS_PER_DAY
    return {
        "threshold": threshold,
        "normal_evaluation": {
            "eligible_simulated_network_days": eligible_days,
            "false_review_starts": len(normal_starts),
            "false_reviews_per_eligible_network_day": len(normal_starts) / eligible_days,
            "days_with_false_review_start": len(np.unique(normal_starts // HOURS_PER_DAY)),
            "confirmed_hours": int(normal_confirmed.sum()),
        },
        "partially_labelled_diagnostic": {
            **score_positive_windows(flags, diag_starts),
            "known_positive_hours": int(positive.sum()),
            "confirmed_positive_hours": int(np.count_nonzero(diag_confirmed & positive)),
            "unknown_hours": int((~positive).sum()),
            "review_starts_on_unknown_hours": len(diag_starts) - known_starts,
            "review_starts_on_known_positive_hours": known_starts,
            "total_review_starts": len(diag_starts),
            "precision_and_f1": None,
        },
    }


def pca_residual(model: PCA, values: np.ndarray) -> np.ndarray:
    difference = values - model.inverse_transform(model.transform(values))
    return np.sqrt(np.mean(np.square(difference), axis=1))


def count_states(readings: np.ndarray, values: np.ndarray, threshold: float) -> dict[str, int]:
    """Hours in each state a person sees. The raw score is never shown as an index."""
    states = review_states(readings, sustained_reviews(values, threshold)[0])
    return {state.value: states.count(state) for state in ReviewState}


def period(first: pd.Timestamp, last: pd.Timestamp, count: int) -> dict:
    return {"hours": count, "first_source_time": first.isoformat(), "last_source_time": last.isoformat()}


def replay(data_root: Path) -> dict:
    normal = read_series(data_root / NORMAL_SOURCE)
    diagnostic = read_series(data_root / DIAGNOSTIC_SOURCE)
    validate_development(normal, diagnostic)
    fit_end = FIT_DAYS * HOURS_PER_DAY
    calibration_end = fit_end + CALIBRATION_DAYS * HOURS_PER_DAY
    evaluation_end = calibration_end + NORMAL_EVALUATION_DAYS * HOURS_PER_DAY
    normal_values = normal.signals.to_numpy()
    fit = normal_values[:fit_end]
    center = np.median(fit, axis=0)
    scale = MAD_SCALE * np.median(np.abs(fit - center), axis=0)
    retained = scale > 0
    if not retained.any():
        raise ValueError("at least one measured channel must have positive fit-period MAD")

    normal_scaled = (normal_values[:evaluation_end, retained] - center[retained]) / scale[retained]
    diagnostic_scaled = (diagnostic.signals.to_numpy()[:, retained] - center[retained]) / scale[retained]
    calibration = normal_scaled[fit_end:calibration_end]
    evaluation = normal_scaled[calibration_end:]
    periods = (calibration, evaluation, diagnostic_scaled)

    def screen(score) -> dict:
        return evaluate_screen(*(score(values) for values in periods), diagnostic.flags)

    univariate = screen(scores.largest_deviation)
    sources = ["batadal_c_town"] * int(retained.sum())  # Pressure and level channels of one simulated network.
    weighted = screen(lambda values: scores.weighted_mse(values, sources))
    robust = screen(scores.huber)
    pca = PCA(n_components=PCA_VARIANCE, svd_solver="full").fit(normal_scaled[:fit_end])
    multivariate = evaluate_screen(
        pca_residual(pca, calibration), pca_residual(pca, evaluation),
        pca_residual(pca, diagnostic_scaled), diagnostic.flags,
    )
    windows = univariate["partially_labelled_diagnostic"]["labelled_positive_windows"]
    bands = scores.load_bands()
    return {
        "schema_version": 2,
        "evidence_class": "public_simulated_offline_defensive_benchmark",
        "source": {"publisher": PUBLISHER, "verified_file_sha256": SOURCE_SHA256},
        "implementation_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "scores_sha256": sha256(Path(scores.__file__).read_bytes()).hexdigest(),
        "dependencies": {"numpy": np.__version__, "pandas": pd.__version__, "scikit_learn": sklearn_version},
        "scope": "C-Town simulation with partial diagnostic labels and no site or operator conclusions",
        "method": {
            "source_time": "hourly source clock without timezone attribution",
            "normal_fit": period(normal.time[0], normal.time[fit_end - 1], len(fit)),
            "calibration": period(normal.time[fit_end], normal.time[calibration_end - 1], len(calibration)),
            "normal_evaluation": period(normal.time[calibration_end], normal.time[evaluation_end - 1], len(evaluation)),
            "diagnostic": period(diagnostic.time[0], diagnostic.time[-1], len(diagnostic.time)),
            "incomplete_normal_day_rows_excluded": len(normal.time) - evaluation_end,
            "channels_retained": int(retained.sum()),
            "channels_excluded_for_zero_mad": int((~retained).sum()),
            "calibration_quantile_higher": CALIBRATION_QUANTILE,
            "persistence_hours": 2,
        },
        "screens": {
            "maximum_robust_deviation": {
                "score": "maximum absolute median/MAD scaled deviation across pressure and level channels",
                **univariate,
            },
            "pca_reconstruction_residual": {
                "score": "RMS reconstruction residual across the same robust-scaled channels",
                "evaluation_role": "exploratory follow-up on the same diagnostic file",
                "target_fit_variance": PCA_VARIANCE,
                "fit_components": int(pca.n_components_),
                "fit_variance_explained": float(pca.explained_variance_ratio_.sum()),
                **multivariate,
            },
            "weighted_mse": {
                "score": "mean squared scaled deviation, each channel weighted by 1 / fit-period scale squared",
                "evaluation_role": "exploratory follow-up on the same diagnostic file. Read it only beside maximum_robust_deviation",
                **weighted,
            },
            "huber": {
                "score": f"mean Huber loss of the scaled deviations, delta {scores.HUBER_DELTA}",
                "evaluation_role": "exploratory follow-up on the same diagnostic file, with the same two-hour persistence rule",
                **robust,
            },
        },
        "descriptive_residual": {
            "name": "RMSE of the scaled deviations from the normal fit",
            "use": "describes each period. It is not a control, energy or water-quality measure",
            "calibration": scores.rmse(calibration),
            "normal_evaluation": scores.rmse(evaluation),
            "diagnostic": scores.rmse(diagnostic_scaled),
        },
        "site_band_excursions": {
            "label": scores.EXCURSION,
            "status": "NOT_SCORED",
            "reason": "This source has no chlorine or turbidity channel, and the site has supplied no bands.",
            "bands_supplied": sorted(name for group in bands.sources.values() for name, band in group.items() if band.supplied),
        },
        "review_states": {
            "basis": "maximum_robust_deviation with the two-hour persistence rule",
            "normal_evaluation_hours": count_states(evaluation, scores.largest_deviation(evaluation), univariate["threshold"]),
            "diagnostic_hours": count_states(
                diagnostic_scaled, scores.largest_deviation(diagnostic_scaled), univariate["threshold"]),
        },
        "no_review_reference": {
            "normal_false_review_starts": 0,
            "detected_windows": 0,
            "missed_windows": windows,
        },
        "field_actions": 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True, help="Directory containing both public CSVs")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = replay(args.data_root)
    data = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(data)
    print(f"Wrote aggregate replay evidence to {args.output}")


if __name__ == "__main__":
    main()
