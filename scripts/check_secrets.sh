#!/usr/bin/env bash
# Fail if a folder holds a .env file, a key or a personal path. Prints file names only, never what was found.
# Usage: bash scripts/check_secrets.sh <folder>
set -euo pipefail
FOLDER="${1:?Name a folder to check}"
[ -d "$FOLDER" ] || { echo "ERROR: $FOLDER is not a folder" >&2; exit 1; }
KEYS='sk-or-v1-[0-9a-f]{20,}|sk-(proj-|ant-)?[A-Za-z0-9_-]{32,}|AQ\.[A-Za-z0-9_-]{30,}|AIza[A-Za-z0-9_-]{30,}|gsk_[A-Za-z0-9]{30,}|hf_[A-Za-z0-9]{30,}|gh[pousr]_[A-Za-z0-9]{36}|BEGIN [A-Z ]*PRIVATE KEY'
NAMES='(OPENROUTER|GEMINI|GROQ)_API_KEY=[^"'"'"' ]|VERCEL_TOKEN'
BAD=0
DOTENV_FILES="$(find "$FOLDER" -name '.env*' -not -name .env.example -not -path '*/.vercel/*' -print)"
if [ -n "$DOTENV_FILES" ]; then
  printf '%s\n' "$DOTENV_FILES" >&2
  echo "ERROR: the .env files above must not be in the build" >&2; BAD=1
fi
if grep -rIlE --exclude-dir=.vercel "$KEYS|$NAMES|/Users/[a-z]" "$FOLDER" >&2; then
  echo "ERROR: the files above contain a key or a personal path" >&2; BAD=1
fi
exit "$BAD"
