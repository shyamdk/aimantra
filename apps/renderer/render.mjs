// Render one composition to an MP4 (H.264 High, CRF 18, AAC 192k, +faststart; docs/03 §9.4).
// CLI:  node render.mjs <compositionId> <output.mp4> [props.json]
//
// Media (pictures, the voice-over) are named in the props by their storage key under MEDIA_ROOT. The
// page being rendered fetches them from a small read-only file server this process starts on 127.0.0.1
// (`media_base`, added to the props here and not part of the inputs hash: it changes nothing drawn).
import { createHash } from "node:crypto";
import { createReadStream, mkdirSync, readdirSync, readFileSync, statSync } from "node:fs";
import { createServer } from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

const here = path.dirname(fileURLToPath(import.meta.url));
export const MEDIA_ROOT = path.resolve(process.env.MEDIA_ROOT ?? "../../var/media");
export const VERSION = JSON.parse(readFileSync(path.join(here, "package.json"), "utf8")).version;
const layout = JSON.parse(readFileSync(path.join(here, "src/video/layout.json"), "utf8"));

/** A fingerprint of the drawing code: the same version and build draw the same video (inputs_hash). */
export const BUILD = (() => {
  const h = createHash("sha256");
  const walk = (dir) => {
    for (const name of readdirSync(dir).sort()) {
      const full = path.join(dir, name);
      if (statSync(full).isDirectory()) walk(full);
      else h.update(name).update(readFileSync(full));
    }
  };
  walk(path.join(here, "src"));
  h.update(readFileSync(path.join(here, "render.mjs")));
  h.update(readFileSync(path.join(here, "package.json")));
  return h.digest("hex").slice(0, 12);
})();

/** Settings that change the output bytes (S2: a different concurrency gives a different file). */
export const SETTINGS = {
  codec: "h264",
  crf: 18,
  audioCodec: "aac",
  audioBitrate: "192k",
  concurrency: Number(process.env.RENDER_CONCURRENCY ?? 4),
};

const TYPES = {
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".png": "image/png",
  ".webp": "image/webp",
  ".wav": "audio/wav",
  ".m4a": "audio/mp4",
  ".mp3": "audio/mpeg",
};

/** The file a media URL path names, or null: only existing files of a known type inside MEDIA_ROOT. */
export function mediaFile(urlPath) {
  let key;
  try {
    key = decodeURIComponent(urlPath.split("?")[0]).replace(/^\/+/, "");
  } catch {
    return null;
  }
  const full = path.resolve(MEDIA_ROOT, key);
  if (!key || !full.startsWith(MEDIA_ROOT + path.sep) || !TYPES[path.extname(full).toLowerCase()]) return null;
  try {
    return statSync(full).isFile() ? full : null;
  } catch {
    return null;
  }
}

let mediaBase = null;

function startMediaServer() {
  mediaBase ??= new Promise((resolve) => {
    const srv = createServer((req, res) => {
      const full = req.method === "GET" || req.method === "HEAD" ? mediaFile(req.url ?? "") : null;
      if (!full) {
        res.writeHead(404).end();
        return;
      }
      const size = statSync(full).size;
      const headers = {
        "content-type": TYPES[path.extname(full).toLowerCase()],
        "access-control-allow-origin": "*",
        "accept-ranges": "bytes",
      };
      const range = /bytes=(\d*)-(\d*)/.exec(req.headers.range ?? "");
      if (range) {
        const start = range[1] ? Number(range[1]) : 0;
        const end = range[2] ? Math.min(Number(range[2]), size - 1) : size - 1;
        res.writeHead(206, {
          ...headers,
          "content-range": `bytes ${start}-${end}/${size}`,
          "content-length": end - start + 1,
        });
        if (req.method === "HEAD") return res.end();
        createReadStream(full, { start, end }).pipe(res);
        return;
      }
      res.writeHead(200, { ...headers, "content-length": size });
      if (req.method === "HEAD") return res.end();
      createReadStream(full).pipe(res);
    });
    srv.unref();
    srv.listen(0, "127.0.0.1", () => resolve(`http://127.0.0.1:${srv.address().port}`));
  });
  return mediaBase;
}

let serveUrl = null; // bundle once per process, reuse for every render

export async function getBundle() {
  serveUrl ??= await bundle({ entryPoint: path.join(here, "src/index.ts") });
  return serveUrl;
}

export async function renderComposition({ id, outputPath, props = {} }) {
  const url = await getBundle();
  const inputProps = id === "Video" ? { ...props, media_base: await startMediaServer() } : props;
  const composition = await selectComposition({ serveUrl: url, id, inputProps });
  mkdirSync(path.dirname(path.resolve(outputPath)), { recursive: true });
  const started = Date.now();
  await renderMedia({
    composition,
    serveUrl: url,
    codec: SETTINGS.codec,
    crf: SETTINGS.crf,
    audioCodec: SETTINGS.audioCodec,
    audioBitrate: SETTINGS.audioBitrate,
    outputLocation: outputPath,
    inputProps,
    concurrency: SETTINGS.concurrency,
  });
  return {
    id,
    outputPath,
    frames: composition.durationInFrames,
    fps: composition.fps,
    width: composition.width,
    height: composition.height,
    ms: Date.now() - started,
    version: VERSION,
    build: BUILD,
    settings: SETTINGS,
    layout: { safe: layout.safe, boxes: layout.boxes },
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
