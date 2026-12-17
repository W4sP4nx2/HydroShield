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
python3 - "$PAGE" <<'PY' || { echo "ERROR: the dashboard page is older than its scripts. Rebuild it: bash scripts/run_demo.sh" >&2; exit 1; }
import pathlib, sys

page = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
sys.exit(not all(path.read_text(encoding="utf-8").strip() in page for path in map(pathlib.Path, (
    "frontend/demo/app.js", "frontend/demo/language.js", "frontend/demo/action-cards.js", "frontend/demo/roles.js", "frontend/demo/account.js", "frontend/demo/agent-review.js", "frontend/demo/duty-view.js", "frontend/demo/case-frame.js", "frontend/demo/overview-cards.js", "frontend/demo/ai-test-receipt.js", "frontend/demo/team-view.js", "frontend/demo/team-roster.js"))))
PY

LINK=""
[ ! -f "$OUT/.vercel/project.json" ] || LINK="$(cat "$OUT/.vercel/project.json")"
rm -rf "$OUT"
mkdir -p "$OUT/frontend/demo" "$OUT/outputs" "$OUT/configs"
cp -R deploy/vercel/. "$OUT/"
if [ -n "$LINK" ]; then mkdir -p "$OUT/.vercel"; printf '%s' "$LINK" > "$OUT/.vercel/project.json"; fi
# Only the Python files that the two functions import. Training code and tests stay out.
{ python3 scripts/bundle_files.py deploy/vercel/api/*.py; find backend/agents/static backend/agents/hydro_index.json -type f; } \
  | while IFS= read -r file; do mkdir -p "$OUT/$(dirname "$file")"; cp "$file" "$OUT/$file"; done
cp "$PAGE" frontend/demo/intake-rehearsal.html frontend/demo/intake-rehearsal.js frontend/demo/language.js frontend/demo/roles.js frontend/demo/account.js frontend/demo/styles.css "$OUT/frontend/demo/"
cp -R frontend/demo/i18n "$OUT/frontend/demo/"
cp outputs/HydroShield-public-study-v5.json "$OUT/outputs/"
cp configs/water_workflow_pilot.synthetic*.json configs/satellite_model.json configs/earth_engine.json "$OUT/configs/"
python3 scripts/static_pages.py "$OUT/public"  # Vercel sends these files without starting Python.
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
