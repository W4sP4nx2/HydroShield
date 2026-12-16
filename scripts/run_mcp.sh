#!/usr/bin/env bash
# HydroShield MCP server. Start the demo first: bash scripts/run_demo.sh
# Usage: bash scripts/run_mcp.sh          for a desktop client (stdio)
#        bash scripts/run_mcp.sh --http   for a local client at http://127.0.0.1:8791/mcp
set -euo pipefail
cd "$(dirname "$0")/.."
if ! .venv/bin/python -c 'import mcp.server.mcpserver' 2>/dev/null; then
  echo "Installing the MCP library" >&2
  uv sync --locked --inexact --extra mcp >&2
fi
PYTHONPATH=src:. exec .venv/bin/python -m backend.agents_mcp "$@"
