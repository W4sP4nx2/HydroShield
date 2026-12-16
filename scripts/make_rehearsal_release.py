"""Create a signed SYNTHETIC vision rehearsal release for the local HydroShield demo.

The model inside is a generated fixture graph, not the trained flood model.
The bundle is signed with the public test key and marked vision_use=synthetic_fixture,
so readiness reports the evidence basis honestly. Run from the HydroShield repo root:
    PYTHONPATH=src:.:tests uv run --no-sync python scripts/make_rehearsal_release.py OUT_DIR
Writes OUT_DIR/release/ (bundle + artifacts) and OUT_DIR/release.env (test-only settings).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path[:0] = ["src", ".", "tests"]
from run_signed_vision_rehearsal import write_revision  # noqa: E402

out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
release = out / "release"
if release.exists():
    import shutil

    shutil.rmtree(release)
info, key = write_revision(release, "demo-synthetic-rehearsal-1")
env = out / "release.env"
env.write_text(
    f"HYDROSHIELD_RELEASE_BUNDLE_PATH={release / 'release_bundle.json'}\n"
    f"HYDROSHIELD_RELEASE_HMAC_KEY={key.decode() if isinstance(key, bytes) else key}\n"
    f"HYDROSHIELD_DATA_ROOT={release}\n"
    f"HYDROSHIELD_MODEL_PATH={release / 'synthetic_shoreline.onnx'}\n"
    "HYDROSHIELD_ALLOW_SYNTHETIC_VISION=1\n", encoding="utf-8")
env.chmod(0o600)
print(json.dumps({k: info[k] for k in ("release_id", "release_bundle_sha256", "model_sha256")}, indent=2))
