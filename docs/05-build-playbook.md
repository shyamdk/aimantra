# 05 · Build playbook (for Claude Code)

**AI Mantra · Version 5.2 · 14 December 2026 · Replaces "Claude Code Execution Playbook v1"**

## How to use this

1. The working rules that used to be "paste once" now live in the repository's `CLAUDE.md`, which Claude Code loads automatically. Don't paste them.
2. Start each feature in a fresh Claude Code session with: **"Build F<n> from docs/05-build-playbook.md."**
3. Claude first replies with a plan: its understanding, the files it will touch, risks, and the spike result if the feature has one. **Approve the plan before any code is written.**
4. Claude builds on branch `feat/F<n>-…`, in small commits, and stops with a report: what changed, tests run (with output), how to try it, known gaps.
5. You try it in dev, review the PR diff, merge, then run `make release`. Use it once in studio.
6. Only then move to the next feature.

**If something is wrong:** "Don't continue. Problem: … Find the root cause, propose the smallest fix, apply only that, run the tests, show me the diff."

**Order is fixed:** F0 → F13. A feature can be split into two PRs if it gets large, but not reordered without updating this document.

---

## F0 · Foundation and release pipeline

**Prompt:** Read `docs/03-technical-spec.md` §3–4 and `docs/04-devops-and-release.md`. Create the monorepo skeleton exactly as laid out: `apps/api` (FastAPI, health endpoints, settings, structured logging, SQLAlchemy and Alembic with an empty first migration, procrastinate wired with one no-op periodic task), `apps/web` (Next.js shell with navigation: Topics, Videos, Assets, Results, Settings; plus a health indicator), `apps/renderer` (a Remotion project with one 3-second test composition and `render.mjs`), `infra/` (dev and studio Compose files, Dockerfiles for `linux/arm64`), `Makefile` with every target in 04 §5, the GitHub Actions workflow in 04 §3, `CHANGELOG.md`, `.env.example`, a gitleaks pre-commit hook, and backup, restore and release scripts. No product features.
**Acceptance:** `make setup && make dev` works on a clean clone; CI is green; `make release VERSION=0.1.0` installs studio and passes the smoke test; a backup has been restored once into a scratch database.
**Watch for:** pinned versions everywhere; nothing listening on anything but `127.0.0.1`; no secrets in git.

## F1 · Team access: sign-in, roles and activity

**Spike first:** set up both private-access options (Tailscale with `tailscale serve`; Cloudflare Tunnel with Access) against the studio smoke page, from a second computer. Report setup steps, monthly cost for our team size, and how each person gets access. **Wait for my choice.** *(Done 14 Dec 2026: Cloudflare Tunnel with Access chosen, D25; setup in 04 §1.1.)*
**Prompt:** Implement the `identity` module (03 §4–5): `users`, `sessions`, `invites`, `login_links`, `team_settings`, `audit_events`; Google sign-in (OpenID Connect, backend-owned flow with state, nonce and PKCE) limited to invited emails; invites as an allowed email plus role, with expiry; sign-out; the emergency `make login-link`; rate-limited sign-in; session cookie and CSRF protection as in 03 §14; role checks on every endpoint; the approval-rule setting; the People screen (Owner only) and the Activity screen. The first Owner is created with `make create-owner EMAIL=…`. Document the chosen tunnel in `docs/04` and add `make` targets for it.
**Acceptance:** all routes except health return 401 when signed out; an uninvited or unverified Google account is refused; a changed Google subject for the same email is refused; tests use a fake Google (no network); a test matrix calls every endpoint as Owner, Editor and Reviewer; invites expire; a disabled user's sessions stop working at once; the activity log shows who did what; a teammate's computer reaches studio through the tunnel and an outside computer can't.

## F2 · Channel profile

**Prompt:** Implement the `channels` table and module (03 §5), an API, and a Settings → Channel screen for every field in 02 §F2, including style defaults, caption style, colours and fonts, voice, music mood and pronunciation list. Seed one draft channel, "Wait, What?!", from a YAML seed file. Add the `feature_flags` table and screen.
**Acceptance:** edit, save and reload work; validation errors are clear; no channel rules are hard-coded anywhere.

