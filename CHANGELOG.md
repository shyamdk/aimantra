# Changelog

All notable changes to AI Mantra. Versions follow `0.<feature>.<patch>` until v1.0 (docs/04 §4).

## [Unreleased]

## [0.1.0] - 2026-12-14

### Added
- F0 foundation: monorepo with `apps/api` (FastAPI, health checks, settings, JSON logging, Alembic, procrastinate
  worker with a heartbeat task), `apps/web` (Next.js shell: Topics, Videos, Assets, Results, Settings, health
  indicator) and `apps/renderer` (Remotion 3-second test video, render script and render service).
- Dev and studio environments (Docker Compose, linux/arm64 images, ports bound to 127.0.0.1).
- `Makefile` entry point; release, rollback, backup, restore, smoke-test and nightly-backup scripts.
- GitHub Actions CI (lint, types, tests, offline evals, image build, dependency audit, secret scan) and a gitleaks
  pre-commit hook.
