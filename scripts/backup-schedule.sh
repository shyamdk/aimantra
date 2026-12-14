#!/usr/bin/env bash
# make backup-schedule: nightly studio backup at 02:30 via launchd (runs on wake if the laptop was asleep).
#   backup-schedule.sh [install|remove]
source "$(dirname "$0")/lib.sh"
label=com.aimantra.backup
plist="$HOME/Library/LaunchAgents/$label.plist"
if [[ "${1:-install}" == remove ]]; then
  launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  rm -f "$plist"; say "nightly backup removed"; exit 0
fi
mkdir -p "$HOME/Library/LaunchAgents" "$ROOT/var/log"
cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$ROOT/scripts/backup.sh</string><string>nightly</string></array>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string></dict>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>2</integer><key>Minute</key><integer>30</integer></dict>
  <key>StandardOutPath</key><string>$ROOT/var/log/backup.log</string>
  <key>StandardErrorPath</key><string>$ROOT/var/log/backup.log</string>
</dict></plist>
PLIST
launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$plist"
say "nightly backup scheduled at 02:30 (log: var/log/backup.log)"
