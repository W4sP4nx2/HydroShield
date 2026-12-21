'use strict';
// Local historical replay. Reproduce with scripts/replay_city.py
window.HydroShieldMunicipal = {
  "algorithm": "c1914abb371af08b613299ba274b6a932b5575760ebd160cd11ddb564d918f99",
  "complete": 104750,
  "demo": {
    "band_mm": 2400,
    "eligible": 104631,
    "methods": {
      "linear": {
        "accuracy": 0.99984,
        "false_per_day": 0.04129,
        "false_windows": 15,
        "lead_min": 15,
        "missed": 0,
        "precision": 0.31818,
        "recall": 1.0,
        "true_windows": 7,
        "warned": 3,
        "window_recall": 0.77778
      },
      "previous": {
        "accuracy": 0.99991,
        "false_per_day": 0.0,
        "false_windows": 0,
        "lead_min": null,
        "missed": 3,
        "precision": null,
        "recall": 0.0,
        "true_windows": 0,
        "warned": 0,
        "window_recall": 0.0
      },
      "rust": {
        "accuracy": 0.99969,
        "false_per_day": 0.07982,
        "false_windows": 29,
        "lead_min": 10,
        "missed": 0,
        "precision": 0.17143,
        "recall": 1.0,
        "true_windows": 6,
        "warned": 3,
        "window_recall": 0.66667
      }
    },
    "observed": 3,
    "positive": 9,
    "reachable": 3
  },
  "energy": {
    "annual": {
      "Hunter": [
        0.57,
        0.473,
        0.487,
        0.503,
        null
      ],
      "Sydney": [
        0.283,
        0.273,
        0.276,
        0.284,
        0.272
      ]
    },
    "demo": {
      "peak": 0.5,
      "reference": 0.4
    },
    "seoul": 0.1238,
    "sydney_change_pct": -3.89
  },
  "gauge": "USGS-02146300",
  "possible": 105111,
  "sensitivity": {
    "band_mm": 2051,
    "eligible": 104496,
    "methods": {
      "linear": {
        "accuracy": 0.99978,
        "false_per_day": 0.05788,
        "false_windows": 21,
        "lead_min": 15.0,
        "missed": 0,
        "precision": 0.57143,
        "recall": 1.0,
        "true_windows": 28,
        "warned": 10,
        "window_recall": 0.93333
      },
      "previous": {
        "accuracy": 0.99971,
        "false_per_day": 0.0,
        "false_windows": 0,
        "lead_min": null,
        "missed": 10,
        "precision": null,
        "recall": 0.0,
        "true_windows": 0,
        "warned": 0,
        "window_recall": 0.0
      },
      "rust": {
        "accuracy": 0.99978,
        "false_per_day": 0.05237,
        "false_windows": 19,
        "lead_min": 15.0,
        "missed": 0,
        "precision": 0.57778,
        "recall": 1.0,
        "true_windows": 26,
        "warned": 10,
        "window_recall": 0.86667
      }
    },
    "observed": 10,
    "positive": 30,
    "reachable": 10
  },
  "slots": 105120,
  "source_digest": "b2d2ad34ddba1d6bc99866e26d155c0cff491a941c88c9c9a4cf10b8dae41d2b",
  "valid": 105047,
  "year": 2025
};
