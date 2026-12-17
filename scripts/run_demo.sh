#!/usr/bin/env bash
# HydroShield local demo: one command installs, starts the dashboard, model API and review agents.
# Usage:  bash scripts/run_demo.sh                  fresh demo state
#         bash scripts/run_demo.sh --keep           keep earlier acknowledgements
#         bash scripts/run_demo.sh --rebuild-model  first retrain the small water-sensor models from HydroShield-data
#         PORT=8780 AGENT_PORT=8781 bash scripts/run_demo.sh
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(dirname "$HERE")"
DATA="${HYDROSHIELD_DATA_DIR:-$HOME/Desktop/HydroShield-data}"
PORT="${PORT:-8765}"
URL="http://127.0.0.1:$PORT"
LOG="$REPO/logs/demo-server.log"
AGENT_PORT="${AGENT_PORT:-8790}"
AGENT_URL="http://127.0.0.1:$AGENT_PORT"
AGENT_LOG="$REPO/logs/demo-agents.log"
REL="$REPO/tmp/demo-release"
STATE="$REPO/tmp/intake-demo.sqlite3"

say() { printf '\n\033[1;32m==>\033[0m %s\n' "$*"; }
die() { printf '\n\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }
# Only the process listening on the port, never a browser connected to it.
listener() { lsof -nP -t -iTCP:"$1" -sTCP:LISTEN 2>/dev/null || true; }

KEEP=0; REBUILD=0
for arg in "$@"; do
  case "$arg" in
    --keep) KEEP=1 ;;
    --rebuild-model) REBUILD=1 ;;
    *) die "Unknown option $arg. Use --keep or --rebuild-model." ;;
  esac
done

command -v uv >/dev/null || die "uv is not installed. See https://docs.astral.sh/uv/getting-started/installation/"
[ -f "$REPO/pyproject.toml" ] || die "HydroShield repo not found at $REPO."
cd "$REPO"
mkdir -p tmp logs

say "1/5 Checking Python packages"
# Install only when something the demo needs is missing, so a normal start is fast and works offline.
demo_ok() { [ -x .venv/bin/python ] && .venv/bin/python -c "import cv2, uvicorn, onnxruntime; cv2.imdecode; import backend.intake_demo, backend.app.main, gunicorn, backend.agents.app" >/dev/null 2>&1; }
if demo_ok; then
  echo "   Already installed"
else
  echo "   Installing (first run only, needs internet, can take several minutes)"
  uv sync --locked --extra demo --inexact
  # Repairs an OpenCV install whose files are missing although uv lists it.
  .venv/bin/python -c "import cv2; cv2.imdecode" 2>/dev/null || uv sync --locked --inexact --reinstall-package opencv-python-headless
  demo_ok || die "Server packages failed to import. Run: cd $REPO && .venv/bin/python -c 'import backend.intake_demo, backend.app.main, backend.agents.app'"
fi

if [ "$REBUILD" = 1 ] && ! .venv/bin/python -c "import torch, pandas, sklearn" 2>/dev/null; then
  echo "   Installing the training packages (about 500 MB)"
  uv sync --locked --extra demo --extra train --extra analysis --inexact
fi

say "2/5 Checking demo files"
RECEIPT=outputs/HydroShield-public-study-v5.json
SUMMARY=outputs/Station-replay/shared/summary.json
for f in "$RECEIPT" "$SUMMARY" frontend/demo/HydroShield-product-demo.html frontend/demo/intake-rehearsal.html; do
  [ -f "$f" ] || die "Missing $f. Run: uv run --no-sync python -m hydroshield.cli.prepare_demo"
