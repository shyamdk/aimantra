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

**Team access to studio:** studio runs on one **host laptop**. Teammates reach it from their own computers at **https://studio.aimantra.net**, through **Cloudflare Tunnel with Cloudflare Access** (chosen in F1, D25), never through a public port. While the team relies on it, the host laptop stays plugged in with sleep disabled (System Settings → Energy, or `caffeinate` during working hours). Anyone else who builds features runs their own dev environment on their own machine; only the host runs studio.

### 1.1 The tunnel (Cloudflare Tunnel + Access)

How it works: `cloudflared` on the host laptop makes an outbound connection to Cloudflare and passes requests for `studio.aimantra.net` to studio's web app on `http://127.0.0.1:3100`. Nothing listens on a public port. Before any request reaches the laptop, **Cloudflare Access** asks the person to sign in (Google or a one-time email code) and lets through only the emails on the "Team" policy. Inside, studio's own Google sign-in (F1) decides who they are and what their role allows.

**Cost:** $0. Cloudflare Zero Trust Free covers up to 50 users; the domain `aimantra.net` (GoDaddy, renews 2029) uses Cloudflare's free DNS. The card asked for at Zero Trust sign-up is only charged if the team moves to a paid plan.

**Day to day:**

| Command | Does |
|---|---|
| `make tunnel-up` | Start the tunnel (installs the LaunchAgent the first time; it then starts at login and restarts by itself) |
| `make tunnel-down` | Stop it |
| `make tunnel-status` | Is it running, and how many Cloudflare connections are up |
| `make tunnel-logs` | Follow `~/Library/Logs/aimantra-tunnel.log` |

**Adding a teammate:** (1) Cloudflare dashboard → Zero Trust → Access → Policies → **Team** → add their email; (2) in studio, People → Invite, with the same Google email and a role. Removing someone is the reverse: disable them in People (their sessions end at once) and remove them from the policy.

**Signing out:** studio's **Sign out** also ends the Cloudflare session on the tunnel address (`/cdn-cgi/access/logout`).

**One-time setup (done 14 Dec 2026; repeat only on a new host laptop):**
1. Domain on Cloudflare: add `aimantra.net` to Cloudflare (free plan) and set the registrar's nameservers to the two Cloudflare gives (`brodie` / `reza.ns.cloudflare.com`). Leave DNSSEC off at the registrar unless it is set up on Cloudflare too.
2. `brew install cloudflared`, then `cloudflared tunnel login` (authorises `aimantra.net`), `cloudflared tunnel create aimantra-studio` and `cloudflared tunnel route dns aimantra-studio studio.aimantra.net`.
3. Copy `infra/cloudflared/config.example.yml` to `~/.cloudflared/config.yml` and fill in the tunnel ID. The credentials JSON in `~/.cloudflared/` is a secret: never commit or share it.
4. Zero Trust (team domain `blue-bar-552f.cloudflareaccess.com`): Integrations → Identity providers → add **One-time PIN** and **Google** (the AI Mantra studio OAuth client; add `https://blue-bar-552f.cloudflareaccess.com/cdn-cgi/access/callback` to its redirect URIs). Access → Applications → self-hosted app **studio** for `studio.aimantra.net`, session 24 hours, both login methods, policy **Team** (Allow; Emails: the team).
5. `make tunnel-up`; from a phone on mobile data, open the address: the team gets in, any other email is refused.
6. Add `https://studio.aimantra.net/api/auth/google/callback` to the Google client's redirect URIs and `https://studio.aimantra.net` to `PUBLIC_ORIGINS` in `.env.studio`.

**If it stops working:** `make tunnel-status` (not loaded → `make tunnel-up`); `make tunnel-logs`; check studio itself with `make smoke ENV=studio`. If the Mac can't resolve the name right after a DNS change, flush its cache: `sudo dscacheutil -flushcache; sudo killall -HUP mDNSResponder`.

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
| `make create-owner EMAIL=… [STUDIO=1]` | Make someone an Owner (the first Owner at install); they then sign in with Google |
| `make login-link EMAIL=… [STUDIO=1]` | Emergency: print a one-time sign-in link, valid 15 minutes (host laptop only; logged) |
| `make tunnel-up` / `tunnel-down` / `tunnel-status` / `tunnel-logs` | The Cloudflare Tunnel (§1.1) |
| `make voice-models [STUDIO=1]` | Download the free Kokoro voice (about 330 MB, once) into the dev or studio media folder; run before the first voice-over (F8) |
| `make image-models` | Download the free picture model, FLUX.2 [klein] 4B at a pinned revision (about 9 GB, once, into the Hugging Face cache) (F7, D34) |
| `make image-server` | Run the local picture service on `127.0.0.1:8189` for dev and studio; keep it running while pictures are made (Ctrl-C stops it). It unloads Ollama's model before loading its own (D34) |

## 6. Backups

- **What:** studio database (`pg_dump -Fc`) and `MEDIA_ROOT` (assets, audio, finished renders; intermediates excluded).
- **When:** before every release (automatic), nightly at a set time via `launchd` while the laptop is on, and on demand.
- **Where:** `~/AI-Mantra-Backups/` by default; set `BACKUP_ROOT` to an external disk. Keep 14 nightly copies and the last 5 pre-release copies. Time Machine covers the rest.
- **Restore test:** at F0, and again at v1.0, restore into a scratch database and run the smoke test. An untested backup doesn't count.
- **Later:** copy nightly backups to cloud object storage with `rclone`, encrypted.

## 7. Configuration and secrets

- `.env` (never committed) holds API keys (Anthropic, voice, image), the OAuth client secrets (including `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` for sign-in) and the token encryption key. `YOUTUBE_API_KEY` (optional, F3) turns on the YouTube most-popular chart source. `PUBLIC_ORIGINS` lists the addresses people open the web app at (dev `http://localhost:3000`; studio `http://localhost:3100,https://studio.aimantra.net`). `.env.example` lists every variable with a placeholder and a comment.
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
- [ ] The user guide (`docs/user-guide.md`) covers what changed for users, and `make guide` passes with fresh screenshots committed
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
