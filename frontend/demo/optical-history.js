'use strict';
// Aggregate validation only. See scripts/optical_history.py
window.HydroShieldOptical = {
  "chips": 65,
  "cutoff": 0.18,
  "event": "Paraguay",
  "methods": {
    "frozen": {
      "fn": 684030,
      "fp": 1515033,
      "iou": 0.2322098803622441,
      "precision": 0.3050677119933068,
      "recall": 0.4929779788646318,
      "tp": 665083
    },
    "fusion": {
      "fn": 565363,
      "fp": 19099,
      "iou": 0.572827895092281,
      "precision": 0.9762109686877607,
      "recall": 0.5809372528468705,
      "tp": 783750
    },
    "lora": {
      "fn": 823046,
      "fp": 501586,
      "iou": 0.2842531389491214,
      "precision": 0.5119111217502406,
      "recall": 0.38993546129938705,
      "tp": 526067
    },
    "mndwi": {
      "fn": 35890,
      "fp": 1734939,
      "iou": 0.4258109136940622,
      "precision": 0.43082454279004856,
      "recall": 0.9733973358792036,
      "tp": 1313223
    },
    "spectral": {
      "fn": 616255,
      "fp": 10711,
      "iou": 0.5389359211192036,
      "precision": 0.9855951498784914,
      "recall": 0.5432146899481363,
      "tp": 732858
    },
    "tuned_mndwi": {
      "fn": 341920,
      "fp": 319639,
      "iou": 0.6035606249460674,
      "precision": 0.7590961025962594,
      "recall": 0.7465594060690246,
      "tp": 1007193
    },
    "unfrozen": {
      "fn": 688610,
      "fp": 1409125,
      "iou": 0.2394655573594447,
      "precision": 0.3191409277416038,
      "recall": 0.4895831557475171,
      "tp": 660503
    }
  },
  "pixels": 16525154
};
