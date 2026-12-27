#!/bin/zsh
set -eu
if /usr/bin/pgrep -x 'Nuendo 13' >/dev/null; then
  echo 'Nuendo 已经运行。请先正常退出，避免启动第二个实例。'
  exit 1
fi
export NUENDO_MCP_ACCESS=observe NUENDO_MCP_INSERT=1 NUENDO_READER_PORT=7728
# Temporary aliases keep an already-installed Reader working until the migrated build is installed.
export CUBASE_MCP_ACCESS="$NUENDO_MCP_ACCESS" CUBASE_MCP_INSERT="$NUENDO_MCP_INSERT"
unset NUENDO_MCP_DEBUG CUBASE_MCP_DEBUG
if (( $# > 1 )); then exit 2; fi
if (( $# == 1 )) && [[ ! -f "$1" || "$1" != /*.npr ]]; then exit 2; fi
/usr/bin/nohup '/Applications/Nuendo 13.app/Contents/MacOS/Nuendo 13' "$@" </dev/null >>"$HOME/Library/Logs/NuendoReaderLaunch.log" 2>&1 &!
