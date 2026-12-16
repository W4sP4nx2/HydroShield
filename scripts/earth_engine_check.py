"""Run both example scenes from Google Earth Engine and compare them with the saved copies. Prints no account detail."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.agents.earth_engine import COLLECTIONS, EarthEngine, EarthEngineError  # noqa: E402
from backend.agents.satellite import SatelliteModel  # noqa: E402


def check(scene_id: str, collection: str) -> dict:
    earth = EarthEngine(ROOT / "tmp/agents/earth-engine", collection=collection)
    if not earth.enabled:
        raise EarthEngineError("Set the Cloud project ID first. Run: bash scripts/earth_engine.sh")
    model = SatelliteModel(earth=earth)
    live = earth.fetch(scene_id)  # Raises instead of falling back, so a saved copy is never reported as live.
    result = model.analyze(scene_id)
    if "images" not in result["provenance"]:
        raise EarthEngineError("The result did not come from Earth Engine.")
    with np.load(model.folder / "scenes" / f"{scene_id}.npz", allow_pickle=False) as saved:
        same = float((live["rgb"] == saved["rgb"]).mean())
    return {"scene_id": scene_id, **result["provenance"], "from_cache": live["cached"],
            "pixels_same_as_saved_copy": round(same, 4),
            **{name: round(result[name], 4) for name in ("model_water", "index_water", "agreement")},
            "against_expert_label": {name: round(value, 4) for name, value in result["reference"].items()}}


if __name__ == "__main__":
    results = []
    try:
        for scene in ("SAT-01", "SAT-02"):
            for name in COLLECTIONS:
                results.append(check(scene, name))
                print(json.dumps(results[-1], indent=2))
    except EarthEngineError as error:
        sys.exit(f"ERROR: {error}")
    target = ROOT / "runs/earth-engine-check.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"Saved to {target.relative_to(ROOT)}")
