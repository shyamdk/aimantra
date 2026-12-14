#!/usr/bin/env bash
# Cloudflare Tunnel for studio (D25, docs/04 §1): studio.aimantra.net → http://127.0.0.1:3100,
# behind Cloudflare Access. Runs as a per-user LaunchAgent; opens no listening port on the laptop.
# Usage: scripts/tunnel.sh up|down|status|logs
source "$(dirname "$0")/lib.sh"
LABEL=com.aimantra.tunnel
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
CONFIG="$HOME/.cloudflared/config.yml"
LOG="$HOME/Library/Logs/aimantra-tunnel.log"
NAME=aimantra-studio
DOMAIN=gui/$(id -u)

loaded() { launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; }

case "${1:-status}" in
  up)
    command -v cloudflared >/dev/null || die "cloudflared is missing: brew install cloudflared"
    [[ -f "$CONFIG" ]] || die "$CONFIG is missing; see docs/04 §1 (one-time tunnel setup)"
    if [[ ! -f "$PLIST" ]]; then
      sed -e "s|@CLOUDFLARED@|$(command -v cloudflared)|" -e "s|@CONFIG@|$CONFIG|" -e "s|@LOG@|$LOG|" \
        "$ROOT/infra/cloudflared/com.aimantra.tunnel.plist" > "$PLIST"
      say "installed $PLIST"
    fi
    loaded || launchctl bootstrap "$DOMAIN" "$PLIST"
    launchctl kickstart "$DOMAIN/$LABEL"
    say "tunnel started (it restarts by itself and at login); check: make tunnel-status"
    ;;
  down)
    loaded && launchctl bootout "$DOMAIN/$LABEL" && say "tunnel stopped" || say "tunnel wasn't running"
    ;;
  status)
    if loaded; then
      say "LaunchAgent $LABEL loaded"
      launchctl print "$DOMAIN/$LABEL" | grep -E '^\s+(state|pid) =' || true
    else
      say "LaunchAgent $LABEL not loaded (make tunnel-up)"
    fi
    cloudflared tunnel info "$NAME" 2>/dev/null | sed -n '1,12p' || echo "  (cloudflared tunnel info unavailable)"
    ;;
  logs)
    tail -n 50 -f "$LOG"
    ;;
  *) die "usage: $0 up|down|status|logs" ;;
esac
