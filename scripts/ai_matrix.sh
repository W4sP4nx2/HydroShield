#!/usr/bin/env bash
# Real AI test with one hidden prompt. Echo is off before anything else, so a key that is pasted too early never shows.
stty -echo 2>/dev/null || { echo "Run this in a Terminal window." >&2; exit 1; }
trap 'stty echo' EXIT
cd "$(dirname "$0")/.." || exit 1
.venv/bin/python scripts/ai_matrix.py "$@"
