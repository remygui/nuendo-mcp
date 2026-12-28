#!/bin/zsh
# Optional per-user environment for GUI launches. Never start Nuendo or MIDI.
set -eu
label=audio.ky.nuendo-reader-login
domain="gui/$(/usr/bin/id -u)"
file="$HOME/Library/LaunchAgents/$label.plist"
ctl=/bin/launchctl
check() {
  "$ctl" print "$domain/$label" >/dev/null 2>&1 &&
    [[ "$("$ctl" getenv NUENDO_MCP_ACCESS || true)" == observe &&
       "$("$ctl" getenv NUENDO_MCP_INSERT || true)" == 1 ]]
}
case "${1:-status}" in
  status)
    if check; then print 'Reader login settings active'; else print 'Reader login settings inactive'; exit 1; fi
    exit 0 ;;
  install|uninstall) ;;
  *) print -u2 'Usage: reader-login.command install|status|uninstall'; exit 2 ;;
esac
umask 077
tmp=$(/usr/bin/mktemp)
trap '/bin/rm -f "$tmp"' EXIT
cat > "$tmp" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>Label</key><string>audio.ky.nuendo-reader-login</string>
<key>RunAtLoad</key><true/>
<key>ProgramArguments</key><array>
<string>/bin/zsh</string><string>-fc</string>
<string>/bin/launchctl setenv NUENDO_MCP_ACCESS observe &amp;&amp; /bin/launchctl setenv NUENDO_MCP_INSERT 1</string>
</array>
</dict></plist>
PLIST
/usr/bin/plutil -lint "$tmp" >/dev/null
if [[ -L "$file" ]] || { [[ -e "$file" ]] && ! /usr/bin/cmp -s "$tmp" "$file"; }; then
  print -u2 "Unrecognized login item, leaving it untouched."; exit 2
fi
if [[ "$1" == uninstall ]]; then
  [[ -f "$file" ]] || exit 0
  if "$ctl" print "$domain/$label" >/dev/null 2>&1; then "$ctl" bootout "$domain/$label"; fi
  if [[ "$("$ctl" getenv NUENDO_MCP_INSERT || true)" == 1 ]]; then "$ctl" unsetenv NUENDO_MCP_INSERT; fi
  if [[ "$("$ctl" getenv NUENDO_MCP_ACCESS || true)" == observe ]]; then "$ctl" unsetenv NUENDO_MCP_ACCESS; fi
  /bin/rm "$file"
  exit 0
fi
if [[ ! -e "$file" ]]; then
  for key in NUENDO_MCP_INSERT NUENDO_MCP_ACCESS NUENDO_READER_PORT; do
    if [[ -n "$("$ctl" getenv "$key" || true)" ]]; then
      print -u2 "Existing $key setting. Leaving it untouched."; exit 2
    fi
  done
  /bin/mkdir -p "${file:h}"
  /usr/bin/install -m 600 "$tmp" "$file"
fi
if ! "$ctl" print "$domain/$label" >/dev/null 2>&1; then
  "$ctl" bootstrap "$domain" "$file"
elif ! check; then
  "$ctl" kickstart "$domain/$label"
fi
for attempt in {1..30}; do
  if check; then print 'Reader login settings active'; exit 0; fi
  sleep .1
done
print -u2 'Login settings not confirmed. Check System Settings > Login Items.'
exit 1
