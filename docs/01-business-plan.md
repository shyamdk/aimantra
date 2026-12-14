# 01 · Business plan

**AI Mantra · Version 5.2 · 14 December 2026**

## 1. In one paragraph

AI Mantra is a content studio run by a small team (two or more people) with AI. It finds what is trending in a niche, researches it properly, turns it into a short, good-looking video with a real voice, and publishes it to YouTube, Instagram and Facebook after a second person on the team approves it. The team uses it first to run its own channel. If the channel finds an audience and the tool clearly saves time, the same tool can later be sold to other creators and small agencies.

## 2. What changed from the earlier documents

| Earlier plan | Now |
|---|---|
| Three channels, 44 tasks, SaaS and paid ads in the same plan | **One channel, a small team (2+ people), every step.** SaaS and paid promotion are parked until the channel has real viewers. |
| "TrendForge" and "Aimantra" used interchangeably | **AI Mantra** (working name). |
| Prices mixed ₹ and US$ | **All INR.** |
| Local 4B model for research and scripts | Cloud model for research and scripts (quality); local models optional. |
| FFmpeg filters for video | A proper motion-graphics renderer (Remotion) for captions, stick figures and photo motion; FFmpeg underneath. |
| Build the whole publishing stack, then use it | **Publish by hand first**, then automate YouTube, then Meta. |
| One user, no login | **Team of two or more** with sign-in, roles (Owner, Editor, Reviewer), a shared board, comments and a second-person approval rule |
| Monthly pilot budget ₹14,000–₹40,000 | **₹5,000–₹11,500** for Phase 1 at one video a day (see technical spec §10). |

## 3. The two engines and their order

| Engine | What it earns | Status |
|---|---|---|
| **A. Owned media** (your channels) | Platform payouts, sponsorships, affiliate links, later memberships and digital products | **Phase 1.** Proves the tool and builds an audience. Revenue is upside, not the plan. |
| **B. Software for others** (SaaS) | Subscriptions plus usage credits for expensive generation | **Parked.** Start only after the channel shows traction and you have found 5 people willing to pay for a pilot. |
| **C. Promote & Grow** (paid ads on customer accounts) | Premium tier or add-on fee | **Parked.** Only after B exists. |

Long term, B is the more reliable business. A is the proving ground and the shop window.

## 4. Lean canvas (Phase 1 view)

| Block | Working hypothesis |
|---|---|
| **Problem** | Making one good, accurate short video takes hours: finding a topic, checking facts, writing, recording voice, finding visuals, editing and uploading to three platforms one by one. |
| **Customer (now)** | The founding team (two or more people), running one niche channel. |
| **Customer (later)** | Creator-led studios and small agencies running 3–20 channels, publishing 20–40 short videos a month, juggling several tools. A hypothesis to test, not a fact. |
| **Value proposition** | "From a trending idea to a researched, good-looking, approved video on every platform in under an hour of your time." |
| **Solution** | Trend inbox → research pack → script and storyboard → your images or a chosen style (photo story, stick figure, illustration) → studio-quality voice and captions → one approval → publish to YouTube, Instagram and Facebook → see what worked. |
| **Channels to reach people** | The team's own channel; later, tutorials and case studies showing how it was made. |
| **Revenue** | Phase 1: none expected. Later: platform payouts, sponsorships, affiliates; then SaaS. |
| **Costs** | AI and voice usage (about ₹50–₹150 per video), voice subscription, private network access for the team, domain, team time. Rendering runs on the laptop at no extra cost. |
| **Key metrics** | Team minutes per published video (everyone combined), cost per published video, 3-second hold and average view duration, shares per 1,000 views, follower gain per video. |
| **Unfair advantage** | None yet. What could become one: performance data from real channels, editorial playbooks, a research and provenance workflow, and a library of reusable visual styles. Models and integrations are not a moat. |

## 5. Phase 1 channel

**Recommended launch channel: "Wait, What?!"** (science, space, robotics, inventions, surprising facts).

Why this one first: it fits the trend → research → script pipeline almost exactly; facts can be checked; the stick-figure explainer style suits it; and evergreen explainers keep getting views. "Everyday LOL" (comedy) is the hardest genre for AI to write well and doesn't come from news feeds; keep it as the second experiment. "The Daily Brief" (news) stays deferred because of its accuracy risk and how quickly news goes stale.

The channel is a configuration, not code, so this choice can change in F2 without rework.

## 6. Risks that matter now

| Risk | Why it matters | What we do |
|---|---|---|
| **Platforms penalise mass-produced AI content** | YouTube's monetisation rules target repetitive, low-effort, "inauthentic" content; thresholds for new creators are rising (scheduled 1 Feb 2027). | Every video is approved by a human, original in script and visuals, with recurring formats and a clear point of view. Quality over volume: 1 video a day at most in Phase 1. Recheck the policy before relying on payouts. |
| **Content doesn't find an audience** | Then engine A fails and engine B has no proof. | A 6–8 week pilot with clear metrics (§8); change format before adding more channels. |
| **Accuracy errors** | One false claim can damage a science channel. | Research packs with sources for every claim; a human approves every script and every final video. |
| **Rights and licensing** | Using images or music you don't own risks takedowns. | Every asset carries a licence and source record; the team's own photos are marked as such; no copied viral clips. |
| **Unclear ownership in the team** | Work stalls or two people redo the same thing. | Every video has one assignee and a status on a shared board; a second person approves; the Owner settles disputes. |
| **Scope creep** | The earlier plan had 44 tasks. | Phase 1 is fixed at the features in 02; anything else goes to the roadmap. |
| **Platform API access** | YouTube may keep API uploads private until an audit passes; Meta needs an app and professional accounts. | Manual export works from day one (F10); API publishing is added after. |

## 7. Budget (Phase 1)

| Item | Monthly (₹) | Notes |
|---|---|---|
| Claude API (research, scripts, scoring) | 1,000–3,000 | About ₹35 per video plus scoring; see technical spec §10 |
| Voice (ElevenLabs-class subscription) | about 2,000 | Enough for roughly 80 one-minute videos |
| AI images (only for the `illustrated` style) | 0–1,500 | Stick figure and photo-story styles cost nothing to generate |
| Music | 0–1,000 | Own or licensed library |
| Private team access | 0 | Cloudflare Tunnel + Access (chosen in F1, D25): free for up to 50 users. Tailscale's free plan is for non-commercial use only, so it would have needed its paid plan. |
| Domain, email, misc. | 200–500 | |
| **Total** | **about 5,000–11,500** | Hard monthly cap set in the app (F13) |

## 8. Phase 1 success measures (pilot, 6–8 weeks after first publish)

| Measure | Target to continue |
|---|---|
| Team time per published video (everyone combined, including review) | under 60 minutes |
| Cost per published video | under ₹150 |
| Videos published | at least 30 |
| Average view duration | improving week on week |
| Shares per 1,000 views; follower gain per video | at least one recurring format clearly outperforms the others |
| Factual corrections needed after publishing | zero serious ones |

**Stop or change course if:** after 30 videos no format gains traction, or making a video still takes more than 2 hours of combined team time.

## 9. Parked, not forgotten

These stay in the roadmap (06) and are not built in Phase 1: multiple channels, multiple languages, users and workspaces, billing and plans, paid promotion (Meta Marketing API and others), TikTok, LinkedIn, X, Pinterest, and cloud hosting.

The earlier SaaS price hypotheses are kept for later testing, in rupees: Starter ₹999, Creator Pro ₹2,499, Studio ₹5,999, Agency ₹14,999 a month. International pricing is decided when there are international prospects.
