#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

pick_python() {
  for cand in \
    "${UIOS_PYTHON:-}" \
    "/opt/anaconda3/bin/python3" \
    "/opt/homebrew/bin/python3" \
    "$(command -v python3 2>/dev/null || true)"; do
    if [[ -n "$cand" && -x "$cand" ]]; then
      if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
        printf '%s\n' "$cand"
        return 0
      fi
    fi
  done
  echo "ui-quality-os MCP requires Python 3.10+" >&2
  return 1
}

PY="$(pick_python)"
exec "$PY" "$SCRIPT_DIR/uios_mcp_server.py" "$@"
