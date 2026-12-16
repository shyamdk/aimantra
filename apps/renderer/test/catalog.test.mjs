import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const read = (p) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");
const catalog = JSON.parse(read("src/catalog.json"));

// Poses and backgrounds are typed by their catalog names (`make types` fails on a missing one); props
// come partly from a generated file, so they are checked here.
test("every prop in the catalog has a drawing, and every drawing is in the catalog", () => {
  const tabler = Object.keys(JSON.parse(read("src/video/icons.json")).icons);
  const own = [...read("src/video/props.tsx").matchAll(/^  (\w+): \(/gm)].map((m) => m[1]);
  assert.deepEqual([...tabler, ...own].sort(), [...catalog.props].sort());
});

test("the icon licence is kept with the icons", () => {
  assert.match(read("src/video/icons.LICENSE"), /MIT License/);
  assert.match(JSON.parse(read("src/video/icons.json")).source, /@tabler\/icons .* \(MIT\)/);
});

test("every pose in the catalog is in the pose library", () => {
  const rig = read("src/stick/rig.tsx");
  for (const p of catalog.poses) assert.match(rig, new RegExp(`^  ${p}: P\\(`, "m"), p);
});

test("every text layer sits inside the safe area", () => {
  const { safe, boxes } = JSON.parse(read("src/video/layout.json"));
  for (const [name, b] of Object.entries(boxes)) {
    assert.ok(b.x >= safe.x && b.y >= safe.y, name);
    assert.ok(b.x + b.w <= safe.x + safe.w && b.y + b.h <= safe.y + safe.h, name);
  }
});
