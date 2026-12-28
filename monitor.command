#!/bin/zsh
set -eu
runtime="${NUENDO_UNIFIED_PYTHON:-$HOME/.local/share/uv/tools/neocp/bin/python}"
exec "$runtime" -B "${0:A:h}/monitor_setup.py" "${1:-status}"
