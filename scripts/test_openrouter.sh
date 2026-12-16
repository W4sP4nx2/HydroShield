#!/usr/bin/env bash
# Live OpenRouter checks. Asks for your key with hidden input. The key is never saved or printed.
# Usage:  bash scripts/test_openrouter.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
mkdir -p runs
if [ -z "${OPENROUTER_API_KEY:-}" ]; then
  read -rsp "Paste your OpenRouter key (hidden), then press Enter: " OPENROUTER_API_KEY; echo
fi
[ -n "$OPENROUTER_API_KEY" ] || { echo "No key entered."; exit 2; }
export OPENROUTER_API_KEY PYTHONPATH=src:. HYDROSHIELD_TUI_MODEL="${HYDROSHIELD_TUI_MODEL:-openai/gpt-4.1-mini}"
failed=0
check() { local name="$1"; shift; printf '\n== %s\n' "$name"; if "$@"; then echo "PASS  $name"; else echo "FAIL  $name"; failed=1; fi; }
# The terminal falls back to fixed wording when the provider fails, so check the output too.
advice() {
  local out; out="$(npm --silent --prefix frontend/terminal start -- "$@" --advise)" || return 1
  printf '%s\n' "$out"
  ! printf '%s' "$out" | grep -q "provider unavailable"
}
check "1. Synthetic summary" .venv/bin/python -m hydroshield.cli.openrouter_smoke
receipt="runs/live-review-$(date +%s).json"
check "2. Public study review" .venv/bin/python -m hydroshield.cli.review_public_study \
  --study outputs/HydroShield-public-study-v5.json --output "$receipt" --approved-live-trial
[ ! -f "$receipt" ] || cat "$receipt"
check "3. Terminal advice, INTAKE-01" advice /review 1
check "4. Terminal advice, INTAKE-02" advice /review 2
unset OPENROUTER_API_KEY
exit $failed
