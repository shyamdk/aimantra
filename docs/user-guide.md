# AI Mantra: user guide

How to make a video in studio, step by step: from an idea to a finished video that has passed its checks.
It takes about 15 minutes the first time, and most of that is waiting while studio researches, writes
and renders.

The pictures in this guide come from a demo run with made-up people (Asha the Owner, Ben the Editor and
Chitra the Reviewer) and a demo video about the Moon. Your screens show your own team and videos, but
the buttons and messages are the same.

> **Last checked against:** v0.11.0 (video render, F9). Publishing (F11) and video approval (F10) aren't
> built yet; this guide grows with each new feature.

## Before you start

- **Open studio:**
  - teammates: <https://studio.aimantra.net>;
  - on the studio Mac itself: <http://localhost:3100>.
- **Sign in** with the Google account the Owner invited. If you have no invite, ask the Owner.
- **Know your role.** It decides what you can do:

  | Role | Can do |
  |---|---|
  | **Owner** | Everything, including inviting people and changing settings |
  | **Editor** | Start videos, edit scripts, choose pictures, make the voice-over and render |
  | **Reviewer** | Read and approve (or send back) scripts; render videos |

- **A video always needs two people.** Whoever writes a script can't approve it; someone else on the
  team must. So for this walkthrough you need a teammate, or a second account.

## At a glance

| # | Step | Who | Where | Wait |
|---|---|---|---|---|
| 1 | Sign in | Everyone | Sign-in page | — |
| 2 | Start a video from an idea | Editor | Topics | a few seconds |
| 3 | Check the research | Editor | Video → Research | a few minutes (automatic) |
| 4 | Read and edit the script | Editor | Video → Script | about a minute (automatic) |
| 5 | Approve the script | Someone else | Video → Script | — |
| 6 | Choose or make pictures | Editor | Video → Pictures | up to 30 s a picture |
| 7 | Make the voice-over | Editor | Video → Voice | about 10 s a minute of video |
| 8 | Render the video | Anyone | Video → Video | about 15 s a minute of video |

**Tip:** every video page shows a coloured line under the steps that says what happens next and whose turn
it is. When in doubt, read that line.

---

## 1. Sign in

1. Open studio and click **Continue with Google**.
2. Choose the Google account you were invited with.

![The sign-in page](guide/01-sign-in.png)

You land on the **Studio** home page. The menu on the left takes you everywhere. The dot at the top right
shows whether studio is healthy: green means **All systems ready**.

![Studio home page after signing in](guide/02-home.png)

## 2. Start a video

Open **Topics** in the menu. There are two ways to start a video:

- **From a trend.** Studio checks news sources every few hours and ranks the stories that fit the
  channel under **Trending**. Press **Generate** on one.
- **From your own idea**, as below.

![The Topics page with trending stories](guide/03-topics.png)

**From your own idea:**

1. Click **New video from a prompt**.
2. Type your idea in **Your idea**, as a question or a sentence.
3. Optional:
   - **Style** and **Length (seconds)**: leave them on the defaults unless you have a reason.
   - **Links to start research from**: up to 5 articles you trust.
   - **Your own pictures**: up to 6 photos. They go into the asset library, and you can use them in the
     video later.
4. Click **Make a brief**.

![The prompt form, filled in, with one photo attached](guide/04-new-video-from-a-prompt.png)

Studio checks the idea against the channel's banned topics and writes a short **brief**: an angle and
three key questions. It appears under **From a prompt**.

5. Read the brief. Click **Edit brief** if you want to change the angle.
6. Click **Generate**.

![The brief, ready to generate](guide/05-brief-ready.png)

The video now appears on the **Videos** board. Each column is a stage. Each card shows, in a grey or
green box, what happens next.

![The Videos board with the new video waiting for review](guide/06-board.png)

## 3. Check the research

Generate does the research and writes the first script **by itself**. This takes a few minutes; the
line at the top of the video page shows what it's doing. Click
the video's card to open it, then the **Research** tab.

![The research: a summary, then each claim with its sources](guide/07-research.png)

- Every fact the video may use is a **claim** with its sources.
  - **Verified** means two independent sources agree.
  - **Single source** and **Disputed** need care.
- Click **Edit** to fix a claim or add a source, and **Remove** to drop one.
- Click **Research again** if the research missed the point.

## 4. Read and edit the script

Open the **Script** tab. The script is split into **scenes**. Each scene has:
- the **narration** (what the voice says);
- its **style** (stick figure, photo, illustration or animated text);
- the **claims** it rests on.

![The script with its first scene](guide/08-script.png)

- To change a scene, edit it, then click **Save as vN** at the bottom. Every save makes a new version and
  sends it for review again; old versions are kept. **Undo my changes** throws away unsaved edits.
- To ask the AI to redo one scene, type what to change in **Ask the AI to rewrite this scene** and click
  **Rewrite scene N**.
- **Warnings** in yellow are worth a look, but they don't block you. Examples: a scene that relies on a
  single-source claim, or a script longer than its target.

When the script is ready, it waits for someone else to approve it. The line at the top says who can.

## 5. Approve the script (someone else)

