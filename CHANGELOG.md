# Changelog

All notable changes to AI Mantra. Versions follow `0.<feature>.<patch>` until v1.0 (docs/04 §4).

## [Unreleased]

## [0.3.0] - 2026-12-14

### Added
- F2 channel profile: Settings → Channel edits name, niche, audience, tone, pillars, banned topics, default
  visual style, caption style, colours and fonts (with a preview), voice, music mood, pronunciations and target
  length; draft/active status; stale saves are refused; every change is in the activity log. The first channel,
  "Wait, What?!", is seeded as a draft from `apps/api/seeds/channel.yaml`.
- Feature flags (Settings → Feature flags), declared in code and off by default; the Owner switches them.
- Settings is split into Channel, Team and Feature flags tabs.
- Validation errors name the field and say what's wrong in plain words.

## [0.2.0] - 2026-12-14

### Added
- F1 team access: Sign in with Google (invite-only; no passwords), 14-day sessions, sign-out, an emergency
  one-time sign-in link (`make login-link`), `make create-owner`, Owner/Editor/Reviewer roles checked on every
  endpoint, a People screen (invite, change role, disable, sign out everywhere), the activity log, and the
  approval-rule setting.
- Teammates reach studio at https://studio.aimantra.net through Cloudflare Tunnel with Cloudflare Access (D25);
  `make tunnel-up` / `tunnel-down` / `tunnel-status` / `tunnel-logs`.

### Fixed
- Alembic log lines printed their format string instead of the message.

## [0.1.0] - 2026-12-14

### Added
- F0 foundation: monorepo with `apps/api` (FastAPI, health checks, settings, JSON logging, Alembic, procrastinate
  worker with a heartbeat task), `apps/web` (Next.js shell: Topics, Videos, Assets, Results, Settings, health
  indicator) and `apps/renderer` (Remotion 3-second test video, render script and render service).
- Dev and studio environments (Docker Compose, linux/arm64 images, ports bound to 127.0.0.1).
- `Makefile` entry point; release, rollback, backup, restore, smoke-test and nightly-backup scripts.
- GitHub Actions CI (lint, types, tests, offline evals, image build, dependency audit, secret scan) and a gitleaks
  pre-commit hook.
