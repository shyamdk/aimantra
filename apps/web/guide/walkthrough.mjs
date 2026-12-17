// The user guide's walkthrough (make guide → scripts/guide.sh starts the app in guide mode first).
//
// A hidden browser takes one demo video from an idea to a rendered video, as the three demo people
// (Owner, Editor, Reviewer), and saves a screenshot at each step into docs/guide/. Each `step` names the
// screenshot the guide shows; if a button or message the guide describes is gone, the run stops there
// with the step's name, so the guide can't quietly go out of date.
//
// Env: GUIDE_LINKS (JSON {owner, editor, reviewer} one-time sign-in links), GUIDE_WEB_URL, GUIDE_OUT,
// GUIDE_PHOTO (a picture to attach), GUIDE_HEADED=1 to watch it.
import { mkdirSync } from "node:fs";
import { chromium } from "playwright";

const WEB = process.env.GUIDE_WEB_URL ?? "http://localhost:3300";
const OUT = process.env.GUIDE_OUT ?? "../../docs/guide";
const LINKS = JSON.parse(process.env.GUIDE_LINKS ?? "{}");
const PHOTO = process.env.GUIDE_PHOTO;
const IDEA = "Why does the Moon look bigger near the horizon?";
const SLOW = 90_000; // background jobs (research, voice, render) finish within this

// the Next.js dev-mode badge isn't part of the app
const HIDE_DEV = "nextjs-portal { display: none !important; }";

mkdirSync(OUT, { recursive: true });
const browser = await chromium.launch({ headless: !process.env.GUIDE_HEADED });
let current = "start";
const pages = []; // every signed-in page, for the failure screenshot

/** Sign one demo person in with their one-time link; returns their page. */
async function signIn(role) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 860 }, locale: "en-GB" });
  ctx.setDefaultTimeout(20_000);
  const page = await ctx.newPage();
  page.on("load", () => page.addStyleTag({ content: HIDE_DEV }).catch(() => {}));
  pages.push(page);
  await page.goto(LINKS[role]);
  await page.waitForURL(`${WEB}/`);
  return page;
}

/** The board is wide: show all its columns. */
async function boardShot(page, name) {
  await page.setViewportSize({ width: 2240, height: 620 });
  await shot(page, name);
  await page.setViewportSize({ width: 1280, height: 860 });
}

/** Save a screenshot of the page (or of one part of it) as docs/guide/<name>.png. */
async function shot(page, name, target) {
  await page.addStyleTag({ content: HIDE_DEV });
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.waitForTimeout(400); // let fades and focus rings settle
  const path = `${OUT}/${name}.png`;
  if (target) await target.screenshot({ path });
  else await page.screenshot({ path });
  console.log(`  ✓ ${name}`);
}

async function step(name, fn) {
  current = name;
  await fn();
}

/** One scene's card on the Pictures tab. */
function sceneCard(page, title) {
  return page.locator("li").filter({ has: page.getByText(title, { exact: true }) }).first();
}

/** Open a tab on the video page. */
async function tab(page, name) {
  await page.getByRole("tab", { name, exact: true }).click();
}

