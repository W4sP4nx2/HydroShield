#!/usr/bin/env bash
# Assemble the public synthetic demo for Vercel. Copies only the files it needs. Deploys nothing.
# Usage: bash scripts/build_vercel.sh [output folder]
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"
OUT="${1:-tmp/vercel-demo}"
case "$OUT" in tmp/?*) ;; *) echo "ERROR: the output folder must be inside tmp/" >&2; exit 1 ;; esac
case "$OUT" in *..*) echo "ERROR: invalid output folder" >&2; exit 1 ;; esac
PAGE=frontend/demo/HydroShield-product-demo.html
grep -q 'id="byok-panel"' "$PAGE" || { echo "ERROR: rebuild the dashboard page first: bash scripts/run_demo.sh" >&2; exit 1; }
# Only use a fresh directory. A previous linked deployment is never overwritten.
python3 - "$PAGE" "$OUT" <<'PY'
from pathlib import Path
import re
import sys

page = Path(sys.argv[1]).read_text(encoding="utf-8")
out = Path(sys.argv[2])
if out.exists() or out.is_symlink() or not out.resolve().is_relative_to(Path.cwd() / "tmp"):
    sys.exit("Use a new directory inside tmp/ for each release")
demo = Path("frontend/demo")
scripts = re.findall(r'<script defer src="([a-z-]+\.js)"></script>', (demo / "index.html").read_text())
for name in ("styles.css", *scripts):
    if name != "agent-contract.js" and (demo / name).read_text().strip() not in page:
        sys.exit(f"Stale dashboard asset {name}. Rebuild the page before deploying.")
if '<script defer src="regional-results.js"></script>' not in (demo / "index.html").read_text():
    sys.exit("Missing regional replay entry")
PY

mkdir -p "$OUT/frontend/demo" "$OUT/outputs" "$OUT/configs"
cp -R deploy/vercel/. "$OUT/"
# Only the Python files that the two functions import. Training code and tests stay out.
{ python3 scripts/bundle_files.py deploy/vercel/api/*.py; find backend/agents/static backend/agents/hydro_index.json -type f; } \
  | while IFS= read -r file; do mkdir -p "$OUT/$(dirname "$file")"; cp "$file" "$OUT/$file"; done
cp "$PAGE" frontend/demo/intake-rehearsal.html frontend/demo/intake-rehearsal.js frontend/demo/language.js frontend/demo/roles.js frontend/demo/account.js frontend/demo/styles.css "$OUT/frontend/demo/"
cp -R frontend/demo/i18n "$OUT/frontend/demo/"
cp outputs/HydroShield-public-study-v5.json "$OUT/outputs/"
cp configs/water_workflow_pilot.synthetic*.json configs/satellite_model.json configs/earth_engine.json "$OUT/configs/"
# Build only from verified public basemap inputs, never from a local station pack.
PYTHONPATH=src:. python3 -m scripts.static_pages "$OUT/public" --atlas-inputs "${HYDROSHIELD_ATLAS_INPUTS:-tmp/regional-inputs}"
COMMIT="$(git rev-parse --short HEAD)"; [ -z "$(git status --porcelain)" ] || COMMIT="$COMMIT-changed"
printf '{"commit": "%s"}\n' "$COMMIT" > "$OUT/configs/build.json"

# The satellite model goes in the agents function only. No route returns these files.
MODEL="${HYDROSHIELD_DATA_DIR:-$HOME/Desktop/HydroShield-data}/models/segformer-b0-sen1-optical-onnx-v1"
python3 - "$MODEL" "$OUT/satellite-model" <<'PY'
import hashlib, json, pathlib, shutil, sys

source, target = map(pathlib.Path, sys.argv[1:])
config = json.loads(pathlib.Path("configs/satellite_model.json").read_text())
files = {"model.onnx": config["sha256"], **{f"scenes/{name}.npz": value for name, value in config["scenes"].items()}}
for name, expected in files.items():
    path = source / name
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        sys.exit(f"ERROR: the satellite file {name} is missing or failed its SHA-256 check")
    (target / name).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, target / name)
shutil.copyfile(source / "LICENSE", target / "LICENSE")
PY

[ -z "$(find "$OUT" -name '.env*' -not -name .env.example)" ] || { echo "ERROR: an .env file is in the bundle" >&2; exit 1; }
bash scripts/check_secrets.sh "$OUT"
du -sh "$OUT" | cut -f1 | sed "s|^|Built $OUT, |"
