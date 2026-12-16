import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";

import { renderComposition } from "../render.mjs";

test("renders the 3-second test composition at 1080x1920, 30 fps", { timeout: 300_000 }, async () => {
  const out = path.join(mkdtempSync(path.join(tmpdir(), "render-")), "test.mp4");
  const r = await renderComposition({ id: "Test", outputPath: out });
  assert.equal(r.frames, 90);
  assert.equal(r.fps, 30);
  assert.deepEqual([r.width, r.height], [1080, 1920]);
  assert.ok(statSync(out).size > 10_000);
  let probe;
  try {
    probe = execFileSync(
      "ffprobe",
      ["-v", "error", "-show_entries", "format=duration:stream=codec_name,width,height", "-of", "json", out],
      { encoding: "utf8" },
    );
  } catch {
    return; // ffprobe not installed: the size check above stands
  }
  const info = JSON.parse(probe);
  assert.ok(Math.abs(Number(info.format.duration) - 3) < 0.2, `duration ${info.format.duration}`);
  assert.ok(info.streams.some((s) => s.codec_name === "h264" && s.width === 1080 && s.height === 1920));
});
