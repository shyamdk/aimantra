#!/usr/bin/env bash
# Host-laptop admin commands (F1): create-owner / login-link. STUDIO=1 runs them against studio.
# Usage: scripts/admin.sh create-owner you@gmail.com
source "$(dirname "$0")/lib.sh"
[[ $# -eq 2 ]] || die "usage: $0 create-owner|login-link EMAIL"
if [[ "${STUDIO:-}" == "1" ]]; then
  studio_db_running || die "studio isn't running: make studio-up"
  studio exec -T api aimantra-admin "$1" "$2"
else
  load_env "$ROOT/.env.dev"
  cd "$ROOT/apps/api"
  uv run --quiet aimantra-migrate upgrade >/dev/null
  uv run --quiet aimantra-admin "$1" "$2"
fi