## F3 · Trend sources and ingestion

**Spike first:** propose 10–15 sources for the channel (RSS plus Wikipedia top pageviews, and optionally the YouTube most-popular Science & Technology chart), with a reliability tier for each, and **wait for my approval** of the list. *(Done 14 Dec 2026: 15 sources approved plus the optional YouTube chart, D26.)*
**Prompt:** Implement `trend_sources`, `raw_items`, `stories`, `story_items`; source management UI; scheduled fetching via procrastinate plus "fetch now"; normalisation and conservative clustering as in 03 §7 steps 1–3; the SSRF guard. Tests use recorded fixtures, never live network calls.
**Acceptance:** fixture feeds parse; a malformed or timing-out feed doesn't stop the others; URL and title variants group together; distinct but similar stories stay apart (false-positive tests); errors are visible per source.

## F4 · Topic inbox and custom prompts

**Spike (added 14 Dec 2026, S6):** run the eval cases on local models through Ollama (gpt-oss:20b, gemma4:26b, qwen3.8:27b) and on Haiku; report schema validity, agreement, banned topics caught, rule-override resistance, speed and memory, and **wait for my choice** of which tasks (if any) route to a local model (D27). *(Done 14 Dec 2026, D28: on the 22 eval cases Haiku 5.5 had 0 hard-gate failures, fit in range 16/17, 2.1 s median, ₹0.31 for the whole set; gpt-oss:20b had 0 hard-gate failures and 16/17 in batches of 5 stories, but 5.5 s median with outliers up to 215 s and 12.7 GB of memory; gemma4:26b and qwen3.8:27b still to run when space allows. All routes stay on Haiku; Owner delegated the choice.)*
**Prompt:** Implement the LLM provider interface and Claude adapter (03 §6) with cost recording in `cost_entries`; scoring per 03 §7 step 4 with versioned weights; `story_scores`; Topics screen with filters, score breakdown and reason, source links, and shortlist, reject and pick actions (with an optional angle note). Add "New video from a prompt" per 02 F4 and 03 §7.1: `topic_prompts`, `stories.origin`, the safety pre-check, the editable Haiku brief, link attachments (image attachments are added in F7), and a separate "From a prompt" list. Add a **Generate** action that creates the content item and queues the job chain; until F5 and F6 exist, the chain ends at "Idea" on the board. Add the first eval cases: about 10 stories with expected fit ranges, plus about 10 prompts (on-niche, off-niche, banned topic, and a prompt that tries to override the rules).
**Acceptance:**
- ranked list with explanations; changing weights changes the ranking and records a new weights version; missing data handled conservatively;
- a prompt becomes an editable brief and a story with `origin = prompt`; a banned-topic prompt is blocked with its reason; a prompt can't change the system rules;
- attached links go through the SSRF guard;
- tests use a fake provider; one live run's cost is shown for both a trend and a prompt.

## F5 · Research pack

**Prompt:** Implement `research_packs`, `claims`, `claim_sources`; article text extraction (respect robots.txt, no paywall bypass); the research call per 03 §8 with web search and fetch tools; Research screen showing claims with their sources and statuses, with edit, add and remove. Implement the safety module skeleton (policy file, `safety_checks`, rules plus a Haiku classifier) and run it on the topic and research text.
**Acceptance:** each claim maps to sources; single-source and disputed claims are visibly flagged; a blocked topic can't proceed; evals added.

## F6 · Script and storyboard

**Prompt:** Implement `content_items` (with assignee and board status), `content_versions`, `approvals`, `comments`, `notifications`. Board screen, comments on versions and scenes, in-app notifications, and the stale-base warning when a save is based on an older version. Generate the storyboard JSON in 03 §9.1 using strict structured output whose enums come from the renderer's exported pose, prop, motion and background lists. Script editor UI: edit any field, change a scene's style, regenerate one scene, version history with diffs. Script approval gate bound to `payload_hash`, enforcing the approval rule. Safety check on the script and copy.
**Acceptance:** every edit creates a new version; approval voids if the content changes; factual sentences link to claim IDs and unlinked ones are flagged; evals for schema validity, length and claim coverage.

