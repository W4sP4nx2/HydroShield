#!/usr/bin/env bash
# Sign in to Google Earth Engine, save the Cloud project ID on this computer and test both example scenes.
# Sign-in happens in your browser. The only permission requested is read-only Earth Engine access.
#   bash scripts/earth_engine.sh         sign in, set the project and test
#   bash scripts/earth_engine.sh --off   go back to the saved images
set -euo pipefail
cd "$(dirname "$0")/.."
PIN=configs/earth_engine.pin.json
if [ "${1:-}" = "--off" ]; then
  rm -f "$PIN"; echo "Earth Engine is off. Restart the demo to use the saved images."; exit 0
fi
if ! .venv/bin/python -c 'import ee' 2>/dev/null; then
  echo "ERROR: run this first: uv pip install --python .venv/bin/python 'earthengine-api>=1.7.57,<2'" >&2; exit 1
fi
printf 'Google Cloud project ID, already registered for Earth Engine (not a password or key): '
read -r PROJECT
if ! [[ "$PROJECT" =~ ^[a-z][a-z0-9-]{4,28}[a-z0-9]$ ]]; then
  echo "ERROR: that is not a project ID. It has 6 to 30 lowercase letters, digits or hyphens." >&2; exit 1
fi
.venv/bin/earthengine authenticate --auth_mode=localhost --scopes=https://www.googleapis.com/auth/earthengine.readonly
printf '{"project": "%s"}\n' "$PROJECT" > "$PIN"
.venv/bin/python scripts/earth_engine_check.py
echo "Earth Engine is on. Restart the demo to use it: bash scripts/run_demo.sh"