try {
  // ---------------------------------------------------------------- 1. signing in
  await step("01-sign-in", async () => {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 860 } });
    const page = await ctx.newPage();
    await page.goto(`${WEB}/signin`);
    await page.getByText("Sign in with the Google account you were invited with.").waitFor();
    await shot(page, "01-sign-in");
    await ctx.close();
  });

  const editor = await signIn("editor");
  await step("02-home", async () => {
    await editor.getByRole("heading", { name: "Studio" }).waitFor();
    await shot(editor, "02-home");
  });

  // ---------------------------------------------------------------- 2. a topic
  await step("03-topics", async () => {
    await editor.getByRole("link", { name: "Topics" }).first().click();
    await editor.getByRole("heading", { name: "Topics" }).waitFor();
    await editor.getByText("Not scored yet").first().waitFor({ state: "detached", timeout: SLOW }).catch(() => {});
    await shot(editor, "03-topics");
  });

  await step("04-new-video-from-a-prompt", async () => {
    await editor.getByText("New video from a prompt").click();
    await editor.getByLabel("Your idea").fill(IDEA);
    await editor.getByLabel("Length (seconds)").fill("40");
    if (PHOTO) {
      await editor.getByLabel(/Your own pictures/).setInputFiles(PHOTO);
      await editor.getByRole("button", { name: "Detach" }).waitFor();
    }
    await shot(editor, "04-new-video-from-a-prompt");
    await editor.getByRole("button", { name: "Make a brief" }).click();
    await editor.getByText(/Brief ready/).waitFor({ timeout: SLOW });
  });

  await step("05-brief-ready", async () => {
    await editor.getByRole("tab", { name: "From a prompt" }).click();
    const card = editor.locator("li", { hasText: IDEA.slice(0, 40) }).first();
    await card.getByRole("button", { name: "Generate" }).waitFor();
    await shot(editor, "05-brief-ready");
    await card.getByRole("button", { name: "Generate" }).click();
    await editor.waitForURL(/\/videos\//, { timeout: SLOW }).catch(async () => {
      await editor.getByRole("link", { name: "Videos" }).first().click();
    });
  });

  // ---------------------------------------------------------------- 3. the board and the video page
  await step("06-board", async () => {
    await editor.goto(`${WEB}/videos`);
    await editor.getByRole("heading", { name: /Videos|Board/ }).first().waitFor();
    await boardShot(editor, "06-board");
  });

  await step("07-research", async () => {
    await editor.getByText(IDEA.slice(0, 30)).first().click();
    await editor.waitForURL(/\/videos\/[0-9a-f-]+/);
    // "Generate" starts the research and then the first script draft by itself
    await editor.getByRole("tab", { name: "Research", exact: true }).waitFor();
    await editor.getByText(/Waiting for .* to approve it/).filter({ visible: true }).first().waitFor({ timeout: SLOW });
    await tab(editor, "Research");
    await editor.getByText("Open questions").waitFor();
    await shot(editor, "07-research");
  });

  // ---------------------------------------------------------------- 4. the script
  await step("08-script", async () => {
    await tab(editor, "Script");
    await editor.getByLabel("Narration").first().waitFor();
    await shot(editor, "08-script");
  });

  const videoUrl = editor.url().split("?")[0];
  const reviewer = await signIn("reviewer");
  await step("09-approve", async () => {
    await reviewer.goto(videoUrl);
    await tab(reviewer, "Script");
    await reviewer.getByRole("button", { name: /^Approve v/ }).waitFor();
    await shot(reviewer, "09-approve");
    await reviewer.getByRole("button", { name: /^Approve v/ }).click();
    await reviewer.getByText(/Approved by/).first().waitFor();
  });

  // ---------------------------------------------------------------- 5. pictures and voice
  await step("10-pictures", async () => {
    await editor.reload();
    await tab(editor, "Pictures");
    await editor.getByText("No picture yet.").first().waitFor();
    await shot(editor, "10-pictures");
  });

  await step("11-choose-a-picture", async () => {
    const scene = sceneCard(editor, "Scene 2");
    await scene.getByText("Choose from the library").click();
    await scene.getByRole("button", { name: /^Use / }).first().waitFor();
    await shot(editor, "11-choose-a-picture", scene);
    await scene.getByRole("button", { name: /^Use / }).first().click();
    await scene.getByRole("button", { name: "Save framing" }).waitFor();
  });

  await step("12-make-a-picture", async () => {
    const scene = sceneCard(editor, "Scene 5");
    await scene.getByRole("button", { name: "Make picture" }).click();
    await scene.getByRole("button", { name: "Use this" }).first().waitFor({ timeout: SLOW });
    await scene.getByRole("button", { name: "Use this" }).first().click();
    await scene.getByRole("button", { name: "Save framing" }).waitFor();
    await shot(editor, "12-make-a-picture", scene);
  });

  await step("13-voice", async () => {
    await tab(editor, "Voice");
    await editor.getByRole("button", { name: "Make the voice-over" }).click();
    await editor.locator("audio").first().waitFor({ timeout: SLOW });
    await editor.getByText(/Next: render the video/).waitFor({ timeout: SLOW });
    await shot(editor, "13-voice");
  });

  // ---------------------------------------------------------------- 6. the video
  await step("14-render", async () => {
    await tab(editor, "Video");
    await editor.getByRole("button", { name: "Render the video" }).click();
    await editor.getByText(/Rendering|Waiting to render|Checking/).first().waitFor();
    await shot(editor, "14-rendering");
    await editor.getByText("Quality checks").waitFor({ timeout: SLOW * 3 });
    await editor.locator("video").first().waitFor();
    // show a frame from the first picture scene, fully loaded
    await editor.locator("video").first().evaluate(
      (v) =>
        new Promise((done) => {
          v.muted = true;
          v.addEventListener("seeked", () => done(undefined), { once: true });
          v.currentTime = 6;
        }),
    );
    // wait until the browser has the frame (no loading spinner over it)
    await editor.waitForFunction(() => (document.querySelector("video")?.readyState ?? 0) >= 4, null, {
      timeout: SLOW,
    });
    await editor.waitForTimeout(1500);
    await shot(editor, "15-video");
  });

  await step("16-board-done", async () => {
    await editor.goto(`${WEB}/videos`);
    await editor.getByText(/passed its checks/).first().waitFor();
    await boardShot(editor, "16-board-done");
  });
  console.log(`guide: every step worked; screenshots in ${OUT}`);
} catch (err) {
  console.error(`\nguide: step "${current}" failed. The screen or its wording changed: update`);
  console.error(`apps/web/guide/walkthrough.mjs and docs/user-guide.md together.\n`);
  console.error(err instanceof Error ? err.message : err);
  if (process.env.GUIDE_FAILED) {
    for (const [i, page] of pages.entries()) {
      const path = process.env.GUIDE_FAILED.replace(/\.png$/, `-${i + 1}.png`);
      await page.screenshot({ path, fullPage: true }).catch(() => {});
      console.error(`What the browser showed: ${path}`);
    }
  }
  process.exitCode = 1;
} finally {
  await browser.close();
}
