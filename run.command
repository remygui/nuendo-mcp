#!/bin/zsh
set -eu
export NUENDO_UNIFIED_ACCESS="${NUENDO_UNIFIED_ACCESS:-assist}"
runtime="${NUENDO_UNIFIED_PYTHON:-$HOME/.local/share/uv/tools/neocp/bin/python}"
if [[ ! -x "$runtime" ]]; then
  print -u2 'Set NUENDO_UNIFIED_PYTHON to a Python executable with neocp and mcp installed.'
  exit 1
fi
exec "$runtime" "${0:A:h}/server.py"
