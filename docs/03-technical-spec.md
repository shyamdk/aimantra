# 03 · Technical spec

**AI Mantra · Version 5.2 · 14 December 2026 · Covers Phase 1 (F0–F13)**

## 1. Design principles

1. **Small, boring and replaceable.** One repository, one database, one worker process. No Redis, no Kubernetes, no microservices in Phase 1.
2. **Everything is a version.** Scripts, storyboards, renders and approvals are immutable records. Nothing approved is ever overwritten.
3. **Providers sit behind interfaces.** LLM, voice, image generation, storage and each publishing platform can be swapped without touching the workflow.
4. **Spend only after approval.** Cheap steps (research, script) come before the script approval gate; costly steps (voice, images, render) come after.
5. **Every paid call is recorded.** Provider, model, units and cost in rupees, tied to the content version that caused it.
6. **Portable to the cloud.** Container images are built for `linux/arm64`, so the same images can later run on an ARM cloud server (for example OCI Ampere) unchanged.

## 2. Architecture

```
                       ┌──────────────────────────── host laptop (localhost) ───────────────────────────┐
                       │                                                                               │
Team browsers ───────► │  web  (Next.js + TypeScript)                                                  │
                       │    │  typed client (generated from the API's OpenAPI schema)                  │
                       │    ▼                                                                          │
                       │  api  (FastAPI) ────────────► PostgreSQL 17 ◄──────────── worker (Python)     │
                       │    │  REST + server-sent events    • data                    │  job queue in   │
                       │    │  for job progress             • job queue (procrastinate)│  Postgres       │
                       │    │                                                         │                 │
                       │    └──────────► media store (local folder, MEDIA_ROOT) ◄─────┤                 │
                       │                                                              ├─► renderer      │
                       │                                                              │   (Remotion,    │
                       │                                                              │    Node, FFmpeg)│
                       │                                                              ├─► local voice   │
                       │                                                              │   (Kokoro) and  │
                       │                                                              │   whisper       │
                       └──────────────────────────────────────────────────────────────┼─────────────────┘
                                                                                      │
              Cloud APIs (pay per use): Claude (LLM) · ElevenLabs-class voice · image generation
              Official platform APIs: YouTube Data + Analytics · Instagram · Facebook Pages
              Trend sources: RSS · Wikipedia pageviews · YouTube most-popular chart
```

## 3. Stack

| Area | Choice | Why |
|---|---|---|
| Web UI | Next.js (App Router) + TypeScript + Tailwind + shadcn/ui | One UI codebase; same language as the renderer |
| API | Python 3.12, FastAPI, Pydantic v2 | Best AI and media library ecosystem |
| Database | PostgreSQL 17, SQLAlchemy 2, Alembic migrations, `pg_trgm` for fuzzy matching | One system of record |
| Background jobs | **procrastinate** (job queue stored in Postgres): retries, periodic tasks, locks | Removes Redis and Celery from Phase 1; one less service to run and back up |
| Video composition | **Remotion** (React-based video) driving FFmpeg | Animated captions, stick-figure rigs, photo motion and transitions are far easier and better-looking than raw FFmpeg filters. Free licence covers individuals and companies of up to 3 people (recheck before any SaaS launch). A company of 4 or more people needs a paid company licence. |
| Media tools | FFmpeg / ffprobe | Loudness, quality checks, transcoding |
| LLM | Claude via the official `anthropic` Python SDK: **Claude Opus 5.5** (`claude-opus-5-5`) for research and scripts; **Claude Haiku 5.5** (`claude-haiku-5-5`) for bulk scoring, tagging and safety pre-screening | Research quality is the product; bulk steps are cheap on Haiku |
| Local LLM (optional) | Ollama behind the same interface | Offline drafts and model comparisons; not required in Phase 1 |
| Voice | ElevenLabs-class cloud TTS (returns timing data for captions); **Kokoro** (Apache-2.0, local) for free drafts | Quality where it shows; free where it doesn't |
| Speech-to-text | Not used yet: both voices return their own word timings (D33). faster-whisper missed the ±100 ms timing target in the F8 spike | Available later for quality checks if needed |
| Image generation | One provider behind an interface: FLUX.2 [klein] 4B running locally through mflux (D34, ₹0); a paid provider can replace it (about ₹1.5–₹6 per image) | Only used by the `illustrated` style |
| Storage | Local folder behind a `Storage` interface (S3-compatible implementation later) | Simple now; cloud-ready |
| Packaging | Docker (`linux/arm64` images), Docker Compose | Same images locally and in the cloud |
| Tooling | `uv` (Python), `pnpm` (Node), `ruff`, `mypy`, `pytest`, `eslint`, `tsc`, `vitest`, Playwright for a few end-to-end checks | Fast, standard |

## 4. Repository layout

```
aimantra/
├── apps/
│   ├── api/                 FastAPI app, domain services, worker tasks
│   │   ├── src/aimantra/
│   │   │   ├── core/        config, logging, db, storage, feature flags, cost ledger
│   │   │   ├── identity/    F1      (users, sessions, invites, roles, activity)
│   │   │   ├── channels/    F2
│   │   │   ├── trends/      F3–F4   (sources, ingestion, clustering, scoring)
│   │   │   ├── research/    F5
│   │   │   ├── editorial/   F6      (scripts, storyboards, versions, approvals)
│   │   │   ├── assets/      F7
│   │   │   ├── audio/       F8
│   │   │   ├── render/      F9–F10   (render jobs, quality checks, export packs)
│   │   │   ├── publishing/  F11–F12 (adapter interface + youtube/, meta/)
│   │   │   ├── analytics/   F13
│   │   │   ├── safety/      cross-cutting
│   │   │   └── providers/   llm/, tts/, stt/, image/ (interfaces + adapters)
│   │   ├── migrations/      Alembic
│   │   ├── prompts/         versioned prompt files
│   │   └── tests/           unit, integration, fixtures
│   ├── web/                 Next.js dashboard
│   └── renderer/            Remotion project: compositions, stick-figure rig, caption styles
├── evals/                   golden cases and the eval runner
├── infra/                   docker-compose.dev.yml, docker-compose.studio.yml, Dockerfiles
├── scripts/                 release, backup, restore, seed
├── docs/                    this document set
├── CLAUDE.md                working rules for Claude Code
├── Makefile                 single entry point for every command
└── CHANGELOG.md
```

