// Render one composition to an MP4 (H.264, CRF 18, AAC; docs/03 §9.4).
// CLI:  node render.mjs <compositionId> <output.mp4> [props.json]
import { mkdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

const here = path.dirname(fileURLToPath(import.meta.url));
let serveUrl = null; // bundle once per process, reuse for every render

export async function getBundle() {
  serveUrl ??= await bundle({ entryPoint: path.join(here, "src/index.ts") });
  return serveUrl;
}

export async function renderComposition({ id, outputPath, props = {} }) {
  const url = await getBundle();
  const composition = await selectComposition({ serveUrl: url, id, inputProps: props });
  mkdirSync(path.dirname(path.resolve(outputPath)), { recursive: true });
  const started = Date.now();
  await renderMedia({
    composition,
    serveUrl: url,
    codec: "h264",
    crf: 18,
    audioCodec: "aac",
    audioBitrate: "192k",
    outputLocation: outputPath,
    inputProps: props,
    concurrency: Number(process.env.RENDER_CONCURRENCY ?? 4),
  });
  return {
    id,
    outputPath,
    frames: composition.durationInFrames,
    fps: composition.fps,
    width: composition.width,
    height: composition.height,
    ms: Date.now() - started,
  };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [id, out, propsFile] = process.argv.slice(2);
  if (!id || !out) {
    console.error("usage: node render.mjs <compositionId> <output.mp4> [props.json]");
    process.exit(2);
  }
  const props = propsFile ? JSON.parse(readFileSync(propsFile, "utf8")) : {};
  const result = await renderComposition({ id, outputPath: out, props });
  console.log(JSON.stringify(result));
}
