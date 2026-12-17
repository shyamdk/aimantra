# AI Mantra: the single entry point for every command (docs/04 §5). `make help` lists targets.
SHELL := /bin/bash
.DEFAULT_GOAL := help
S := scripts
NODE := source $(S)/lib.sh && use_node22 &&
API := cd apps/api &&
DEVENV := set -a && source .env.dev && set +a &&

.PHONY: help setup dev dev-db dev-down test test-api test-web test-renderer lint types format eval eval-research eval-scripts catalog \
        migration migrate images release rollback studio-up studio-down studio-logs backup restore \
        restore-test smoke clean-media backup-schedule create-owner login-link tunnel-up tunnel-down \
        tunnel-status tunnel-logs voice-models image-models image-server guide

help: ## list targets
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  \033[1m%-16s\033[0m %s\n", $$1, $$2}'

setup: ## install tools, dependencies, git hooks; create .env.dev / .env.studio
	@$(S)/setup.sh

dev: ## run dev: Postgres in Docker, API/worker/web/renderer natively with reload
	@$(S)/dev.sh

dev-db: ## start only the dev database
	docker compose -f infra/docker-compose.dev.yml up -d --wait

dev-down: ## stop the dev database (data kept)
	docker compose -f infra/docker-compose.dev.yml down

test: test-api test-web test-renderer ## all tests (no network or paid calls)

test-api: dev-db
	$(DEVENV) $(API) uv run pytest

test-web:
	$(NODE) corepack pnpm --filter @aimantra/web test

test-renderer:
	$(NODE) corepack pnpm --filter @aimantra/renderer test

lint: ## ruff, eslint, prettier
	$(API) uv run ruff check . && uv run ruff format --check .
	$(NODE) corepack pnpm --filter @aimantra/web lint && corepack pnpm --filter @aimantra/renderer lint

types: ## mypy, tsc
	$(API) uv run mypy
	$(NODE) corepack pnpm --filter @aimantra/web types && corepack pnpm --filter @aimantra/renderer types

format: ## auto-format all code
	$(API) uv run ruff format . && uv run ruff check --fix .
	$(NODE) corepack pnpm --filter @aimantra/web format && corepack pnpm --filter @aimantra/renderer format

eval: ## live evals (Claude calls are paid; asks first): make eval [MODELS=claude:claude-haiku-5-5,ollama:gpt-oss:20b]
	$(DEVENV) $(API) uv run python ../../evals/run.py --live --models "$(or $(MODELS),claude:claude-haiku-5-5)"

eval-research: ## live research evals on Opus with web search (about ₹45 a case; asks first)
	$(DEVENV) $(API) uv run python ../../evals/run.py --live --suite research --models "$(or $(MODELS),claude:claude-opus-5-5)" --gate "$(or $(MODELS),claude:claude-opus-5-5)"

eval-scripts: ## live script-draft evals on Opus (about ₹12 a case; asks first)
	$(DEVENV) $(API) uv run python ../../evals/run.py --live --suite scripts --models "$(or $(MODELS),claude:claude-opus-5-5)" --gate "$(or $(MODELS),claude:claude-opus-5-5)"

catalog: ## copy the renderer's catalog (poses, props, …) to the API, which builds the storyboard schema from it
	cp apps/renderer/src/catalog.json apps/api/config/renderer_catalog.json

eval-offline: ## grade recorded eval answers (no network, no cost; what CI runs)
	python3 evals/run.py --offline

voice-models: ## download the free Kokoro voice (about 330 MB, once): make voice-models [STUDIO=1]
	@if [ -n "$(STUDIO)" ]; then \
	  source $(S)/lib.sh && load_env .env.studio && python3 $(S)/fetch_voice_models.py "$${VOICE_MODELS_DIR:-$$STUDIO_MEDIA_ROOT/models}"; \
	else \
	  $(DEVENV) $(API) python3 ../../$(S)/fetch_voice_models.py "$${VOICE_MODELS_DIR:-$$MEDIA_ROOT/models}"; \
	fi

IMAGE_PY := uv run --no-project --python 3.12 --with mflux==0.24.0 python $(S)/image_server.py

image-models: ## download the free picture model, FLUX.2 [klein] 4B (about 9 GB, once; D34)
	$(IMAGE_PY) --download

guide: ## retake the user guide's screenshots (docs/user-guide.md); demo data, fake AI, ₹0
	@$(S)/guide.sh

image-server: ## run the local picture service on 127.0.0.1:8189 for dev and studio (Ctrl-C stops it; D34)
	$(IMAGE_PY) --port 8189

migration: ## create an Alembic revision: make migration NAME=add_x
	@test -n "$(NAME)" || (echo "usage: make migration NAME=short_name" && exit 2)
	$(DEVENV) $(API) uv run alembic revision --autogenerate -m "$(NAME)"

migrate: dev-db ## apply migrations to the dev database
	$(DEVENV) $(API) uv run aimantra-migrate upgrade

images: ## build studio images: make images VERSION=x.y.z
	@test -n "$(VERSION)" || (echo "usage: make images VERSION=x.y.z" && exit 2)
	@$(S)/images.sh $(VERSION)

release: ## release to studio: make release VERSION=x.y.z
	@test -n "$(VERSION)" || (echo "usage: make release VERSION=x.y.z" && exit 2)
	@$(S)/release.sh $(VERSION)

rollback: ## roll studio back: make rollback VERSION=x.y.z
	@test -n "$(VERSION)" || (echo "usage: make rollback VERSION=x.y.z" && exit 2)
	@$(S)/rollback.sh $(VERSION)

studio-up: ## start studio on the installed version
	@source $(S)/lib.sh && test -n "$$(studio_version)" || (echo "studio is not installed yet: make release VERSION=0.1.0" && exit 1)
	@source $(S)/lib.sh && studio up -d --wait db api worker renderer web

studio-down: ## stop studio (data kept)
	@source $(S)/lib.sh && VERSION="$${VERSION:-$$(studio_version)}" studio down

studio-logs: ## follow studio logs
	@source $(S)/lib.sh && studio logs -f --tail 100

backup: ## back up studio now (database + media)
	@$(S)/backup.sh manual

restore: ## restore: make restore FILE=<backup dir> [TARGET=scratch|studio]
	@test -n "$(FILE)" || (echo "usage: make restore FILE=<backup dir or db.dump> [TARGET=scratch|studio]" && exit 2)
	@$(S)/restore.sh "$(FILE)" $(or $(TARGET),scratch)

restore-test: ## restore the latest backup into a scratch database and check it
	@source $(S)/lib.sh && load_env .env.studio && latest=$$(ls -1d "$$BACKUP_ROOT"/*/ 2>/dev/null | sort | tail -1) && \
	  test -n "$$latest" || (echo "no backups yet: make backup" && exit 1); $(S)/restore.sh "$$latest" scratch

smoke: ## smoke test: make smoke ENV=dev|studio
	@$(S)/smoke.sh $(or $(ENV),dev)

clean-media: ## purge studio render intermediates older than DAYS (default 14); never finished renders or assets
	@source $(S)/lib.sh && load_env .env.studio && find "$$STUDIO_MEDIA_ROOT/tmp" -type f -mtime +$(or $(DAYS),14) -print -delete 2>/dev/null || true

backup-schedule: ## install the nightly studio backup (launchd); make backup-schedule REMOVE=1 to remove
	@$(S)/backup-schedule.sh $(if $(REMOVE),remove,install)

create-owner: ## make someone an Owner: make create-owner EMAIL=you@gmail.com [STUDIO=1]
	@test -n "$(EMAIL)" || (echo "usage: make create-owner EMAIL=you@gmail.com [STUDIO=1]" && exit 2)
	@STUDIO=$(STUDIO) $(S)/admin.sh create-owner '$(EMAIL)'

login-link: ## print a one-time 15-minute sign-in link: make login-link EMAIL=… [STUDIO=1]
	@test -n "$(EMAIL)" || (echo "usage: make login-link EMAIL=you@gmail.com [STUDIO=1]" && exit 2)
	@STUDIO=$(STUDIO) $(S)/admin.sh login-link '$(EMAIL)'

tunnel-up: ## start the Cloudflare Tunnel for studio (installs the LaunchAgent if needed)
	@$(S)/tunnel.sh up

tunnel-down: ## stop the Cloudflare Tunnel
	@$(S)/tunnel.sh down

tunnel-status: ## is the tunnel running and connected?
	@$(S)/tunnel.sh status

tunnel-logs: ## follow the tunnel log
	@$(S)/tunnel.sh logs
