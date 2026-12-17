# AI Mantra: document set

**Version 5.2 · 14 December 2026 · Status: working draft**

This set replaces every earlier "Aimantra" and "TrendForge" document: High-Level Spec v3, Detailed Technical Spec v4, Lean Canvas v2/v3 and Claude Code Execution Playbook v1. Those files are archived in `~/Downloads/AI Mantra/archive/` and are kept for reference only. Where an old document and this set disagree, this set wins.

## Documents

| # | Document | What it answers |
|---|---|---|
| 01 | [Business plan](01-business-plan.md) | Why build this, for whom, how it makes money, what is parked |
| 02 | [Product spec: Phase 1](02-product-spec-phase1.md) | What the first version does, feature by feature, with acceptance criteria |
| 03 | [Technical spec](03-technical-spec.md) | Architecture, stack, data model, AI and media pipeline, costs, laptop budget |
| 04 | [DevOps and release process](04-devops-and-release.md) | Repository, CI, environments, feature-by-feature releases, backups |
| 05 | [Build playbook](05-build-playbook.md) | The order of work and the prompt for each feature, for Claude Code |
| 06 | [Roadmap](06-roadmap.md) | Phase 2 onward, including parked work (SaaS, paid promotion) |
| 07 | [Decision log](07-decisions.md) | Every significant decision, why it was made, and what would reverse it |
| — | [User guide](user-guide.md) | For the team: how to make a video in studio, step by step, with screenshots |

## Conventions used in every document

| Convention | Rule |
|---|---|
| Name | **AI Mantra** is the working name. The final brand and domain are not chosen yet. In code the slug is `aimantra`, and the display name comes from one config value (`APP_NAME`), so a rename is a config change, not a refactor. |
| Currency | All money is in **Indian rupees (₹ / INR)**. Vendor prices quoted in US dollars are converted at a **planning rate of ₹90 = US$1** and shown as rupees. Recheck vendor prices before committing spend. |
| "Theme" / "channel" | A **channel** is one niche brand (for example "Wait, What?!"), with its own editorial rules and look. A **topic** is a single story or idea, either picked from trending items or started from a prompt typed by the team. A **platform** is where a video is published (YouTube, Instagram, Facebook). |
| Phases | Phase 1 = one small team (two or more people), one channel, every step from trend to published video. Later phases are in the roadmap. |
| People | **Owner**, **Editor** and **Reviewer** are the three roles (see 02 §3). "The team" means everyone signed in to the one studio. |
| Feature IDs | Features are numbered `F0`, `F1`, …; each ships as its own release (see 04). |
| Estimates | Timings and costs are planning estimates, not commitments. |

## Glossary

- **Story**: a cluster of raw items (articles, feed entries) that describe the same event or idea.
- **Research pack**: the evidence for a story: claims, each linked to one or more sources.
- **Content version**: an immutable snapshot of a script plus storyboard. Any edit creates a new version.
- **Storyboard**: the scene list: narration, on-screen text, visual style and assets for each scene.
- **Visual style**: how a scene looks: `photo_story`, `stick_figure`, `illustrated`, `kinetic_text`.
- **Render**: one rendered video file produced from one content version plus its assets and voice track.
- **Publication**: one attempt to place one approved render on one platform.
- **Studio environment**: the stable install on the host laptop that holds real channel data and that the whole team uses (as opposed to each developer's dev environment).
- **Host laptop**: the machine that runs studio; teammates reach it over a private network.
- **Approval rule**: by default, whoever approves a script or video must not be the author of that version.
