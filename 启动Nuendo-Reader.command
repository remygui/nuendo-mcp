#!/bin/zsh
set -eu
if (( $# > 1 )) || { (( $# == 1 )) && [[ ! -f "$1" || "$1" != /*.npr ]]; }; then
  echo 'Expected zero arguments or an absolute path to an existing .npr file.' >&2
  exit 2
fi
if result=$(/usr/bin/pgrep -x 'Nuendo 13' 2>&1); then
  print 'Nuendo is running. Checking the existing session only. No project will be opened or closed.'
  print 'Nuendo 已运行，只检查现有会话，不切换工程。'
  if (( $# == 1 )); then
    exec "${0:A:h}/run.command" --doctor "${1:t:r}"
  fi
  exec "${0:A:h}/run.command" --doctor
else
  code=$?
  if [[ $code != 1 || -n "$result" ]]; then
    print -u2 "Cannot verify Nuendo process state. Run this launcher from Terminal."
    exit 3
  fi
fi
app='/Applications/Nuendo 13.app/Contents/MacOS/Nuendo 13'
if [[ ! -x "$app" ]]; then
  print -u2 "Nuendo 13 executable not found at $app"
  exit 1
fi
export NUENDO_MCP_ACCESS=observe NUENDO_MCP_INSERT=1 NUENDO_READER_PORT=7728
export CUBASE_MCP_ACCESS="$NUENDO_MCP_ACCESS" CUBASE_MCP_INSERT="$NUENDO_MCP_INSERT"
unset NUENDO_MCP_DEBUG CUBASE_MCP_DEBUG
/usr/bin/nohup "$app" "$@" </dev/null >>"$HOME/Library/Logs/NuendoReaderLaunch.log" 2>&1 &!
print 'Open the project, enable Nuendo MCP Reader on Stereo Out, then run unified_status.'
print '打开工程，确认 Stereo Out 已启用 Nuendo MCP Reader，然后调用 unified_status。'
