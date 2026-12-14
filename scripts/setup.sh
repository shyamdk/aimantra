#!/usr/bin/env bash
# make setup: tools, dependencies, git hooks, env files. Safe to run again.
source "$(dirname "$0")/lib.sh"
cd "$ROOT"
say "tools"
if command -v brew >/dev/null; then
  for f in node@22 gitleaks ffmpeg; do brew list --versions "$f" >/dev/null || brew install "$f"; done
fi
command -v uv >/dev/null || die "install uv first: https://docs.astral.sh/uv/"
command -v docker >/dev/null || die "install Docker Desktop first"
use_node22
uv python install 3.12
command -v pre-commit >/dev/null || uv tool install pre-commit==4.7.0
say "dependencies"
(cd apps/api && uv sync)
pnpm install --frozen-lockfile
say "git hooks"
pre-commit install
say "env files"
[[ -f .env.dev ]] || { cp .env.example .env.dev; echo "  created .env.dev"; }
if [[ ! -f .env.studio ]]; then
  pw="$(openssl rand -hex 24)"
  sed -e "s/^ENV=dev/ENV=studio/" -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$pw/" \
    -e "s|^PUBLIC_ORIGINS=.*|PUBLIC_ORIGINS=http://localhost:3100|" .env.example > .env.studio
  chmod 600 .env.studio; echo "  created .env.studio (random database password)"
fi
say "setup done: next run make dev"
