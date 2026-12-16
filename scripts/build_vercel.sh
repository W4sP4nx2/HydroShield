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

LINK=""
[ ! -f "$OUT/.vercel/project.json" ] || LINK="$(cat "$OUT/.vercel/project.json")"
rm -rf "$OUT"
mkdir -p "$OUT/frontend/demo" "$OUT/outputs" "$OUT/configs"
cp -R deploy/vercel/. "$OUT/"
if [ -n "$LINK" ]; then mkdir -p "$OUT/.vercel"; printf '%s' "$LINK" > "$OUT/.vercel/project.json"; fi
find backend src/hydroshield \( -name '*.py' -o -path 'backend/agents/static/*' -o -path backend/agents/hydro_index.json \) -type f -not -path '*/__pycache__/*' -not -path 'src/hydroshield/pipelines/*' -not -path 'backend/evals/*' -not -name agents_mcp.py -not -name research_arxiv.py -print0 \
  | while IFS= read -r -d '' file; do mkdir -p "$OUT/$(dirname "$file")"; cp "$file" "$OUT/$file"; done
cp "$PAGE" frontend/demo/intake-rehearsal.html frontend/demo/intake-rehearsal.js frontend/demo/roles.js frontend/demo/styles.css "$OUT/frontend/demo/"
cp outputs/HydroShield-public-study-v5.json "$OUT/outputs/"
cp configs/water_workflow_pilot.synthetic*.json configs/satellite_model.json configs/earth_engine.json "$OUT/configs/"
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

if grep -rIlE --exclude-dir=.vercel 'sk-or-v1-[0-9a-f]{20,}|AQ\.[A-Za-z0-9_-]{30,}|AIza[A-Za-z0-9_-]{30,}|OPENROUTER_API_KEY=[^"'"'"' ]|VERCEL_TOKEN|/Users/[a-z]' "$OUT"; then
  echo "ERROR: the files above contain a key or a personal path" >&2; exit 1
fi
du -sh "$OUT" | cut -f1 | sed "s|^|Built $OUT, |"
