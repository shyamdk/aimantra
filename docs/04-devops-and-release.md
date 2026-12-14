# 04 · DevOps and release process

**AI Mantra · Version 5.2 · 14 December 2026**

Goal: every feature (F0, F2, …) is built on its own branch, tested automatically, merged, released as a version, and installed into a stable local environment that holds real channel data, with a way back if something breaks.

## 1. Environments

| Environment | Purpose | How it runs | Data |
|---|---|---|---|
| **dev** | Building and trying features | Postgres in Docker; API, worker, web and renderer run natively with hot reload (`make dev`) | Throwaway database `aimantra_dev`, seeded with fixtures |
| **test** | Automated tests | Same as dev locally; in CI, a fresh Postgres service per run | Created and dropped per run |
| **studio** | The real thing, shared by the whole team: the channel, assets and published videos | Everything in Docker from **released, tagged images** (`make studio-up`) | Database volume `aimantra_studio` plus `MEDIA_ROOT`, both backed up |
| **cloud** (later) | Always-on hosting | The same studio Compose file on an ARM VM | Managed Postgres and object storage |

Ports: dev uses 3000 (web) and 8000 (API); studio uses 3100 and 8100, so both can be installed side by side. All bind to `127.0.0.1`.

**Team access to studio:** studio runs on one **host laptop**. Teammates reach it from their own computers through the private tunnel chosen in F1 (Tailscale or Cloudflare Tunnel with Access; see 03 §14), never through a public port. While the team relies on it, the host laptop stays plugged in with sleep disabled (System Settings → Energy, or `caffeinate` during working hours). Anyone else who builds features runs their own dev environment on their own machine; only the host runs studio.

## 2. Repository and branches

