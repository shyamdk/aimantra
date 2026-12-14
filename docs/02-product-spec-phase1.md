# 02 · Product spec: Phase 1

**AI Mantra · Version 5.2 · 14 December 2026**

## 1. Scope in one sentence

One small team (two or more people), one channel, every step: pick a trending topic **or type your own prompt**, research it, write it, make a good-looking video with a good voice (using the team's own images or a chosen style such as stick figures), have a second person approve it, and publish it to YouTube Shorts, Instagram Reels and Facebook Reels.

## 2. The journey

```
 Trend inbox ─┐
              ├─► Topic ──► Research pack ──► Script + storyboard ──► [Approve script]
 My prompt ───┘
                                                                               │
   ┌───────────────────────────────────────────────────────────────────────────┘
   ▼
 Visuals per scene ──► Voice + music ──► Render ──► Preview + checks ──► [Approve video]
 (my photos / stick figure /                                                   │
  illustrated / kinetic text)                                                  ▼
                                                     Publish: YouTube · Instagram · Facebook
                                                     (or download the export pack)
                                                                               │
                                                                               ▼
                                                                  Results + cost per video
```

A video starts in one of two ways, and both then follow exactly the same path:

- **From a trend:** pick a story from the trend inbox (optionally adding your own angle, for example "focus on the engineering").
- **From a prompt:** type what you want, for example *"60-second stick-figure explainer: why don't birds on power lines get shocked? Light, funny tone."* You can add links to sources and attach your own photos.

Either way, pressing **Generate** runs research and drafts the script automatically, and the video lands in **Script review**. A prompt never skips research, safety checks or approvals.

There are two approval gates, both mandatory:

1. **Script approval**: cheap to change, catches factual and tone problems before money is spent on voice and visuals.
2. **Video approval**: approves one exact render. Only an approved render can be published or exported for publishing.

## 3. Who uses it

A small team: two or more people working on one channel. Everyone shares the one channel; there are no workspaces or separate teams in Phase 1.

| Role | Can do |
|---|---|
| **Owner** | Everything: invite and remove people, assign roles, connect platform accounts, set API keys and the monthly budget cap, approve, publish |
| **Editor** | Pick topics, research, write and edit scripts, upload assets, generate voice and renders, submit for review, comment |
| **Reviewer** | Everything an Editor can do, plus approve or reject scripts and videos, and publish approved videos |

Each person has one role. With two people, a common setup is one Owner and one Reviewer, so each can approve the other's work.

**Approval rule:** by default, the person approving a script or video must not be the author of that version (for a video, the person who requested the render). The Owner can switch this off for days when only one person is working; every self-approval is then marked in the activity log.

**Working together**
- Every video has one assignee and a status on a shared board: Idea → Research → Script → Script review → Production → Video review → Ready → Published.
- Comments on a script version, on a single scene or on a render; resolving a comment is recorded.
- In-app notifications: assigned to you, waiting for your review, approved or rejected, publish failed.
- If two people edit the same script, both edits are kept as versions. The second save warns that it was based on an older version and shows the difference, so nothing is silently overwritten.
- Every version, approval, upload, paid call and publication records who did it; costs can be seen per person.

**Access:** studio runs on one host laptop. Teammates use it from their own computers in a browser at studio.aimantra.net, through Cloudflare Tunnel with Cloudflare Access (chosen in F1, D25), which lets in only the team's email addresses. It is never open to the public internet. The host laptop must be on and awake for others to use it; when that becomes a problem, studio moves to a cloud server (roadmap Phase 3).

## 4. Quality bar for the output

| Aspect | Requirement |
|---|---|
| Format | Vertical 9:16, 1080 × 1920, 30 fps, H.264 + AAC 48 kHz |
| Length | 30–90 seconds by default (configurable per channel) |
| Voice | Natural studio-quality voice; no robotic artefacts; correct pronunciation of names and terms (with a per-channel pronunciation list) |
| Audio mix | Voice loudness normalised to about −14 LUFS integrated, true peak ≤ −1 dBTP; music sits under the voice automatically (ducking) |
| Captions | Burned-in, word-timed captions with a highlight on the active word; kept inside platform safe zones (away from the bottom and right-edge controls) |
| Motion | Nothing static for more than about 3 seconds: photos pan and zoom, stick figures move, text animates |
| Hook | First 2 seconds carry the hook as both voice and on-screen text |
| End | Short end card with channel name; no hard sell |
| Disclosures | Flags AI-generated or altered realistic imagery so the person publishing can tick the platform's disclosure option |

## 5. Visual styles

The editor chooses a style **for the whole video, and can override it for any scene**.

| Style | What it looks like | Where visuals come from | Cost |
|---|---|---|---|
| `photo_story` | Real photos with slow pan and zoom, captions, lower-thirds | **Images the team uploads**, plus optionally licensed or public-domain images (for example NASA) with recorded source and licence | ₹0 |
| `stick_figure` | Clean animated stick-figure explainer: a character that points, shrugs, thinks, runs, reacts; simple props and diagrams | Drawn by code from a pose library: consistent, instantly re-renderable, no image generation needed | ₹0 |
| `illustrated` | AI-generated illustrations in a fixed channel art style, with motion | Image-generation API with a locked style prompt per channel | about ₹2–₹6 per image |
| `kinetic_text` | Bold animated typography over colour or texture | Code | ₹0 |

A video can mix styles: for example, the hook as `kinetic_text`, the explanation as `stick_figure`, and the real-world example as `photo_story` using the team's own photo.

## 6. Features

Each feature is released on its own (see 04). Sizes: **S** = 1–2 sessions, **M** = 3–5, **L** = 6+ (a session is roughly half a day of focused work with Claude Code).

### F0 · Foundation and release pipeline (M)
Repository, CI, local dev environment, local "studio" environment, release script, backups, health page.
**Done when:** `make dev` starts everything; `make test` passes in CI; `make release` produces a tagged release running in the studio environment; a backup and restore has been tested once.

### F1 · Team access: sign-in, roles and activity (M)
**Sign in with Google.** The Owner invites people by adding their Google email address and a role; only invited accounts can sign in, and no passwords are stored. Sessions expire and can be revoked. An emergency one-time sign-in link can be printed on the host laptop if Google sign-in is unavailable. Roles and the approval rule from §3. A People screen (Owner only). An activity log of who did what. Private access for teammates through Cloudflare Tunnel with Access (chosen in the F1 spike, D25).
**Done when:** every screen and API call except health checks requires sign-in; a Google account that wasn't invited is refused; each role can do exactly what §3 allows, tested for every endpoint; a teammate on another computer can reach studio over the private network and nobody else can; every action shows who did it.

### F2 · Channel profile (S)
One channel profile: name, niche, audience, tone, content pillars, banned topics, default visual style, voice, music mood, caption style, colours and fonts, pronunciation list, target length.
**Done when:** the profile can be edited in the UI; every later AI step reads its rules from here; nothing about the channel is hard-coded.

### F3 · Trend sources and ingestion (M)
Sources: RSS feeds you approve; Wikipedia most-viewed pages (official free API); optionally YouTube's "most popular" chart for the Science & Technology category (official API). Fetch on a schedule (every 1–3 hours while the laptop is on, plus "fetch now"), with timeouts, size limits and per-source error isolation. Group items about the same thing into **stories** without merging different stories.
**Done when:** a broken feed doesn't stop the others; every story keeps links to all its sources; duplicates are grouped and distinct stories stay separate (tested with fixtures).

### F4 · Topic inbox and custom prompts (L)
**Trending suggestions:** a ranked list of stories for the channel. Each score has parts (channel fit, momentum across sources, novelty, visual potential, source confidence) and a one-line reason. Actions: shortlist, reject, **pick for video** (with an optional angle note).

**Start from a prompt:** a "New video from a prompt" box on the same screen. Anyone on the team (Owner, Editor or Reviewer) types a prompt, and can optionally:
- set the style (photo story, stick figure, illustrated, kinetic text), length and tone, overriding the channel defaults for this video only;
- add links to use as starting sources for research;
- attach their own images, which go into the asset library with "my own photo" provenance (available once F7 ships; until then, prompts take text and links only).

The prompt is turned into a **topic brief** (title, angle, key questions to answer, style, length) that the user can edit before pressing **Generate**. The brief gets a channel-fit score with a reason, but it has no momentum or trend score, so it is shown separately from the trend ranking and marked "From a prompt".

**Generate**, from either a picked trend or a prompt, starts the chain: research pack (F5) → draft script and storyboard (F6) → **Script review**. It can be stopped at any step. Since F5, Generate puts the video at Research and starts research; until F6 ships, the chain stops when research is ready.

**Done when:**
- the ranking is visible and explained, the scoring weights live in config, rejected topics stay hidden, and nothing is ranked by outrage;
- a prompt creates a topic brief that can be edited;
- the prompt text, options and author are stored unchanged;
- the topic safety check and the channel's banned topics apply to prompts exactly as to trends: a blocked prompt can't proceed, and the reason is shown;
- prompt-started and trend-started videos are labelled on the board;
- the cost of turning a prompt into a brief is recorded.

### F5 · Research pack (M)
For a picked topic: read the source articles, search for corroboration, and produce a list of claims, each linked to sources with dates, flagged as *verified*, *single-source* or *disputed*. Safety pre-check of the topic.
**Done when:** every claim shows its sources; claims with one source are clearly flagged; paywalls and logins are never bypassed; an editor can delete or add claims.

### F6 · Script and storyboard (L)
From the research pack and the channel profile: hook, script, scenes (narration, on-screen text, visual style, visual description, suggested asset), title, description and hashtags **per platform**, plus disclosure flags. Every factual sentence links to a claim. Editors can edit anything, regenerate a single scene, or change a scene's style. Every edit creates a new version. Also introduces the shared **board**, the **assignee** on each video, **comments** and **notifications** (§3). **Script approval gate**, following the approval rule.
**Done when:** the script respects the length target; unsupported claims are flagged; versions are immutable and approval applies to exactly one version; an author can't approve their own version while the approval rule is on; a save based on an older version warns and shows the difference.

### F7 · Asset library and scene visuals (M)
Upload your own images (and short clips later) with source and licence fields (default "my own photo"). Tag them. Assign them to scenes, with AI suggestions ("this photo fits scene 3"). Crop and focus point for 9:16. Optional: generate `illustrated` images. Safety check on every image.
**Done when:** uploads are validated (type, size, dimensions); every asset has a provenance record; a scene can't use an asset with no licence record.

### F8 · Voice and audio (M)
Generate the voice-over with a cloud voice (ElevenLabs-class) or a local voice (Kokoro, free, for drafts). Word timings for captions. Pronunciation list applied. Music bed from your own licensed library, with ducking and loudness normalisation. Re-generate one scene's line without redoing the whole track.
**Done when:** loudness is within target; captions line up with words to within about 100 ms; every audio file records provider, voice and cost.

### F9 · Video render (L)
Render the storyboard to video: the four styles, animated captions, hook text, transitions, end card. Automatic checks after rendering: resolution, frame rate, duration, audio present and in range, no long silences or black frames, captions inside safe zones. Preview in the browser.
**Done when:** the same inputs give the same video; a failed render can be retried; checks are shown next to the preview.

### F10 · Video approval and export pack (S) · **first real milestone**
A Reviewer or the Owner approves one exact render, following the approval rule; comments can be left on the render. Produce an **export pack**: the MP4, a thumbnail or cover frame, and per-platform title, caption, hashtags and disclosure notes, ready to upload by hand. Edits after approval create a new render that needs fresh approval.
**Done when:** only approved renders can be exported; the export pack is complete.
**From here the team publishes by hand for 2–4 weeks while F11–F13 are built.**

### F11 · YouTube publishing (M)
The Owner connects a YouTube channel (official OAuth, least privilege); Reviewers and the Owner can then publish, upload an approved render with its title and description, track processing status, never double-upload. Note: until Google audits the API project, API uploads may be **locked to private**; the Owner then makes them public in YouTube Studio with one click. Apply for the audit early.
**Done when:** a retry after a network failure does not create a duplicate; tokens are encrypted; disconnect works.

### F12 · Instagram and Facebook publishing (M)
The Owner connects an Instagram professional account and a Facebook Page through one Meta developer app in development mode (your own accounts don't need App Review). Publish Reels to both from the same approved render with each platform's caption.
**Done when:** same guarantees as F11; per-platform status is visible.

### F13 · Results and cost dashboard (S)
For each published video: views, average view duration and retention where available, likes, shares, comments, followers gained, pulled daily from each platform's official API; plus the exact cost of that video (AI, voice, images). Monthly spend against a hard cap, with a breakdown per person.
**Done when:** a metric a platform doesn't provide shows as "not available", never zero; cost per published video is visible; the cap blocks new paid generation when reached.

**v1.0 = F0–F13 working end to end.**

## 7. Safety (applies across F4–F12)

- A topic, script, image or caption that fails a safety check cannot reach approval.
- Blocked in every case: sexual content, content involving minors in any sexual or exploitative context, hate or harassment, threats, doxxing, impersonating real people, and harmful misinformation.
- Allowed with care: science, criticism, satire, education.
- Extra review for: health claims, allegations about named people, breaking news.
- No voice cloning of real people. No copying of other creators' videos.

## 8. Not in Phase 1

More than one channel · languages other than English · TikTok, LinkedIn, X, Pinterest · scheduling while the laptop is asleep · workspaces or more than one team · billing · paid promotion · cloud hosting · AI video generation (diffusion) · automatic publishing without approval.