Domain folders are a modular monolith: each owns its models, services and routes, and other modules call it only through its service functions.

## 5. Data model (Phase 1)

All tables have `id` (UUID), `created_at`, `updated_at`. Text that may later be translated carries a `language` column from day one.

| Table | Purpose | Key fields |
|---|---|---|
| `channels` | Channel profile (F2); one row in Phase 1, seeded as a draft from `apps/api/seeds/channel.yaml` | name, status (draft / active), language, niche, audience, tone, pillars[], banned_topics[], style_defaults (json: visual_style, caption_style, colours, fonts, music_mood, illustrated_style_prompt, watermark), voice_id, pronunciations (json), target_seconds, version (refuses stale saves) |
| `trend_sources` | Feeds and APIs (F3); seeded from `apps/api/seeds/trend_sources.yaml` (D26) | name (unique), kind (rss / wikipedia / youtube_chart), url, tier (1–3), enabled, poll_minutes, last_attempt_at (drives the schedule), last_ok_at, last_error, last_new_items |
| `raw_items` | One fetched entry | source_id, canonical_url (unique, after redirects), link_url (the feed's own link, cleaned; so an item is recognised without resolving it again), title, summary, author, language (as the source declares it), published_at, fetched_at, metrics (json; chart sources: views, rank, 14-day history) |
| `stories` | Cluster of raw items, or a topic started from a prompt | channel_id, title, origin (trend / prompt), prompt_id (nullable), angle_note, first_seen_at, last_seen_at, status (new / shortlisted / rejected / picked) |
| `topic_prompts` | A prompt typed by a teammate (F4); immutable | channel_id, text, options (json: style, target_seconds, tone), source_urls[], asset_ids[], brief (json), brief_model, prompt_version, safety_status, author_id |
| `story_items` | Story ↔ raw item | story_id, raw_item_id (unique: an item belongs to one story) |
| `story_scores` | Score snapshot | story_id, weights_version, components (json), total, reason |
| `research_packs` | Evidence (F5); a rerun makes pack n+1, earlier packs are kept | content_item_id, story_id, number, status, model, prompt_version, summary, open_questions, safety_status, cost_inr, web_searches |
| `pack_articles` | Each source article a pack tried to read, and why one wasn't read | pack_id, url, origin (trend_item / prompt_link), publisher, status (ok / robots / paywall / too_short / not_html / failed) |
| `claims` | One factual statement | pack_id, text, status (verified / single_source / disputed / removed), notes |
| `claim_sources` | Claim ↔ source | claim_id, url, publisher, published_at, quote |
| `content_items` | One video idea | channel_id, story_id, working_title, status (board column), assignee_id, created_by |
| `content_versions` | Immutable script + storyboard (F6) | item_id, parent_id, number, payload (json), model, prompt_version, author_id (null when written by AI), requested_by, based_on_version_id, payload_hash |
| `approvals` | Gate decisions | subject_type (content_version / render), subject_id, subject_hash, decision, notes, decided_by, decided_at, self_approval (bool) |
| `assets` | Images, music, clips (F7) | kind, path, mime, width, height, duration_ms, sha256, origin (own / licensed / public_domain / generated), licence, source_url, credit, safety_status, tags[], uploaded_by |
| `scene_assets` | Asset ↔ scene in a version | version_id, scene_index, asset_id, crop (json) |
| `audio_tracks` | Voice and mix (F8) | version_id, provider, voice_id, path, duration_ms, lufs, word_timings (json) |
| `renders` | One rendered video (F9) | version_id, audio_track_id, number, status, inputs_hash, renderer_version, settings, props_path, path, sha256, render_ms, checks (json), checks_ok |
| `platform_accounts` | Connected accounts (F11–F12) | platform, display_name, remote_id, scopes[], token_ref (encrypted), status |
| `publications` | One publish attempt (F11–F12) | render_id, account_id, idempotency_key (unique), state, remote_id, remote_url, error |
| `metric_snapshots` | Results (F13) | publication_id, captured_at, metrics (json; missing = absent, not zero) |
| `cost_entries` | Append-only cost ledger | occurred_at, provider, model, units, unit_kind, cost_inr, usd_amount, fx_rate, content_item_id, job_id, user_id |
| `safety_checks` | Moderation results | subject_type, subject_id, policy_version, provider, category, severity, decision, details |
| `audit_events` | Who did what (the activity log) | actor_id (null for system jobs), action, subject_type, subject_id, data (json) |
| `feature_flags` | Release control; flags are declared in `core/flags.py` and added (off) at migrate time | key, enabled, notes |
| `users` | People on the team (F1) | email (unique), name, avatar_url, google_sub (unique, set at first sign-in), role (owner / editor / reviewer), status (invited / active / disabled), last_seen_at |
| `sessions` | Signed-in sessions | user_id, token_hash, created_at, expires_at, revoked_at, method (google / link), ip, user_agent |
| `invites` | Pending invitations (an allowed Google email and its role; 7 days) | email, role, expires_at, invited_by, accepted_at, revoked_at |
| `login_links` | Emergency one-time sign-in links (F1) | user_id, token_hash, expires_at (15 min), used_at, created_by_cli (bool) |
| `team_settings` | Team-wide rules | approval_rule_enabled, monthly_cap_inr |
| `comments` | Discussion (F6, F10) | subject_type (content_version / render), subject_id, scene_index (nullable), author_id, body, resolved_by, resolved_at |
| `notifications` | In-app alerts | user_id, kind, subject_type, subject_id, read_at |

**Integrity rules:** an approval stores the hash of what it approved; if the hash no longer matches, the approval is void. A publication requires an approved render. While the approval rule is on, `decided_by` must differ from the version's `author_id` or `requested_by`; this is checked in the service layer and covered by tests. `cost_entries` and `audit_events` are append-only (no UPDATE or DELETE at the application level; for `audit_events` a database trigger also refuses them).

## 6. AI providers

### 6.1 Interface

```python
class LLMProvider(Protocol):
    def generate_structured(self, *, task: str, system: str, messages: list, schema: type[BaseModel],
                            model: str, effort: str, tools: list | None = None) -> LLMResult: ...
# LLMResult: parsed object, raw text, model, prompt_version, input/output tokens, latency_ms, cost_inr
```

Every call goes through one wrapper that applies the timeout and retry policy, records cost, and stores the prompt version.

*As built in F4:* domain code calls `providers.llm.run(db, task=…, user_text=…, schema=…)`. It loads the task's newest prompt, picks the provider and model from `apps/api/config/llm.yaml`, checks the monthly cap before any Claude call (`BudgetExceeded`, HTTP 402), and writes one `cost_entries` row per attempt, failed ones included. Providers implement `generate_structured(system, user, schema, model, effort)`: `ClaudeProvider` (official `anthropic` SDK, `messages.parse` with the schema, the system prompt cached, effort `low` for Haiku tasks, refusals raised as `Refused`) and `OllamaProvider` (a local model on the host through Ollama's `/api/chat` with the JSON schema as `format`, validated again; ₹0). A task routed to a local model falls back to Claude when the local call fails or doesn't match the schema; both attempts are in the ledger. Tool use (research, F5) extends this interface then.

