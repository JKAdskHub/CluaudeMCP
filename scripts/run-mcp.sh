#!/usr/bin/env bash
# Launch MCP server without `uv run` (avoids PyPI rebuild on every Claude Desktop start).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec "${ROOT}/.venv/bin/python" -m cc_statement_mcp.server