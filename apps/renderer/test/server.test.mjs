import assert from "node:assert/strict";
import { test } from "node:test";

process.env.MEDIA_ROOT = "/tmp/aimantra-media-test";
const { resolveOutput, server } = await import("../server.mjs");

test("outputs must stay inside MEDIA_ROOT and be .mp4", () => {
  assert.equal(resolveOutput("renders/a.mp4"), "/tmp/aimantra-media-test/renders/a.mp4");
  assert.throws(() => resolveOutput("../etc/x.mp4"));
  assert.throws(() => resolveOutput("/etc/x.mp4"));
  assert.throws(() => resolveOutput("renders/a.txt"));
  assert.throws(() => resolveOutput(undefined));
});

test("GET /health answers ok", async () => {
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  try {
    const { port } = server.address();
    const res = await fetch(`http://127.0.0.1:${port}/health`);
    assert.equal(res.status, 200);
    assert.equal((await res.json()).status, "ok");
  } finally {
    server.close();
  }
});