- **Host:** the GitHub repository `shyamdk/aimantra`, **public for now** (decision D23). Everything committed is visible to anyone, so secrets live only in `.env.*` files (git-ignored) and the gitleaks hook and CI scan block keys. The working name can change later without renaming the repository.
- **Trunk-based:** `main` is always releasable. One short-lived branch per feature or fix: `feat/F04-topic-inbox`, `fix/F04-score-nulls`.
- **Commits:** Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`), referencing the feature ID, for example `feat(F04): add score breakdown endpoint`.
- **Pull requests:** every feature goes through a PR so CI runs and the diff is reviewed, by a second person when one is available. Squash-merge.
- **Unfinished work:** may merge behind a **feature flag** (off by default in studio). Flags live in the `feature_flags` table and are toggled from Settings.

## 3. Continuous integration (GitHub Actions)

Runs on every pull request and on `main`:

| Job | What it does |
|---|---|
| `lint` | `ruff check`, `ruff format --check`, `eslint`, `prettier --check` |
| `types` | `mypy` (API), `tsc --noEmit` (web, renderer) |
| `test-api` | `pytest` against a Postgres service; includes `alembic upgrade head` on an empty database **and** a downgrade/upgrade round-trip of the latest migration |
| `test-web` | `vitest` |
| `evals-offline` | Eval hard gates against recorded responses (no paid calls) |
| `build` | Builds `linux/arm64` images for api, worker, web and renderer (cached); does not push on PRs |
| `audit` | `pip-audit`, `pnpm audit --prod` (warnings don't block; high severity does) |

No secret is needed for CI except, later, an optional key for live evals that run only on manual trigger.

## 4. Versioning and releases

- **Semantic versions:** `0.<feature>.<patch>` until v1.0. Each completed feature bumps the minor version: F0 → `v0.1.0`, F1 → `v0.2.0`, … F13 → `v0.14.0`, then **`v1.0.0`** once the Phase 1 end-to-end checklist passes.
- **`CHANGELOG.md`:** updated in each feature PR under "Unreleased", moved under the version at release.

**Release steps (`make release VERSION=0.4.0`):**

1. Check that the working tree is clean and on `main`, CI is green, and the version is greater than the last tag.
2. Move "Unreleased" into the version section of `CHANGELOG.md`; commit; tag `v0.4.0`.
3. Build the images locally, tagged `aimantra-*:0.4.0`.
4. **Back up studio** (database dump plus a manifest of media; see §6).
5. Run migrations against studio (`alembic upgrade head` in a one-off container).
6. Restart studio on the new images and wait for `/health/ready`.
7. Run the **smoke test** (`make smoke ENV=studio`): health, list channels, list topics, render a 3-second test composition.
8. Print a summary. On any failure: stop and run the rollback (below) automatically.

**Rollback (`make rollback VERSION=0.3.0`):** stop studio, restore the backup taken in step 4, start the previous image tag. Migrations should be additive so rollback rarely needs the restore. Destructive schema changes (dropping or renaming columns) are split across two releases: first stop using the column, then drop it in a later release.

## 5. Makefile: the single entry point

| Command | Does |
|---|---|
| `make setup` | Install tool versions (uv, pnpm, Node, Python 3.12), dependencies, git hooks; copy `.env.example` to `.env` if missing |
| `make dev` | Start the dev Postgres and run API, worker, web and renderer watchers together |
| `make test` / `make lint` / `make types` | As in CI |
| `make eval` | Live evals (paid; asks for confirmation and shows the estimated cost) |
| `make migration NAME=...` | Create an Alembic revision |
| `make release VERSION=x.y.z` | §4 |
| `make rollback VERSION=x.y.z` | §4 |
| `make studio-up` / `studio-down` / `studio-logs` | Manage studio |
| `make backup` / `make restore FILE=...` | §6 |
| `make smoke ENV=dev\|studio` | Smoke test |
| `make clean-media DAYS=14` | Purge render intermediates older than N days (never finished renders or assets) |

## 6. Backups

- **What:** studio database (`pg_dump -Fc`) and `MEDIA_ROOT` (assets, audio, finished renders; intermediates excluded).
- **When:** before every release (automatic), nightly at a set time via `launchd` while the laptop is on, and on demand.
- **Where:** `~/AI-Mantra-Backups/` by default; set `BACKUP_ROOT` to an external disk. Keep 14 nightly copies and the last 5 pre-release copies. Time Machine covers the rest.
- **Restore test:** at F0, and again at v1.0, restore into a scratch database and run the smoke test. An untested backup doesn't count.
- **Later:** copy nightly backups to cloud object storage with `rclone`, encrypted.

## 7. Configuration and secrets

- `.env` (never committed) holds API keys (Anthropic, voice, image), the OAuth client secrets and the token encryption key. `.env.example` lists every variable with a placeholder and a comment.
- Settings are loaded and validated once at startup (pydantic-settings); a missing or invalid setting stops startup with a clear message.
- Separate `.env.dev` and `.env.studio`, so dev can never touch studio data.
- A pre-commit hook runs `gitleaks` (secret scan) and blocks commits containing keys.

## 8. Observability (enough for a small team)

- **Logs:** structured JSON (`structlog`), including a request or job ID; secrets and tokens are redacted by a logging filter. `make studio-logs` tails them.
- **Jobs page** in the UI: queued, running, failed and retried jobs, with the error and a retry button (backed by the procrastinate tables).
- **Health:** `/health/live` (process up) and `/health/ready` (database reachable, migrations current, media folder writable, renderer present).
- **Costs:** spend today, this month and per video, from `cost_entries`. An alert banner at 80 % of the monthly cap; at 100 %, paid calls are refused until the cap is raised.
- **Errors:** shown in the jobs page and logs. A hosted error tracker (for example Sentry's free tier) is optional and only added if needed.

## 9. Definition of done for every feature

- [ ] Acceptance criteria in 02 met and demonstrated in dev
- [ ] Tests for new behaviour; CI green
- [ ] Migration created if the schema changed; upgrade on an empty database passes in CI
- [ ] Prompts versioned and evals added or updated for any AI step
- [ ] Costs recorded for any paid call
- [ ] Safety checks wired where content is created
- [ ] `.env.example`, `CHANGELOG.md` and the relevant docs updated
- [ ] Released with `make release`; smoke test passes in studio
- [ ] Someone other than the person who built it has used it once in studio
- [ ] Permissions for any new endpoint are tested for every role

## 10. Feature-by-feature flow

```
pick next feature (05) ─► branch feat/Fnn-… ─► spike if listed ─► build in small commits
       ▲                                                              │
       │                                                              ▼
 use it in studio ◄── make release ◄── merge (squash) ◄── PR: CI green + you review diff
```
