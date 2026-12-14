#!/usr/bin/env bash
# Shared helpers for scripts/*.sh. Source it; don't run it.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STATE="$ROOT/var/studio"
mkdir -p "$STATE"

say() { printf '\033[1m==> %s\033[0m\n' "$*"; }
die() { printf '\033[31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

# Node 22 LTS for every Node command (the Mac may have a newer default).
use_node22() {
  if [[ "$(node -v 2>/dev/null)" != v22.* ]]; then
    for d in /opt/homebrew/opt/node@22/bin /usr/local/opt/node@22/bin; do
      [[ -x "$d/node" ]] && export PATH="$d:$PATH" && break
    done
  fi
  [[ "$(node -v 2>/dev/null)" == v22.* ]] || die "Node 22 is required (found $(node -v 2>/dev/null || echo none)); run make setup"
  export COREPACK_ENABLE_DOWNLOAD_PROMPT=0
}
pnpm() { corepack pnpm "$@"; }

# load an env file into the environment (expands ~ in values)
load_env() {
  local file="$1"
  [[ -f "$file" ]] || die "$file is missing; run make setup"
  set -a
  # shellcheck disable=SC1090
  source "$file"
  set +a
  STUDIO_MEDIA_ROOT="${STUDIO_MEDIA_ROOT/#\~/$HOME}"
  BACKUP_ROOT="${BACKUP_ROOT/#\~/$HOME}"
  export STUDIO_MEDIA_ROOT BACKUP_ROOT
}

studio_version() { cat "$STATE/current-version" 2>/dev/null || true; }

# docker compose for studio, pinned to a version (default: the installed one)
studio() {
  load_env "$ROOT/.env.studio"
  VERSION="${VERSION:-$(studio_version)}" docker compose --env-file "$ROOT/.env.studio" \
    -f "$ROOT/infra/docker-compose.studio.yml" "$@"
}

studio_db_running() {
  [[ -n "$(VERSION="${VERSION:-x}" studio ps --status running -q db 2>/dev/null)" ]]
}
