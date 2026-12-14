#!/usr/bin/env bash
# make dev: Postgres in Docker; API, worker, web and renderer natively with reload. Ctrl-C stops everything.
source "$(dirname "$0")/lib.sh"
use_node22
load_env "$ROOT/.env.dev"
docker compose -f "$ROOT/infra/docker-compose.dev.yml" up -d --wait
(cd "$ROOT/apps/api" && uv run aimantra-migrate upgrade)
mkdir -p "$ROOT/var/media"

pids=()
cleanup() { kill "${pids[@]}" 2>/dev/null || true; wait 2>/dev/null || true; }
trap cleanup EXIT INT TERM
prefix() { sed -u "s/^/[$1] /"; }

(cd "$ROOT/apps/api" && exec uv run uvicorn aimantra.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir src 2>&1 | prefix api) & pids+=($!)
(cd "$ROOT/apps/api" && exec uv run procrastinate --app=aimantra.worker.app worker 2>&1 | prefix worker) & pids+=($!)
(cd "$ROOT/apps/renderer" && MEDIA_ROOT="$ROOT/var/media" exec node --watch server.mjs 2>&1 | prefix renderer) & pids+=($!)
(cd "$ROOT/apps/web" && exec corepack pnpm dev 2>&1 | prefix web) & pids+=($!)
say "dev running: web http://127.0.0.1:3000  api http://127.0.0.1:8000/docs  (Ctrl-C to stop)"
wait
