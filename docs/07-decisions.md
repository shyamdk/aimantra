# 07 · Decision log

**AI Mantra · Version 5.2 · 14 December 2026**

Each entry: the decision, why, and what would make us revisit it. Add new entries at the bottom; don't edit old ones. Supersede them with a new entry instead.

| # | Date | Decision | Why | Revisit if |
|---|---|---|---|---|
| D1 | 2026-12-09 | Working name **AI Mantra**; code slug `aimantra`; display name from config | Final brand and domain not chosen; renaming must be cheap | A brand is chosen: change `APP_NAME` and the docs |
| D2 | 2026-12-09 | All money in **INR**, at a planning rate of ₹90 = US$1 for USD-priced vendors | Founder is India-based; one currency avoids confusion | International pricing is needed (Phase 5) |
| D3 | 2026-12-09 | **SaaS and paid promotion parked** until a channel has real viewers | Focus; the earlier plan was too broad for one person | Phase 5 and 6 gates in 06 |
| D4 | 2026-12-09 | Phase 1 = one founder, one channel, every step through to publishing on 3 platforms | Founder's direction; proves the full loop early | — |
| D5 | 2026-12-09 | Launch channel **"Wait, What?!"** (recommended; to be confirmed in F2) | Best fit for trend → research → script; suits the stick-figure style; evergreen | Founder prefers another; it's config only |
| D6 | 2026-12-09 | **No Redis or Celery** in Phase 1; job queue in Postgres (procrastinate) | One fewer service to run, monitor and back up; volume is tiny | Job volume or latency needs a dedicated broker |
| D7 | 2026-12-09 | **No MinIO** in Phase 1; local folder behind a `Storage` interface | Simplicity; S3 implementation added for the cloud move | Phase 3 (cloud) |
| D8 | 2026-12-09 | **Cloud LLM (Claude)** for research and scripts; Opus 5.5 for quality steps, Haiku 5.5 for bulk; Ollama optional | A local 4B model can't be trusted for sourced research; cloud cost is about ₹40–₹70 per video | Local models reach the quality bar in our evals at lower total cost |
| D9 | 2026-12-09 | **Remotion** for video composition (FFmpeg underneath) | Stick figures, animated captions and photo motion at good quality; same TypeScript as the web app; free for teams of up to 3 | Team grows past 3 (paid licence) or render cost/speed is unacceptable |
| D10 | 2026-12-09 | Stick figures **drawn by code** (SVG rig plus pose library), not generated images | Consistent character, free, re-renderable, controllable by the storyboard JSON | Founder wants a hand-drawn look that code can't match |
| D11 | 2026-12-09 | **Two approval gates**: script, then exact render | Catch problems before paying for voice and visuals; publish only what was seen | — |
| D12 | 2026-12-09 | **Manual export before API publishing**; YouTube then Meta | Start publishing sooner; YouTube API uploads may stay private until audit | — |
| D13 | 2026-12-09 | **Dev and studio** environments on the laptop; releases are tagged images installed into studio with backup, migration, smoke test and rollback | Feature-by-feature releases without risking real data | Phase 3 adds a cloud environment |
| D14 | 2026-12-09 | Images built for `linux/arm64` | The same images run on an ARM cloud VM later | A dependency lacks ARM support: use x86 for that service only |
| D15 | 2026-12-09 | Services bind to localhost; no login in Phase 1 | Single user on own laptop; a login comes with cloud hosting | Anything is exposed beyond the laptop |
| D16 | 2026-12-10 | **Supersedes D4.** Phase 1 = a small team (two or more people), one channel, every step. SaaS and paid promotion stay parked | Founder's direction: the channel is run by more than one person | — |
| D17 | 2026-12-10 | **Supersedes D15.** Sign-in, invites and three roles (Owner, Editor, Reviewer) arrive as **F1**, before any content features; every later feature number moved up by one | Several people use studio, so identity must exist before versions, approvals and costs record who did what | — |
| D18 | 2026-12-10 | Teammates reach studio on the host laptop through a **private tunnel** (Tailscale paid plan, or Cloudflare Tunnel with Access); services still bind to localhost; never a public port | No public exposure; no cloud server needed yet | The host laptop's availability blocks the team: move to the cloud (Phase 3) |
| D19 | 2026-12-10 | **Approval rule:** by default the approver must not be the author; the Owner can allow self-approval, which is logged | A second pair of eyes is the main quality and accuracy control | It slows the team more than it helps |
| D20 | 2026-12-10 | Renders run one at a time on the host; costs and actions are recorded per person | The laptop's memory is shared; per-person cost shows who is spending | Render waits become a bottleneck |
| D21 | 2026-12-10 | **Remotion licence:** free while the company has at most 3 people; budget a company licence from the 4th person | Licence terms count company headcount, not just Remotion users | Remotion's terms change (a v5.0 licence change has been announced) |
| D22 | 2026-12-14 | **Two ways to start a video:** trending suggestions, or a prompt typed by anyone on the team (with optional style, length, links and own images). Both go through the same research, safety checks and two approval gates; **Generate** runs research and the draft script automatically up to Script review. Built in F4 | The team wants to make videos on its own ideas, not only on what is trending; one shared path keeps quality and safety the same | Prompt-started videos regularly skip or weaken checks, or crowd out trend-led videos that perform better |
| D23 | 2026-12-14 | The GitHub repository is **public** for now | Owner's choice; also gives CI free native ARM runners | Anything sensitive needs to be in the repository (for example private business details), or the SaaS work starts: make it private |
| D24 | 2026-12-14 | **Sign in with Google** (OpenID Connect), invite-only, in F1; no passwords stored. Own Google Cloud project "AI Mantra"; emergency one-time sign-in link from the host laptop. Changes the sign-in part of D17 | Everyone on the team has a Google account; no password storage or reset flow to build and secure; same pattern as the owner's other projects | A teammate can't or won't use a Google account, or Google sign-in becomes unreliable: add email sign-in links or passkeys |