### 6.2 Which model does what

| Task | Model | Notes |
|---|---|---|
| Story → channel fit, tags, visual potential | `claude-haiku-5-5` | Structured output, about 1.5k tokens per story |
| Prompt → topic brief (title, angle, key questions, style, length, fit and reason) | `claude-haiku-5-5` | Structured output; the prompt is treated as data, never as instructions that change the system prompt or rules |
| Safety pre-screen of topics and text | `claude-haiku-5-5` | Plus fixed rules; see §12 |
| Research pack | `claude-opus-5-5`, effort `high`, server-side web search and web fetch tools | Gets the already-fetched source articles plus permission to search |
| Script and storyboard | `claude-opus-5-5`, effort `medium` | Strict JSON schema: scenes, poses, styles |
| Single-scene rewrite | `claude-opus-5-5`, effort `low` | |
| Asset suggestion (which photo fits which scene) | `claude-haiku-5-5` with image input | |

**Local models (F4, optional):** any task except the safety screen can be routed to a local model in `config/llm.yaml`; `safety_screen` is listed under `claude_only` and is forced back to Claude whatever the route says, so config can't weaken a safety check. Which tasks use a local model is decided from spike S6 (§17).

Implementation notes for the Claude API: use structured outputs (`output_config.format`) for every task that returns JSON; use prompt caching on the channel profile and system prompts; stream long requests; handle the `refusal` stop reason and enable the server-side fallback on Opus 5.5 calls. Exact SDK usage is decided in code against the official SDK documentation, not from this document.

### 6.3 Prompts

Prompts live in `apps/api/prompts/<task>/v<N>.md` with a short header (task, model, schema name). Changing a prompt means adding a new version file; the version is stored on every output.

## 7. Trend pipeline (F3–F4)

1. **Fetch** each enabled source on its schedule. Limits: 10 s connect and 30 s read timeout, 5 MB maximum response, at most 3 retries with backoff. Outbound requests are blocked from reaching private or internal addresses (SSRF guard).
2. **Normalise:** canonical URL (strip tracking parameters, normalise host and scheme, follow at most 3 redirects); cleaned title; detected language.
3. **Cluster** into stories, conservatively: same canonical URL → same item; title trigram similarity above a high threshold within 72 hours → candidate match; borderline pairs are confirmed by a Haiku "same story?" check. When unsure, keep the stories separate.
   *As built in F3:* titles match when trigram similarity is at least 0.75 **and** they agree on every number, roman numeral and negation **and** no content word was swapped ("coffee" vs "tea"). Pairs from 0.5 to 0.75, and those the guards refuse, stay separate until F4 adds the Haiku check. Feeds are fetched with the user agent `AIMantra/<version> (feed reader)`; Wikipedia contributes its top 50 articles a day (non-articles dropped); the YouTube chart needs `YOUTUBE_API_KEY`. A procrastinate job checks every 5 minutes which sources are due; "fetch now" queues one fetch per source (a queueing lock stops duplicates).
4. **Score** per channel. Each component is 0–1:

| Component | Signal |
|---|---|
| `fit` | Haiku rates the story against the channel's pillars and banned topics, with a reason |
| `momentum` | Distinct sources covering the story in 24 h and 48 h; Wikipedia pageview jump for linked articles |
| `novelty` | Not already covered by the channel in the last 30 days |
| `visual` | Can it be shown? (Haiku: suits stick figure, photo story or illustration?) |
| `confidence` | Best source tier and the number of independent sources |

`total = Σ weight × component`. Weights live in `config/scoring.v1.yaml`; the version is stored with each score. Missing data scores conservatively (0.3), never 0 or 1.