done
# The dashboard page is generated. Rebuild it when its sources are newer, and keep the old copies.
PAGE=HydroShield-product-demo.html
if [ -n "$(find frontend/demo -maxdepth 1 \( -name '*.js' -o -name '*.css' -o -name index.html \) -newer "frontend/demo/$PAGE")" ]; then
  OLD="tmp/page-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$OLD/outputs"
  mv "frontend/demo/$PAGE" "$OLD/"; [ ! -f "outputs/$PAGE" ] || mv "outputs/$PAGE" "$OLD/outputs/"
  if ! PYTHONPATH=src:. .venv/bin/python -m hydroshield.cli.prepare_demo >"$OLD/build.log" 2>&1; then
    cp "$OLD/$PAGE" "frontend/demo/$PAGE"; [ ! -f "$OLD/outputs/$PAGE" ] || cp "$OLD/outputs/$PAGE" "outputs/$PAGE"
    tail -5 "$OLD/build.log"; die "Could not rebuild the dashboard page."
  fi
  echo "   Rebuilt the dashboard page (old copy in $OLD)"
fi

if [ -d "$DATA" ]; then
  echo "   Data folder $DATA ($(find "$DATA" -mindepth 1 -maxdepth 1 -type d ! -name '.*' ! -name '__pycache__' -exec basename {} \; | sort | paste -sd ' ' -))"
else
  echo "   No data folder at $DATA. The demo does not need it."
fi
if [ "$REBUILD" = 1 ]; then
  [ -d "$DATA" ] || die "--rebuild-model needs the data folder. Set HYDROSHIELD_DATA_DIR."
  .venv/bin/python -c "import lxml, pyarrow" 2>/dev/null || { echo "   Installing lxml and pyarrow (needs internet)"; uv pip install -q lxml "pyarrow>=18,<27"; }
  STUDY="$REPO/tmp/study-$(date +%Y%m%d-%H%M%S)"
  echo "   Retraining the water-sensor models offline (log: $STUDY.log)"
  PYTHONPATH=src:. HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python -m hydroshield.cli.public_indicators \
    --data-root "$DATA" --openrouter-fixture --rebuild-study "$STUDY" >"$STUDY.log" 2>&1 \
    || { tail -15 "$STUDY.log"; die "The rebuild failed."; }
  echo "   Rebuilt into $STUDY. The demo still shows the approved study."
fi

say "3/5 Checking ports $PORT and $AGENT_PORT"
free_port() {  # port, module name of our own server
  local pid pids
  pids="$(listener "$1")"
  [ -n "$pids" ] || return 0
  for pid in $pids; do
    ps -o command= -p "$pid" | grep -q "$2" || die "Port $1 is used by another program. Run with PORT=8780 AGENT_PORT=8781 bash $0"
  done
  echo "   Stopping the earlier $2"
  kill $pids 2>/dev/null || true
  for _ in $(seq 1 10); do [ -z "$(listener "$1")" ] && return 0; sleep 1; done
  die "The earlier $2 did not stop."
}
free_port "$PORT" backend.intake_demo
free_port "$AGENT_PORT" backend.agents.app
if [ "$KEEP" = 0 ] && [ -f "$STATE" ]; then
  mv "$STATE" "$STATE.$(date +%Y%m%d-%H%M%S).bak"   # set aside, not deleted
fi
for LEDGER in "$REPO/tmp/agents/agents.sqlite3" "$REPO/tmp/agents/decisions.jsonl"; do
  [ "$KEEP" = 1 ] || [ ! -f "$LEDGER" ] || mv "$LEDGER" "$LEDGER.$(date +%Y%m%d-%H%M%S).bak"
done

# A generated test model, so the flood page can be rehearsed. It is not the trained model.
if [ ! -f "$REL/release.env" ]; then
  PYTHONPATH=src:.:tests .venv/bin/python "$HERE/make_rehearsal_release.py" "$REL" >/dev/null \
    || die "Could not build the synthetic rehearsal model."
fi

