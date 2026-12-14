"""Predict future high-turbidity readings on one time-split public buoy archive."""

from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score

from hydroshield.evaluation.buoy_windows import buoy_windows
from hydroshield.evaluation.lake_erie_chlorophyll_pilot import FROZEN_PROBABILITY_THRESHOLD


def _performance(
    y: np.ndarray, scores: np.ndarray, selected: np.ndarray, currently_high: np.ndarray,
) -> dict:
    positive = int(y.sum())
    hits = int((selected & y).sum())
    rising = y & ~currently_high
    return {
        "average_precision": float(average_precision_score(y, scores)),
        "predicted_high": int(selected.sum()),
        "true_positive": hits,
        "false_positive": int((selected & ~y).sum()),
        "false_negative": positive - hits,
        "precision": hits / int(selected.sum()) if selected.any() else None,
        "recall": hits / positive if positive else None,
        "rises_from_below_or_equal": int(rising.sum()),
        "rises_detected": int((rising & selected).sum()),
    }


def train_buoy(data_root: Path, destination: Path) -> dict:
    from hydroshield.pipelines.train_erie_field_lora import fit_transfer

    windows, audit = buoy_windows(data_root)
    threshold = audit["cutoff_fnu"]
    # Give the two cards a common historical origin, independent of the target values.
    common = set.intersection(*(
        {row["id"] for row in cohorts["forward"]} for cohorts in windows.values()
    ))
    if not common:
        raise ValueError("No shared forecast origin for the two horizons")
    example_id = max(common)
    forecasts = {}
    for horizon, cohorts in windows.items():
        if len(cohorts["base"]) < 10_000 or any(
            {row["target"] for row in rows} != {False, True} for rows in cohorts.values()
        ):
            raise ValueError("Insufficient base samples or target class coverage")
        training, scores, labels = fit_transfer(cohorts, destination, f"buoy-{horizon}m")
        test = cohorts["forward"]
        readings = np.asarray([row["current_fnu"] for row in test])
        high = readings > threshold
        metrics = {
            name: _performance(labels, values, values >= FROZEN_PROBABILITY_THRESHOLD, high)
            for name, values in scores.items()
        }
        metrics["persistence"] = _performance(labels, readings, high, high)
        index = next(i for i, row in enumerate(test) if row["id"] == example_id)
        example = test[index]
        forecasts[str(horizon)] = {
            **training,
            "forward_samples": len(test),
            "constant_score_ap": float(labels.mean()),
            "metrics": metrics,
            "example": {
                "observed_at": example_id,
                "current_fnu": example["current_fnu"],
                "lora_score": float(scores["lora"][index]),
                "observed_later_fnu": example["future_fnu"],
            },
        }
    return {
        "scope": "Queensland buoy archive, site identity unresolved, printed clock",
        "status": "RESEARCH_ONLY", "deployment_authorized": False,
        "target": "Single reading strictly above the base-period 95th percentile at the forecast horizon",
        "score_threshold": FROZEN_PROBABILITY_THRESHOLD,
        "feature_order": ["log1p_fnu", "log1p_change_30m", "log1p_change_120m"],
        "audit": audit, "forecasts_minutes": forecasts,
    }
