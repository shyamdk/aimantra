# Changelog

All notable changes to AI Mantra. Versions follow `0.<feature>.<patch>` until v1.0 (docs/04 §4).

## [Unreleased]

## [0.11.1] - 2026-12-17

### Added
- A user guide for the team (docs/user-guide.md): how to make a video in studio, step by step, with a
  screenshot of every step and a table of common problems and what to do. `make guide` retakes every
  screenshot by clicking through a demo video in a throwaway copy of studio with fake AI (₹0, no dev or
  studio data touched), and stops if a screen the guide describes has changed (D36).

### Fixed
- Topics: clicking the list that's already open, for example "From a prompt" right after making a brief,
  no longer leaves it stuck on "Loading…".
- A video's next-step line now updates as soon as something changes on the page (approving, choosing a
  picture, starting the voice-over), instead of only after a reload.
- The Voice tab now checks the voice-over's length against the script's own target, as the video check
  does, not the channel's default.

## [0.11.0] - 2026-12-16

### Added
- F9 video render: a Video tab on each video. Once the script is approved, every picture scene has its
  picture and the voice-over is ready, anyone on the team can render the 1080 × 1920 video: stick-figure
  scenes (15 poses, 7 faces, 50 props, 10 backgrounds), the chosen pictures with their framing and motion,
  animated text (burst, big number, list, quote, versus), captions in the channel's style timed to the
  voice, the hook, a progress bar, the watermark and an end card (D35). Renders take about 15 seconds a
  minute of video on the studio Mac and run one at a time; the board shows the queue. Each render is
  checked for size, frame rate, length, format, sound, loudness, silences, black frames, file size and
  text inside the apps' safe area, with a reason for every failure shown next to the video. Rendering the
  same inputs again reuses the finished video; a failed render leaves nothing behind and can be retried.
  The video stays in Production: approving it comes with F10.

### Fixed
- The release message now gives studio's sign-in address as http://localhost:3100 (127.0.0.1 is refused
  by sign-in). CI stops a stuck FFmpeg install after 10 minutes instead of hanging.

## [0.10.0] - 2026-12-16

### Added
- Make picture (F7, D34): an illustrated scene can be drawn by a free picture model, FLUX.2 [klein] 4B, running
  on the studio Mac itself (`make image-models` once, then `make image-server`). Each picture takes about
  30 seconds, goes into the library as AI-generated with its provenance filled in, gets the normal safety
  check, and is used only when someone presses "Use this". "Make another" tries again with a new seed. The
  safety check's description of what was drawn is shown under each picture, because the model can draw the
  usual look of a thing (a black-and-white panda for a white one). Switched off until an Owner turns on
  `picture_generation` in Settings → Feature flags. Photo scenes still need real photos.

## [0.9.2] - 2026-12-16

### Changed
- Scripts are written and measured at 2.0 words a second (about 120 words for a minute), the pace of the
  default voice, so a 60-second script now makes a voice-over of about 60 seconds instead of about 79
  (D33). Scripts drafted earlier show a "too long" warning until shortened.
- The AI draft now spells out anything unusual in each scene's picture description ("completely white
  fur, no black patches" rather than "a white panda"), because people searching and image models both
  fall back on the usual look (`script_draft/v2`).

## [0.9.1] - 2026-12-15