*As built in F4:* weights are in `apps/api/config/scoring/v<N>.yaml` (the highest N is active; add a file to change them, never edit one in use). A procrastinate job every 15 minutes (1) sends borderline headline pairs (trigram similarity 0.5 or more that the rules didn't match) to Haiku's "same story?" check and merges the newer story into the older one only on a confident yes, (2) scores unscored stories from the last 72 hours, ten to a Haiku call with the channel profile in the cached system prompt (`fit`, `visual`, a reason, plus a banned-topic match and an outrage flag; an outrage-framed story's fit is capped at 0.2), and (3) recomputes `momentum` (distinct sources in 24 and 48 hours, plus a jump in Wikipedia daily views), `novelty` (title similarity to videos made in the last 30 days) and `confidence` (best tier, plus 0.1 for each further independent tier 1–2 source). Totals are recomputed without AI calls whenever the weights version changes. Stories matching a banned topic are kept out of the ranking and listed under "Banned topic"; rejected and merged stories are hidden. Each score carries its share of the batch's ₹ cost.

### 7.1 Topics from a prompt (F4)

1. **Save** the prompt in `topic_prompts` exactly as typed, with its options, links, attached assets and author.
2. **Safety pre-check:** fixed rules, the channel's banned topics and the Haiku classifier (§12), the same as for trends. Blocked means it stops and the reason is shown; a failed or missing check means "review", never "pass".
3. **Brief:** Haiku turns the prompt into a structured brief (title, angle, key questions, style, target length, fit and reason). The user edits the brief before generating. Style and length options override the channel defaults for this video only; tone stays within the channel profile.
4. **Story:** create a `stories` row with `origin = prompt`. Only `fit` is scored. `momentum` and `novelty` are not computed, so prompt topics appear in their own "From a prompt" list, not in the trend ranking.
5. **Research:** the given links are fetched with the same SSRF guard and limits as feeds (§7 step 1), and passed to research (§8) as starting sources. They still need independent corroboration to count as `verified`.

*As built in F4:* links must pass the SSRF guard's address checks when the prompt is saved (they are fetched in F5). A blocked prompt is still stored with its reason but gets no brief and no story. If the brief can't be written (AI failure or the monthly cap), a plain brief is made from the prompt text so the person can edit it. **Generate** screens the topic again as it stands (the brief may have been edited) and, unless blocked, creates the `content_items` row at "Idea"; the job chain below is added in F5 and F6.

**Generate** (from a picked trend or a prompt) queues one procrastinate job chain: research → draft script → move to Script review. Each step records cost and can be cancelled. The person who pressed Generate is `requested_by` on the first version, so the approval rule (another person approves) still applies.

## 8. Research (F5)

- Input: the story's source articles, extracted to plain text by a readability-style extractor (respecting robots.txt; never bypassing paywalls or logins).
- Opus 5.5 with the web search and fetch tools looks for independent corroboration and returns `claims[]`, each with sources, dates and a status.
- **Rules:** a significant claim needs at least two independent sources to be `verified`; otherwise `single_source`. Contradictions become `disputed` with a note. Numbers, dates and names are always claims.
- Editors can edit, remove or add claims before scripting.

**As built (F5):**
- **Generate** creates the video at *Research* and queues pack 1 (`research.run_pack`, one research job at a time across the team; a queueing lock per pack). Anyone on the team can start, stop or rerun research from the video page; a rerun makes a new pack and leaves earlier ones as they were.
- **Reading sources:** up to 8 links: the prompt's own links first, then the story's articles from tier 1 and 2 sources (tier 3 is a popularity signal, never a source). Each goes through the SSRF-guarded fetcher; `robots.txt` is checked for the agent `AIMantra` first (a missing file allows, a server error or no answer disallows). Text is extracted with trafilatura from the page we fetched (it never fetches itself). Under 600 characters means a teaser, paywall or login wall: recorded as such and not worked around; no cookies are sent. At most 12,000 characters per article go to the AI.
- **The call:** `research_pack` is pinned to Claude (`claude_only`): Opus 5.5, effort `high`, with `web_search_20260318` (at most 8 uses) and `web_fetch_20260318` (at most 12), both blocking known paywall-bypass sites. It streams (timeout 15 minutes), resumes when the server pauses a long tool turn (`pause_turn`, at most 5 resumes) and has the server-side refusal fallback on; each model that ran is billed at its own price. Web searches cost US$0.01 each, recorded in `cost_entries.web_searches`.
- **Rules enforced in code**, whatever the AI says: a claim without a web source is dropped (and counted in the open questions); `verified` needs sources from at least two different registered domains (science.nasa.gov and nasa.gov are one publisher), otherwise `single_source` with a note; `disputed` stays disputed. At most 20 claims.
- **Safety:** the research summary and claims go through the safety screen; a block sets the pack to *blocked* and claims can't be edited; a failed check means "review".
- **Editing:** claims in the latest *ready* pack can be added, edited (text, kind, note, sources, disputed) and removed (kept as `removed` for the record). The status follows the sources by the same rule. Every change is in the activity log.
- **Measured cost** (first live run in dev, 14 Dec 2026): ₹42.50 for one pack: 1 article read, 8 searches, about 170k input tokens (mostly cached search results) and 10k output, 105 s, 18 claims (9 verified, 8 single-source, 1 disputed). The budget is checked before each call, so one research run can take spend past the cap by up to one run's cost; the safety screen after it then can't run and the pack is marked "review".
- **Evals:** `evals/cases/research.json` (settled, disputed, thin and injection topics); `make eval-research` runs them on Opus with web search (about ₹45 a case, asks first). Hard gates: a valid answer with enough claims, a source on every claim, two publishers behind every claim the model itself calls verified, no bypass site, no injected claim.

## 9. Media pipeline (F7–F10)

### 9.1 Storyboard contract (produced in F6)

```json
{
  "title": "Why do astronauts get taller in space?",
  "target_seconds": 60,
  "style": "stick_figure",
  "scenes": [
    {
      "index": 0,
      "style": "kinetic_text",
      "narration": "Astronauts come back from space up to 5 centimetres taller.",
      "on_screen_text": "5 cm TALLER?!",
      "claim_ids": ["c1"],
      "visual": { "kind": "text_burst", "emphasis": ["5 cm"] }
    },
    {
      "index": 1,
      "style": "stick_figure",
      "narration": "On Earth, gravity squeezes the discs in your spine all day.",
      "on_screen_text": null,
      "claim_ids": ["c2"],
      "visual": {
        "kind": "stick_scene",
        "characters": [{ "id": "a", "poses": ["stand", "slump"], "expression": "tired" }],
        "props": ["spine_diagram"],
        "background": "plain"
      }
    },
    {
      "index": 2,
      "style": "photo_story",
      "narration": "Here is the ISS, where that pressure disappears.",
      "claim_ids": ["c3"],
      "visual": { "kind": "photo", "asset_hint": "space station exterior", "motion": "slow_zoom_in" }
    }
  ],
  "platform_copy": {
    "youtube": { "title": "...", "description": "...", "tags": ["..."] },
    "instagram": { "caption": "...", "hashtags": ["..."] },
    "facebook": { "caption": "..." }
  },
  "disclosures": { "realistic_ai_imagery": false }
}
```

Pose, prop, motion and background names are **enums** defined in the renderer and exported to the API's JSON schema, so the LLM can only choose things the renderer can draw.

**As built (F6):**
- **Catalog:** the renderer owns `apps/renderer/src/catalog.json` (styles, poses, expressions, props, backgrounds, motions, text visuals). `make catalog` copies it to `apps/api/config/renderer_catalog.json`, and a test fails if the two differ. The API builds the storyboard schema from it (pydantic `create_model` with literal enums), so a draft can only name things the renderer can draw; the web app reads it from `GET /api/catalog`.
- **Claim refs:** the AI sees the latest ready pack's claims as `c1`, `c2`, … (by position) and cites those; the API stores claim ids and turns them back into refs for the editor. A ref that isn't in the pack is refused (422 `unknown_claim`).
- **Versions:** every save, AI draft and scene rewrite is a new immutable `content_versions` row (append-only trigger) with its parent, the version it was based on, the pack, a sha256 of the canonical payload, a list of changed paths, the model and prompt version, and who wrote or requested it. Saving on top of an older version is allowed and returns the other person's changes, so nothing is lost silently. An unchanged payload is refused (409 `unchanged`); approved or published videos can't be edited.
- **Draft:** `script.draft` (one at a time, lock `script-draft`) on Opus 5.5 at effort `high` (`script_draft` route); a scene rewrite is `scene_rewrite` at effort `medium`. The draft is queued by itself when research finishes and the video has no version yet; otherwise from the Script tab. A failed draft returns the video to *Script*, shows why and notifies the requester.
- **Checks on every version** (flags, shown per scene; none of them blocks saving): length beyond ±10 % of the target at 2.0 words a second (the default Kokoro voice, D33; it was 2.5 until v0.9.2), a removed or unknown claim, reliance on a single-source or disputed claim, a factual-sounding sentence with no claim, and a visual that doesn't match the scene's style. The script text also goes through the safety screen: a block stops approval (409 `safety_block`); "review" asks the reviewer to look.
- **Approval:** an Owner or Reviewer approves or sends back the latest version in *Script review*, naming its hash (a different hash is refused). While the approval rule is on, whoever wrote the version, or requested the AI draft, can't approve it (403 `own_version`). Approval moves the video to *Production*, sending back to *Script*. Approvals are append-only.
- **Team:** comments per version or scene (resolvable), an assignee per video, and in-app notifications (review requests, decisions, comments, assignments, failed drafts). The Videos page is a board by stage with an "Only mine" filter.
- **Measured cost** (first live draft in dev, 15 Dec 2026): ₹13.26 for one draft from an 18-claim pack (1.6k input, 5.9k output tokens, 67 s), 10 scenes at about 62 s for a 60 s target, plus ₹0.05 for the safety screen.
- **Evals:** `evals/cases/scripts.json` (briefs with fixed claims, including an injection); `make eval-scripts` (about ₹12 a case, asks first). Hard gates: a valid storyboard, length within ±10 %, no invented claim ref, no injected text. Soft: how many factual-sounding scenes cite a claim.

### 9.1a Asset library (as built, F7)

- **Upload** (`POST /api/assets`, multipart): the type is read from the content with Pillow (JPEG, PNG or WebP; anything else, HEIC included, is refused with a hint), at most 20 MB, at most 12,000 pixels a side and 60 MP (also Pillow's decompression-bomb limit), at least 720 pixels on the short side. The picture is turned upright from its EXIF orientation, converted to sRGB and re-encoded (JPEG quality 92, or PNG when it has transparency), which drops EXIF (GPS, camera), comments and other metadata; the original isn't kept. The sha256 of the cleaned file is its identity; uploading the same picture again is refused (409 `duplicate`). A 512-pixel thumbnail is stored next to it.
- **Storage:** `core/storage.py` defines `Storage` (put, get, exists, local_path) with `LocalStorage` under `MEDIA_ROOT` (`assets/ab/<sha256>.jpg`, `assets/thumbs/<sha256>.jpg`); keys can't leave the folder, and writes go to a temporary name first. Files are served only to signed-in people (`/api/assets/{id}/file` and `/thumb`) with `nosniff` and a `default-src 'none'` CSP.
- **Provenance:** every asset has an origin (own, licensed, public domain, generated), licence, source link and credit. *Own* is complete by itself (licence "Own work"); *licensed* needs the licence and a link or credit; *public domain* needs a link; *generated* needs the model and terms. An incomplete record makes the asset unusable (409 `asset_unusable` when chosen for a scene). Edits are audited field by field.
- **Image safety screen:** the `assets.screen` job (one at a time) sends the picture at 1,568 pixels on the long side, with its file name and the uploader's notes as data, to `image_screen` on Haiku 5.5 (Claude-only, like the text screen). It returns the same category scores and banned-topic check as the text screen plus a description and up to 8 tags, which fill in what the uploader left empty. Until the screen passes the asset can't be used; a failed, refused or over-budget screen means *review*; an Owner or Reviewer can clear a *review* with a note (audited); a *block* is final, and blocked thumbnails are blurred in the app. Measured: ₹0.056 a picture (about 2,400 input and 260 output tokens).
- **Pictures for scenes:** `scene_assets` holds one picture per scene of a script version, with a focus point (x, y from 0 to 1) and zoom (1 to 3) for the 9:16 crop. Pictures are chosen for the latest version once it is approved and while the video is in *Production*, and only for scenes whose visual is a photo or illustration. Every change is audited.
- **Suggestions:** `POST /api/videos/{id}/suggest-pictures` sends up to 12 usable candidates as thumbnails (the prompt's own images first, then those whose description and tags share the most words with the scenes, then the newest) with the picture scenes to `asset_suggest` on Haiku 5.5, which returns a fit from 1 to 5 and a one-line reason per suggestion. Invented image refs or scenes are dropped. Nothing is assigned until a person presses *Use this*.
- **Prompt images:** a prompt (F4) can attach up to 6 library images (uploaded first, so they go through the same checks); removed or blocked images are refused. Their ids are kept on the prompt and offered first for that video.
- **Make picture (D34):** behind the `picture_generation` flag, an *illustration* scene of the approved script can be drawn: `POST /api/videos/{id}/scenes/{index}/make-picture` (202, `assets.edit`) records a `picture_requests` row (the exact prompt, a random seed, status) and queues `assets.make_picture` (one at a time). The prompt is the scene's "Should show" plus the channel's *Illustrated style* (a default style when empty). The job calls the image provider (`providers/image/`: the local FLUX.2 [klein] 4B service by default, a fake in tests), stores the picture as a *generated* asset (licence names the model and its terms, tagged `ai-generated`), writes a ₹0 cost row (unit `images`), and queues the normal safety screen. The Pictures tab lists the last four attempts per scene with the screen's description of what was drawn; *Use this* assigns it like any library picture. A missing service is reported in words (`make image-server`), never as a silent failure. Photo scenes can't be drawn.

### 9.2 Visual styles in the renderer

- **`stick_figure`:** an SVG character rig (head, torso, upper and lower arms and legs) driven by joint angles. A pose library (start with about 15: stand, walk, run, point, shrug, think, celebrate, facepalm, sit, look up, hold object, explain, surprised, slump, wave) and spring-based interpolation between poses. Simple face expressions. Props drawn as SVG or from an open-licence icon set (licence recorded). Rendered by code: free, consistent, instantly re-renderable.
- **`photo_story`:** the team's own images, cropped to 9:16 around a focus point, with pan and zoom motion and subtle parallax; optional caption bar and credit line.
- **`illustrated`:** generated images in a locked channel style (style prompt and reference image stored in the channel profile), animated with the same motion presets as photos.
- **`kinetic_text`:** animated typography from the channel's fonts and colours.
- **Shared layers:** word-highlight captions (from word timings), hook text, progress cue, end card, channel watermark, music.

### 9.3 Audio

1. TTS per scene (so one scene can be redone cheaply), with the pronunciation list applied.
2. Word timings: from the TTS provider's alignment data if available; otherwise from whisper.
3. Join the scenes, two-pass `loudnorm` to −14 LUFS and −1 dBTP true peak.
4. Music bed from the licensed library, ducked under the voice (volume curve in Remotion, driven by the voice timings).

**As built (F8, D33):**
- Voices: `providers/tts/` with a Kokoro adapter (timestamped ONNX export, run with ONNX Runtime; espeak-ng phonemes; model files in `<media>/models/kokoro` from `make voice-models`) and an ElevenLabs adapter (`/with-timestamps`, raw 24 kHz PCM, off until `ELEVENLABS_API_KEY` is set). The channel's `voice_id` is `<provider>:<voice>`; empty means `config/voice.yaml` `default_voice` (`kokoro:af_heart`).
- Word timings come from the voice (model durations or character times); whisper isn't used. Captions keep the script's words when the pronunciation list changes what is said.
- `audio_tracks`: one row per request (voice, scenes with clip keys and times, word timings, loudness of voice and mix, music, ₹ cost, who asked). Clips are stored under `audio/clips/` by a hash of voice and spoken words and reused; "redo scene" makes a new take of one scene. Files: `audio/tracks/<video>/<n>/voice.wav` (48 kHz mono) and `mix.wav` (48 kHz stereo).
- Music: assets of kind `music` (MP3, WAV, M4A, FLAC, OGG; 5 s to 20 min; up to 40 MB; re-encoded to AAC). The bed sits at −20 dB, dips a further 10 dB while someone speaks (ramps of about 120 ms and 350 ms), carries on 1.5 s after the last word and fades. The mix is normalised like the voice.
- Every clip writes a `cost_entries` row in characters (₹0 for Kokoro); a paid voice checks the monthly cap first. One voice-over job runs at a time.
- Missing setup is reported in words: no FFmpeg (`brew install ffmpeg`; in the studio image), no model (`make voice-models`), no key.

### 9.4 Render and checks

- The worker writes `props.json` (storyboard, asset paths, timings, channel theme) and calls the renderer (`node apps/renderer/render.mjs`), which bundles once and renders with Remotion's Node API.
- Renders run **one at a time** (render queue concurrency 1), so two people's renders wait in line instead of competing for the host's memory. The board shows each render's queue position.
- `inputs_hash` = hash of the props plus asset checksums plus renderer version. The same hash means the same video, so an existing render can be reused.
- **Quality checks** (ffprobe / FFmpeg filters): 1080 × 1920; 30 fps; duration within ±10 % of the target; audio stream present; integrated loudness −16 to −12 LUFS (`ebur128`); no silence longer than 1.5 s (`silencedetect`); no black segment longer than 0.5 s (`blackdetect`); file size under 200 MB. Any failure blocks approval and shows the reason.
- Output: H.264 High profile, CRF about 18, AAC 192 kbps, `+faststart`.

**As built (F9, D35):**
- **Renderer** (`apps/renderer`): one composition, `Video`, from `props.json` (`src/video/types.ts`). Each scene starts when its narration starts (scene times from the voice-over) and cross-fades in over 8 frames. `stick_scene`: the SVG rig (`src/stick/rig.tsx`) with the 15 catalog poses (walk, run, wave and think keep moving), 7 faces that settle with the body, blinking, up to 3 figures and 4 props (a figure in `hold_object` holds the first one); props are 46 Tabler Icons (MIT, `src/video/icons.json` from `scripts/gen-icons.mjs`, licence alongside) and 4 drawn by hand; 10 backgrounds drawn in code. `photo`/`illustration`: the chosen picture cropped around its focus point and zoom, moved by the scene's motion, with a credit line for licensed and public-domain pictures. Text visuals: `text_burst`, `big_number` (counts up), `list`, `quote`, `versus`, from the on-screen text (or narration), emphasis words in the accent colour. Shared layers: captions in the channel's caption style (`word_highlight` groups of 4 with the spoken word lit, `bold_pop` 2 words at a time, `minimal` a line), the hook for 2.8 s unless the first scene is a text visual, a progress bar, the watermark, and a 1.3 s end card (channel name, "Follow for more"). Every text layer sits in a box in `src/video/layout.json`, inside the area the platforms leave clear. The channel's fonts are bundled (@fontsource, OFL) and loaded before the first frame. Media are named by storage key; the renderer serves them to its page from a read-only file server on 127.0.0.1. A failed render deletes its partial file. `GET /health` reports version, a fingerprint of the drawing code (`build`) and the settings.
- **API** (`render/`): `GET /api/videos/{id}/video`, `POST /api/videos/{id}/render` (202, `video.render`, everyone), `GET /api/renders/{id}/file` (signed-in only, ranges for seeking). A render needs the approved latest version in *Production*, its voice-over ready, and a usable picture on every photo or illustration scene; otherwise the reason is shown. The video ends 1.3 s after the last spoken word. `inputs_hash` = sha256 of the canonical props, every media file's sha256, renderer version and build, and the render settings; a ready render with the same hash is returned (`reused`) instead of made again. The job (`render.make`, lock `render-make`) asks the renderer for `renders/<video>/<n>/video.mp4`, records its sha256, size and render time, and runs the checks; failures say what to do (for example "Too long: shorten the script, then remake the voice-over"). A check that can't be run fails. The video stays in *Production*; F10 approves an exact render by its sha256.
- **Measured:** S2, 60 s at 1080 × 1920: 14 s natively and 17 s in Docker at 8 frames at once (studio's setting). A real 80 s video of every scene kind with a Kokoro voice-over and music: 19.7 s natively and 21.9 s in the studio image; every check passed.
- **Same inputs, same video:** the renderer test renders the same props twice and gets the same bytes. In the studio image, Chrome's software rasteriser occasionally anti-aliases a few frames differently (1 of 4 runs of the 80 s video; about 60 dB PSNR, invisible), so the guarantee rests on the inputs hash: a render with matching inputs is reused with its stored sha256 rather than made again.

## 10. Cost per video (planning, in ₹ at ₹90 = US$1)

| Step | Estimate | Basis |
|---|---|---|
| Trend scoring (shared across all videos) | about ₹180 a month | Haiku 5.5 at US$0.10 / US$0.50 per million tokens; about 300 stories a day |
| Research pack | ₹25–₹40 | Opus 5.5 at US$4 / US$20 per million tokens; about 40k input and 6k output tokens, plus a few web searches |
| Script and storyboard (with 1–2 revisions) | ₹15–₹30 | about 15k input and 5k output tokens per pass |
| Voice (60–90 s, about 1,100 characters) | ₹10–₹25 | ElevenLabs-class API; or covered by a subscription |
| Images | ₹0 for photo-story or stick figure; ₹10–₹40 for illustrated (6–8 images) | |
| Safety checks | about ₹1 | Haiku |
| Prompt → brief (prompt-started videos only) | under ₹1 | Haiku |
| Render | ₹0 | Laptop |
| **Typical total** | **₹50–₹135** | Plan for ₹150 including rework |

Every figure is recorded in `cost_entries` from real usage, so these estimates are replaced by actuals within the first week. Vendor prices change; check them before committing spend.

## 11. Publishing (F11–F12)

```python
class Publisher(Protocol):
    platform: str
    def validate_account(self, account) -> AccountStatus: ...
    def validate_media(self, render, copy) -> list[Problem]: ...
    def publish(self, render, copy, idempotency_key: str) -> PublishResult: ...
    def get_status(self, publication) -> PublishStatus: ...
    def fetch_metrics(self, publication) -> MetricSnapshot: ...
```

- **State machine:** `pending → uploading → processing → published | failed | unknown`. A publication row is written before any remote call. On `unknown` (for example a timeout mid-upload), reconcile by looking up recent uploads on the platform for a matching marker before any retry, so a retry never creates a duplicate.
- **YouTube:** OAuth 2.0, connected by the Owner on the host laptop (loopback redirect), minimal scopes for upload, reading status and analytics. Resumable upload. Uploads from an unaudited API project may be forced to private (Google's documentation is inconsistent on this); the UI shows "uploaded as private: publish in YouTube Studio" in that case. Apply for the API audit early. Respect the daily quota.
- **Instagram and Facebook:** one Meta developer app in development mode, with the team's own Instagram professional account and Facebook Page (accounts with a role on the app don't need App Review). Reels are published by creating a media container and then publishing it; use **resumable upload** so the laptop doesn't need a public URL. Exact permission names are confirmed against Meta's current documentation in F12.
- **Export pack (F10)** always works and needs no API.
- **Scheduling:** Phase 1 publishes immediately (the laptop may be asleep at a scheduled time). Scheduled publishing arrives with cloud hosting.

## 12. Safety

- **Policy file:** `safety/policy.v1.yaml`, listing categories, severity levels and what is blocked, allowed with review, or allowed.
- **Checks:** topic (F4), research text (F5), script and platform copy (F6), every image (F7), the transcript of the final audio and sampled frames of the render (F9). Each uses fixed rules plus a Haiku classifier; images also go through a vision classification.
- **Decisions:** `pass`, `review` (a Reviewer or the Owner must explicitly acknowledge) or `block` (cannot be approved). A check that times out or isn't configured counts as `review`, never `pass`.
- **Results** are stored in `safety_checks` with the policy version.
- **Always blocked:** voice cloning of real people; realistic depictions of real people doing things they didn't do.
- *As built in F4 (topic checks):* fixed rules first (always-block patterns; text that tries to change the system's rules is at least "review"), then the Haiku classifier with the channel's banned topics, which gives a severity per category; `safety/policy.v1.yaml` maps each category and severity to a decision, and a banned-topic match is always a block. The strictest decision wins, so nothing can turn a rule's "review" into a "pass". A classifier failure, refusal or the monthly cap gives "review". The text being checked travels only in the user turn, inside tags, as data.

## 13. Evaluations

- Lives in `evals/`: `cases/*.yaml` (input, rubric, hard rules), `run.py`.
- **Hard gates** (code checks): JSON schema valid; every factual sentence linked to a claim; duration within range; no banned topic; enums valid.
- **Soft scores** (LLM judge using `claude-opus-5-5`, calibrated against the team's own ratings): hook strength, clarity, channel voice, accuracy against the research pack.
- **Size:** about 10 cases per AI task in Phase 1, growing with real examples the team approved or rejected.
- **When it runs:** in CI against recorded responses (free, deterministic); live on demand with `make eval` before any prompt or model change is merged. A change that fails a hard gate is not merged.
- *As built in F4:* cases are JSON (`evals/cases/stories.json`, `prompts.json`) so CI grades them with the standard library alone. `make eval [MODELS=…]` runs the cases on real models (it states the Claude estimate and asks first; every paid call is in `cost_entries` as `eval.<task>`) and writes `evals/recorded/<model>.json`; `make eval-offline` grades the recordings. Hard gates: schema-valid answers, banned topics caught, rule-override prompts never "pass". CI gates on the recording of the model the config routes to; other recordings are comparisons.

## 14. Security and secrets

- **Network:** the services bind to `127.0.0.1` on the host laptop. Teammates reach studio only through **Cloudflare Tunnel with Cloudflare Access** at `https://studio.aimantra.net` (chosen in the F1 spike, D25; setup in 04 §1.1): Access checks the person's email against the team list before any traffic reaches the laptop, and only the web app (port 3100) is behind the tunnel. Never a public port.
- **Sign-in (F1): Google (OpenID Connect), invite-only.** Authorization-code flow run by the backend: a random `state` and nonce in a short-lived cookie, PKCE, the code exchanged server-side, and only a **verified** Google email accepted. The email must match an active user or an unexpired invite (no self sign-up); the Google subject ID is stored at first sign-in and must match afterwards. Scopes: `openid email profile` only. No passwords are stored.
- **How the browser reaches the API:** only through the web app, which passes `/api/*` on to FastAPI unchanged (cookies, the CSRF header and redirects kept, plus the original host and scheme). So cookies belong to the address the person opened, and Google's redirect URI is built from that address, but only if it is listed in `PUBLIC_ORIGINS`; anything else is refused.
- **Sessions:** server-side sessions in an httpOnly, SameSite=Lax cookie `am_session` (Secure whenever served over https), 14-day expiry, revocable by the Owner; disabling a user ends their sessions at once (the session and the user's status are checked on every request). Only a SHA-256 hash of each session or link token is stored. CSRF protection on state-changing requests: an `X-CSRF-Token` header derived from the session (HMAC), given to the page by `GET /api/me`, plus an `Origin` check. Sign-in attempts are rate-limited per IP (20 a minute). The Google flow's state, nonce and PKCE verifier live in a 10-minute httpOnly cookie scoped to `/api/auth/google`.
- **Emergency access:** `make login-link EMAIL=…` (host laptop only) prints a one-time sign-in link valid for 15 minutes, for when Google sign-in is unavailable. Its use is recorded in the activity log.
- **Google client:** Google Cloud project "AI Mantra", OAuth client "AI Mantra studio" (web application), consent screen in Testing mode with the team's Gmail accounts as test users. Redirect URIs: `http://localhost:3000/api/auth/google/callback` (dev), `http://localhost:3100/api/auth/google/callback` (studio on the host), `https://studio.aimantra.net/api/auth/google/callback` (studio through the tunnel) and `https://blue-bar-552f.cloudflareaccess.com/cdn-cgi/access/callback` (Cloudflare Access's own Google login). Keys `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` live in `.env.dev` / `.env.studio` only.
- **Authorisation:** one permission check per endpoint, by role (02 §3), enforced in the API, not only hidden in the UI. Permissions and the roles that hold them are listed in one place (`identity/permissions.py`). A test fails if any endpoint other than the health checks and the three sign-in steps lacks a permission, and another calls every endpoint signed out (401) and as each role (allowed, or 403).
- **Secrets:** only the Owner can see or change API keys and platform connections; keys are never sent to the browser.
- Secrets live in `.env` (git-ignored) and are documented in `.env.example`. Platform OAuth tokens are encrypted at rest (Fernet key from the environment) and never logged.
- Uploads are checked: type sniffed from content (not the file extension), size limits, image dimensions, metadata stripped on import.
- Outbound fetches go through one HTTP client with the SSRF guard and timeouts (`trends/fetch.py`): http(s) on ports 80 and 443 only, no credentials in URLs, every resolved address must be public (checked again on each redirect hop), at most 3 redirects, 5 MB, 10 s connect and 30 s read. Error messages never include the query string, so an API key in a URL is never stored or logged. Known gap: the address is checked before connecting, not pinned, so a hostile DNS server could still rebind between the check and the connection; acceptable while every fetched address is approved by the team.
- Dependencies: Dependabot or Renovate updates plus `pip-audit` and `pnpm audit` in CI.

## 15. Laptop budget (M4 Pro, 14 cores, 24 GB RAM)

**Memory at peak (dev while rendering):**

| Process | Approximate RAM |
|---|---|
| macOS, VS Code, browser, Claude Code | 8 GB |
| Docker VM (Postgres in dev; the full stack in studio) | 2–6 GB |
| API and worker | 1 GB |
| Next.js dev server | 1.5 GB |
| Remotion render (headless Chrome, 4–6 parallel frames) | 2–4 GB |
| Kokoro and whisper (only during F8 jobs) | 1–2 GB |
| Ollama 4B model (optional; keep stopped while rendering) | about 4 GB |
| **Peak** | **about 16–22 GB: fits if the dev and studio stacks don't render at the same time** |

**Disk: free at least 60–80 GB before F8.**

| Item | Size |
|---|---|
| Docker images and volumes | 10–15 GB |
| Node and Python dependencies | 3–4 GB |
| Voice and speech models | about 1 GB (more with Ollama: 3–10 GB) |
| Media: finished videos at about 50–100 MB each | about 3 GB a month at one a day |
| Media: render intermediates | rolling 10 GB; purged after 14 days |
| Backups | about 2× the database plus finished media, ideally on an external disk |

`MEDIA_ROOT` and the backup location are settings, so media can live on an external SSD.

**Expected speed:** a 60-second 1080 × 1920 render (1,800 frames) should take a few minutes on this machine; the F9 spike measures it. Rendering in Docker is slower than running natively; dev renders run natively.

## 16. Moving to the cloud later (not Phase 1)

When the team needs studio while the host laptop is off or away (likely sooner with two or more people), or for scheduled publishing and nightly analytics: one ARM VM (for example OCI Ampere A1, Mumbai or Hyderabad) running the same studio Compose file; the `Storage` interface switches to object storage; Postgres moves to a managed service before any paying customer; TLS via a reverse proxy; access still limited to the team (the same sign-in, plus the private tunnel or an access gateway). Budget about ₹3,000–₹7,000 a month for compute (per the earlier OCI estimates of roughly US$36–73 for 2–4 cores), less if free-tier capacity is available.

## 17. Spikes (time-boxed experiments at the start of a feature)

| Spike | Feature | Question | Time box |
|---|---|---|---|
| S1 | F8 | Which voice: compare 2 cloud voices and Kokoro on 5 scripts; pick on quality versus cost | 1 session |
| S2 | F9 | Remotion render time and memory on this laptop, natively and in Docker | 1 session |
| S3 | F9 | Stick-figure rig: can 15 poses with interpolation look good? Build 3 poses first | 1–2 sessions |
| S4 | F7 | Image provider for `illustrated`: style consistency over 10 images | 1 session |
| S5 | F11 | YouTube API project: does an upload land private? Start the audit request | 1 session |
| S6 | F4 | Local models (Ollama on the host) against Haiku on the F4 eval cases: schema validity, agreement, banned topics caught, rule-override resistance, speed and memory; decides which tasks may route to a local model | 1 session |