say "4/5 Starting dashboard, model API and agents"
export HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT="$RECEIPT"
export HYDROSHIELD_SHARED_REVIEW_SUMMARY="$SUMMARY"
HYDROSHIELD_COMMIT="$(git rev-parse --short HEAD 2>/dev/null || true)"
[ -z "$(git status --porcelain 2>/dev/null)" ] || HYDROSHIELD_COMMIT="$HYDROSHIELD_COMMIT-changed"
export HYDROSHIELD_COMMIT
# Both services check the same sign-in token. The secret is new for each start and stays in memory.
HYDROSHIELD_JWT_SECRET="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export HYDROSHIELD_JWT_SECRET
# Only the agents call an AI provider. The dashboard forwards a pasted key to them and does not keep it.
( set -a; . "$REL/release.env"; set +a; unset OPENROUTER_API_KEY GEMINI_API_KEY GROQ_API_KEY
  export HYDROSHIELD_AGENTS_URL="$AGENT_URL"
  set -- --port "$PORT" --state "$STATE" --edge-api
  # The duplicate-image review needs the local data folder. Without it, the rest of the demo still runs.
  [ ! -f "$DATA/mastr1325/duplicate-review/DUPLICATE_REVIEW.csv" ] || set -- "$@" --duplicate-review-dir "$DATA/mastr1325/duplicate-review"
  exec .venv/bin/python -m backend.intake_demo "$@" ) >"$LOG" 2>&1 &
SERVER=$!
HYDROSHIELD_A2A_URL="$URL/edge/a2a/v1" HYDROSHIELD_AGENT_BIND="127.0.0.1:$AGENT_PORT" \
  .venv/bin/python -m backend.agents.app >"$AGENT_LOG" 2>&1 &
AGENTS=$!
trap 'kill $SERVER $AGENTS 2>/dev/null || true' EXIT
trap 'trap - EXIT INT TERM; echo; echo "Stopping servers"; kill $SERVER $AGENTS 2>/dev/null || true; wait $SERVER $AGENTS 2>/dev/null || true; exit 0' INT TERM

for _ in $(seq 1 60); do
  if curl -fs -o /dev/null "$URL/"; then break; fi
  if ! kill -0 $SERVER 2>/dev/null; then tail -25 "$LOG"; die "Server stopped during start-up (log: $LOG)."; fi
  sleep 1
done
curl -fs -o /dev/null "$URL/" || { tail -25 "$LOG"; die "Server did not answer within 60 s (log: $LOG)."; }
for _ in $(seq 1 20); do curl -fs -o /dev/null "$AGENT_URL/health" && break; sleep 1; done
curl -fs -o /dev/null "$AGENT_URL/health" || { tail -25 "$AGENT_LOG"; die "The agents did not start (log: $AGENT_LOG)."; }
READY="$(curl -s "$URL/edge/v1/vision/readiness" || true)"
BASIS="$(printf '%s' "$READY" | sed -n 's/.*"evidence_basis":"\([a-z_]*\)".*/\1/p')"
EDGE=$(curl -s "$URL/edge/v1/vision/readiness" | sed -n 's/.*"service_status":"\([A-Z_]*\)".*/\1/p' || true)

say "5/5 Ready"
echo "   Dashboard            $URL/"
echo "   Operator walkthrough $URL/intake-rehearsal"
echo "   Your own AI key      $URL/#settings   (paste it here, or put it in .env)"
PYTHONPATH=src:. .venv/bin/python -m backend.agents.settings
echo "   Camera model status  ${EDGE:-no answer}, evidence basis: ${BASIS:-none}"
[ "$BASIS" != "synthetic_fixture" ] || echo "                        (a generated test model, not a trained model)"
echo "   Logs                 $LOG"
echo "                        $AGENT_LOG"
echo
echo "   Walkthrough: Review and acknowledge > INTAKE-01 acknowledge (09:17) >"
echo "   Duty supervisor approves handoff > INTAKE-02 stays on hold > Indicators > Pilot results"
echo
echo "   Press Ctrl+C to stop."
command -v open >/dev/null && open "$URL/intake-rehearsal" && open "$URL/#settings" || true
wait $SERVER