### Changed
- The board shows how each video moves on: every card has a line saying what studio is doing ("Researching…",
  "Queued for research (2nd in line)", "Making the voice-over…") or whose move it is ("Your turn: read
  script v1…", "Waiting for Rae to approve it", "Nobody else can approve it…"), worked out for the person
  looking. The board refreshes itself while studio is working, and each video page shows its steps
  (Research → Script → Review → Pictures and voice → Video → Publish) with the next move.

## [0.9.0] - 2026-12-15

### Added
- F8 voice and audio: a Voice tab on each video. Once the script is approved, make the voice-over with the
  channel's voice (free local Kokoro voice by default, or ElevenLabs when a key is set). Each scene is spoken
  separately with the pronunciation list applied, every word is timed for the captions, and the track is
  evened out to −14 LUFS. Listen with a caption preview, redo one scene without redoing the rest, and lay a
  music bed under it that dips while someone speaks.
- Music in the asset library: upload MP3, WAV, M4A, FLAC or OGG with where it came from; an Owner or Reviewer
  listens and clears it before it's used.
- Settings → Channel: pick the voice from the installed voices.
- `make voice-models` downloads the free voice (about 330 MB, once; `STUDIO=1` for studio).

### Changed
- The API and worker image now includes FFmpeg.

## [0.8.0] - 2026-12-15

### Added
- F7 asset library: upload your own, licensed or public-domain pictures on the Assets page with where they came
  from. Each one is checked (type, size, dimensions), stripped of location and camera details, safety-screened
  and described by AI so it can be found by searching. A picture with incomplete source details, or one the
  check hasn't passed, can't be used; an Owner or Reviewer can allow one the check flagged.
- Pictures tab on a video: once the script is approved, pick a picture for each photo scene, set the point that
  must stay in the 9:16 frame and the zoom, or ask the AI which pictures fit (with reasons).
- New video from a prompt can now attach up to 6 of your own pictures.

## [0.7.0] - 2026-12-15

### Added
- F6 scripts and storyboards: when research finishes, Claude Opus 5.5 writes the first script by itself, scene by
  scene, citing the research claims. The Script tab shows each scene's narration, on-screen text and visual,
  with flags for length, single-source or disputed claims, sentences with no claim and safety; anyone can edit,
  rewrite one scene with AI, compare versions and comment. Nothing is overwritten: every change is a new version.
- Script review: an Owner or Reviewer approves the exact version or sends it back; while the approval rule is
  on, nobody approves their own script (or an AI draft they asked for).
- Videos is now a board by stage with an assignee on each video and an "Only mine" filter; a bell shows
  notifications for reviews, decisions, comments and assignments.
- Script evals (`make eval-scripts`).

## [0.6.0] - 2026-12-14

### Added
- F5 research pack: Generate now moves a video to Research and starts research by itself. It reads the source
  articles (robots.txt respected; paywalls and logins recorded, never bypassed), searches the web with Claude Opus
  5.5 for corroboration, and lists claims, each with its sources, dates and quotes. Claims are verified only with
  two different publishers; single-source and disputed claims are flagged. The research text is safety-checked.
- Video page (open a video from Videos): the research with its claims, sources, unread articles and why, open
  questions and cost; it updates while research runs. Anyone on the team can stop or rerun research and add,
  edit or remove claims; every change is logged.
- Research evals (`make eval-research`) and web-search costs in the cost ledger.

## [0.5.1] - 2026-12-14

### Fixed
- The worker crashed when a job saved a story ("could not find table 'topic_prompts'"), so in studio the
  15-minute topic scoring and trend fetches that create stories failed after v0.5.0. The worker now loads every
  table at start.

## [0.5.0] - 2026-12-14

### Added
- F4 topic inbox: trend stories are scored for the channel every 15 minutes (fit, momentum, novelty, visual,
  source confidence, each shown with a one-line reason) and ranked; weights live in `config/scoring/v<N>.yaml`
  and a new version re-ranks without new AI calls. Shortlist, reject, pick with an angle note, edit the brief and
  Generate. Banned-topic stories are kept out of the ranking; outrage never ranks a story higher.
- Near-duplicate headlines from different outlets are confirmed by a "same story?" AI check and merged.
- New video from a prompt: anyone on the team types an idea (with optional style, length, tone and links); it is
  stored exactly as typed, screened for safety, and turned into an editable brief shown under "From a prompt".
- Safety screen for topics: fixed rules plus an AI classifier with the channel's banned topics; a block stops the
  topic with its reason, and a failed check means "review", never "pass".
- Generate puts the topic on Videos as an idea, labelled "From a trend" or "From a prompt".
- Cost ledger: every AI call is recorded in ₹ with who caused it; the cost of each score and prompt is shown.
  Monthly AI cap (default ₹2,000) in Settings → Team, with this month's spend; paid calls stop at the cap.
- Optional local models through Ollama for any task except the safety screen, with fallback to Claude.
- First eval cases (11 stories, 11 prompts) and the eval runner (`make eval`, `make eval-offline`).

## [0.4.0] - 2026-12-14

### Added
- F3 trend sources and ingestion: 15 approved sources seeded (RSS feeds, Wikipedia most viewed, and the YouTube
  Science & Technology chart, off until `YOUTUBE_API_KEY` is set). Fetched every 1–3 hours by the worker, plus
  "Fetch now"; each source is isolated, so a broken, slow or blocked feed only marks its own error.
- Settings → Sources: status, last error, item counts; the Owner adds, edits, turns off and deletes sources.
- Topics lists stories (items grouped conservatively) with links to every source; ranking arrives in F4.
- All outbound fetches go through one client with an SSRF guard, redirect, size, timeout and retry limits.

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
