#!/usr/bin/env bash
# Local build only. Create a clean context that has no local services, keys or profile.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p tmp
context=$(mktemp -d tmp/railway.XXXXXXXX)
bash scripts/build_vercel.sh "$context/demo"
for path in public backend src configs frontend outputs satellite-model; do
  mv "$context/demo/$path" "$context/"
done
cp deploy/railway/{Dockerfile,public_server.py,verify_geometry.py} scripts/region.rs "$context/"
cp backend/requirements-agents.lock.txt "$context/backend/"
# Reuse the dashboard's locked HTTP server packages. All shared versions are in the agents lock.
awk '/^[^[:space:]]/ { copy = /^(annotated-doc|starlette|fastapi|opentelemetry-api|uvicorn)==/ } copy && !/^[[:space:]]*#/ {print}' \
  backend/requirements-edge.lock.txt > "$context/server.lock.txt"
printf 'demo/\n' > "$context/.dockerignore"
bash scripts/check_secrets.sh "$context"
docker build -t "${1:-hydroshield-regional:local}" "$context"
