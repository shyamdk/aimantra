#!/usr/bin/env bash
# make guide: retake the user guide's screenshots (docs/user-guide.md → docs/guide/*.png).
#
# Starts the real API, worker, renderer and web app on their own ports with a throwaway database
# (aimantra_guide) and free fake AI (apps/api/tests/guide_server.py), then a hidden browser clicks through
# one demo video from topic to rendered video and saves a screenshot at each step. Costs ₹0, reaches no
# outside service and never touches dev or studio data. Stops with an error if a step no longer works.
# GUIDE_HEADED=1 shows the browser while it runs.
source "$(dirname "$0")/lib.sh"
use_node22

WEB_PORT=3300 API_PORT=8300 RENDER_PORT=3301
for p in $WEB_PORT $API_PORT $RENDER_PORT; do
  ! lsof -nP -iTCP:"$p" -sTCP:LISTEN >/dev/null 2>&1 || die "port $p is in use (is another make guide running?)"
done

LOGS="$ROOT/var/guide/logs"
rm -rf "$ROOT/var/guide"
mkdir -p "$LOGS" "$ROOT/var/guide/media"
docker compose -f "$ROOT/infra/docker-compose.dev.yml" up -d --wait >/dev/null 2>&1

# Only what guide mode needs: no keys from .env.dev reach these processes.
run() { env -i PATH="$PATH" HOME="$HOME" TERM="${TERM:-dumb}" GUIDE_WEB_URL="http://localhost:$WEB_PORT" \
  GUIDE_API_PORT="$API_PORT" GUIDE_RENDERER_URL="http://127.0.0.1:$RENDER_PORT" "$@"; }

say "guide: fresh demo database"
LINKS="$(cd "$ROOT/apps/api" && run uv run python tests/guide_server.py reset 2>"$LOGS/reset.log" | tail -1)"

pids=()
cleanup() {
  kill "${pids[@]}" 2>/dev/null || true
  # the servers run under uv / pnpm: stop them by their ports, and the worker by its command line
  for p in $WEB_PORT $API_PORT $RENDER_PORT; do lsof -ti "tcp:$p" -sTCP:LISTEN | xargs kill 2>/dev/null || true; done
  pkill -f "guide_server.py worker" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

say "guide: starting API, worker, renderer and web app (logs in var/guide/logs)"
(cd "$ROOT/apps/api" && run uv run python tests/guide_server.py api >"$LOGS/api.log" 2>&1) & pids+=($!)
(cd "$ROOT/apps/api" && run uv run python tests/guide_server.py worker >"$LOGS/worker.log" 2>&1) & pids+=($!)
(cd "$ROOT/apps/renderer" && run PORT="$RENDER_PORT" MEDIA_ROOT="$ROOT/var/guide/media" RENDER_CONCURRENCY=4 \
  node server.mjs >"$LOGS/renderer.log" 2>&1) & pids+=($!)
(cd "$ROOT/apps/web" && run COREPACK_ENABLE_DOWNLOAD_PROMPT=0 NEXT_DIST_DIR=.next-guide \
  API_INTERNAL_URL="http://127.0.0.1:$API_PORT" \
  corepack pnpm exec next dev --hostname 127.0.0.1 --port "$WEB_PORT" >"$LOGS/web.log" 2>&1) & pids+=($!)

wait_for() {
  local url="$1" name="$2"
  for _ in $(seq 1 120); do
    curl -fsS --max-time 2 -o /dev/null "$url" 2>/dev/null && return 0
    sleep 1
  done
  die "$name didn't start; see var/guide/logs"
}
wait_for "http://127.0.0.1:$API_PORT/health/live" API
wait_for "http://127.0.0.1:$RENDER_PORT/health" renderer
wait_for "http://127.0.0.1:$WEB_PORT/api/health" "web app"

if [[ "${1:-}" == serve ]]; then  # for working on the walkthrough itself
  printf '%s\n' "$LINKS" >"$ROOT/var/guide/links.json"
  say "guide: running on http://localhost:$WEB_PORT (links in var/guide/links.json); Ctrl-C stops it"
  wait
fi

say "guide: clicking through the demo video and taking screenshots"
(cd "$ROOT/apps/web" && GUIDE_LINKS="$LINKS" GUIDE_WEB_URL="http://localhost:$WEB_PORT" \
  GUIDE_OUT="${GUIDE_OUT:-$ROOT/docs/guide}" GUIDE_PHOTO="$ROOT/var/guide/moon-photo.jpg" \
  GUIDE_FAILED="$ROOT/var/guide/failed.png" node guide/walkthrough.mjs)
say "guide: screenshots saved in docs/guide/ (review them with git diff, then commit)"