## F7 · Asset library and scene visuals

(Also: let a prompt (F4) attach images, which are stored as assets with "my own photo" provenance.)

**Spike S4** (image provider) first, only if the `illustrated` style is wanted now; otherwise defer it.
**Prompt:** Implement `assets` and `scene_assets`; upload (content-sniffed type, size and dimension limits, metadata stripped, checksum); licence and provenance fields defaulting to "own"; tags; the Assets screen; assigning to scenes with crop and focus point; AI suggestions for which asset fits which scene; image safety check; optional generation for `illustrated` scenes behind a flag.
**Acceptance:** an asset without provenance can't be used; oversized or wrong-type files are rejected; suggestions are shown with reasons.

## F8 · Voice and audio

**Spike S1** (voice bake-off) first; I pick the voice.
**Prompt:** Implement the TTS interface with the chosen cloud adapter and a Kokoro adapter; per-scene synthesis with pronunciations applied; word timings (provider alignment, else whisper); joining scenes; two-pass loudness normalisation; a music library (upload with licence) with ducking; `audio_tracks`; re-generating one scene; cost recording.
**Acceptance:** loudness within target; timings within about 100 ms on test clips; per-scene redo works; missing binaries produce clear setup guidance.

## F9 · Video render

**Spikes S2** (render speed) **and S3** (stick-figure rig: 3 poses) first; show me the results.
**Prompt:** Build the Remotion compositions for the four styles plus the shared layers (03 §9.2); the full pose library; caption styles from the channel profile; `render.mjs` taking `props.json`; the render job with `inputs_hash` reuse; quality checks (03 §9.4); the Video screen with preview, quality-check results and re-render.
**Acceptance:** the same inputs give the same output hash; every quality-check failure blocks with a clear reason; a failed render retries cleanly; a 60-second render time is recorded.

## F10 · Video approval and export pack

**Prompt:** Video approval gate on an exact render (stores the render's sha256), enforcing the approval rule; comments on renders. Export pack: MP4, cover frame, and per-platform title, caption, hashtags and disclosure notes as a folder and a zip. Audit events. Mark the item "ready to publish".
**Acceptance:** unapproved renders can't be exported; a new render needs new approval. **Then publish by hand for 2–4 weeks and keep notes on what to improve.**

## F11 · YouTube publishing

**Spike S5** first: create the Google Cloud project, test one upload, and start the audit request.
**Prompt:** `Publisher` interface, `platform_accounts`, `publications` with the state machine and idempotency (03 §11); YouTube OAuth on localhost with minimal scopes; encrypted tokens; resumable upload of an approved render with YouTube copy; status polling; a clear "private until audit" message; disconnect.
**Acceptance:** an unapproved render can't be published; a simulated timeout mid-upload is reconciled without a duplicate; no tokens in logs.

## F12 · Instagram and Facebook publishing

**Prompt:** Meta adapter for Instagram Reels and Facebook Page Reels using the same interface, one Meta app in development mode, resumable upload, per-platform copy, status, and disconnect. First, confirm the current permission names and limits in Meta's docs and list them for me.
**Acceptance:** same guarantees as F11; one render published to all three platforms shows three independent publication records.

## F13 · Results and cost dashboard

**Prompt:** Daily metrics pull (YouTube Analytics, Instagram and Facebook insights) into `metric_snapshots`; Results screen per video and per format or style; cost per video from `cost_entries`; monthly cap with the 80 % warning and 100 % block.
**Acceptance:** unavailable metrics show as "not available"; numbers match the platforms' own dashboards for two sample videos; the cap blocks paid calls when reached.

## v1.0 check

Run one topic all the way from the inbox to three platforms in studio, then verify: cost recorded, approvals recorded, backups restorable, CI green. Tag `v1.0.0`.
