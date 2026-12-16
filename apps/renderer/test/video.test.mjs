import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";

import { mediaFile, renderComposition } from "../render.mjs";

const sha = (p) => createHash("sha256").update(readFileSync(p)).digest("hex");

test(
  "the same props render to the same bytes (docs/02 F9: same inputs, same video)",
  { timeout: 600_000 },
  async () => {
    const dir = mkdtempSync(path.join(tmpdir(), "video-"));
    // the sample video (src/video/sample.ts): a stick scene with two figures and props, then a big number
    const a = await renderComposition({ id: "Video", outputPath: path.join(dir, "a.mp4") });
    const b = await renderComposition({ id: "Video", outputPath: path.join(dir, "b.mp4") });
    assert.equal(a.frames, 180);
    assert.equal(sha(a.outputPath), sha(b.outputPath));
    assert.match(a.build, /^[0-9a-f]{12}$/);
    assert.equal(a.settings.crf, 18);
  },
);

test("the media server only gives out media files inside MEDIA_ROOT", () => {
  assert.equal(mediaFile("/../../etc/passwd"), null);
  assert.equal(mediaFile("/%2e%2e/%2e%2e/etc/hosts"), null);
  assert.equal(mediaFile("/package.json"), null);
  assert.equal(mediaFile("/nothing/here.png"), null);
  assert.equal(mediaFile("/%E0%A4%A"), null);
});