The **Reviewer** (or the Owner) opens the same video and the **Script** tab.

1. Read the script.
2. Approve it or send it back:
   - **Approve vN** if it's good.
   - **Send back** if it needs changes. Write what to change in **Notes for the writer** first; the note
     is required.

![The reviewer's view, with Approve and Send back](guide/09-approve.png)

Once the script is approved, it can't change. Pictures, voice and video are all made from this exact
version.

## 6. Choose the pictures

Open the **Pictures** tab. Only scenes that need a picture are listed; stick-figure and text scenes are
drawn by studio. The line at the top says how many still need one.

![The Pictures tab: two scenes need a picture](guide/10-pictures.png)

**For a photo scene:**
1. Click **Choose from the library**.
2. Click a picture. Photos you attached to your idea are marked **From the prompt**.
3. Click the picture to set the point that must stay in frame, set the zoom, then click **Save framing**.

![Choosing a picture from the library](guide/11-choose-a-picture.png)

**For an illustrated scene:**
1. Click **Make picture**. Studio draws one in about 30 seconds.
2. If it fits, click **Use this**. If not, click **Make another**.
   - Check that the picture really shows what the scene says. The model sometimes draws the usual look
     of a thing instead of the one in the script.

![A picture made for an illustrated scene and in use](guide/12-make-a-picture.png)

You can also upload pictures on the **Assets** page. Every picture is checked automatically before it can
be used.

## 7. Make the voice-over

1. Open the **Voice** tab.
2. Optional: choose **Music**. Music must first be uploaded on the **Assets** page, and cleared by an
   Owner or Reviewer.
3. Click **Make the voice-over**.

The voice-over takes a few seconds. Then you can:
- listen to the whole voice-over, or one scene with **Play**;
- re-take one scene with **Redo**;
- re-make the whole voice-over with **Make it again**.

![The finished voice-over, scene by scene](guide/13-voice.png)

The voice is set for the whole channel in **Settings → Channel**. The default voice is free.

## 8. Render the video

When pictures and voice are done, the line at the top says **Next: render the video**.

1. Open the **Video** tab.
2. Click **Render the video**.

Rendering runs on the studio Mac, one video at a time. If someone else's video is rendering, yours waits
in line, and the line at the top shows its place.

![Rendering in progress](guide/14-rendering.png)

When it's done, the video plays on the left, with its **quality checks** on the right: size, length,
sound, loudness, and text inside the area the apps don't cover. Each failed check says why, and what to
expect instead.

![The rendered video with every check passed](guide/15-video.png)

Back on the board, the card now says **The video is rendered and passed its checks. Video review comes
next.** The video stays in **Production** until video approval arrives (F10).

![The board after rendering](guide/16-board-done.png)

---

## If something goes wrong

| What you see | What to do |
|---|---|
| **"This Google account hasn't been invited"** when signing in | Ask the Owner to invite the exact email address you signed in with. |
| **"Open studio at its usual address and sign in from there"** | Use <https://studio.aimantra.net> (teammates) or <http://localhost:3100> (on the studio Mac). |
| **"This sign-in link has expired or was already used"** | Ask the Owner for a new link (it works once, for 15 minutes). |
| The coloured line says **"Nobody else can approve it"** | Invite a Reviewer, or an Owner can turn off the approval rule in **Settings → Team**. |
| **"The safety check blocked…"** | Read the reason. Change the script or idea so it no longer touches a banned topic. |
| No **Make picture** button | An Owner turns on **picture generation** in **Settings → Feature flags**. |
| **"The picture service isn't running"** | On the studio Mac, run `make image-server` (the first time, `make image-models`). |
| **"The voice-over is 50 s for a 40 s target"** (or similar) | The video will fail its length check. Shorten or lengthen the script, get it approved, and make the voice-over again. |
| **"The renderer isn't running"** | On the studio Mac, run `make studio-up`. |
| **"The video failed its checks (…)"** | Open the **Video** tab: each failed check says what was expected. Fix the cause, then click **Render again**. |
| Something else, or a step seems stuck | Note the video's title and what the line at the top says, and tell the Owner. The **Activity** page shows who did what and when. |

---

## Keeping this guide up to date (for the people building studio)

The screenshots are taken by a script, not by hand, so this guide stays true as studio changes.

- **To retake every screenshot,** run `make guide` (about 3 minutes). Then review the changed pictures
  with `git diff` and commit them.
  - It starts its own copy of studio on ports 3300, 8300 and 3301, with a throwaway database and fake AI
    (`apps/api/tests/guide_server.py`). It costs ₹0 and never touches dev or studio data.
  - A hidden browser (`apps/web/guide/walkthrough.mjs`) then clicks through every step above and saves
    the pictures in `docs/guide/`.
- **If a button or message this guide relies on changes,** `make guide` stops at that step and names it.
  Update the walkthrough and this page together.
- **Every new feature adds its own section here,** with screenshots, before it's released. This is part
  of the definition of done (docs/04 §9).
- To watch the browser while it runs, use `GUIDE_HEADED=1 make guide`.
- To try the walkthrough by hand, use `scripts/guide.sh serve`. The sign-in links are written to
  `var/guide/links.json`.
