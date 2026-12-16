// Renderer service: GET /health, POST /render {id, output, props}. Outputs only under MEDIA_ROOT.
// Binds 127.0.0.1 natively; inside Docker HOST=0.0.0.0 on the private compose network (no host port).
import { rmSync } from "node:fs";
import { createServer } from "node:http";
import path from "node:path";

import { BUILD, MEDIA_ROOT, renderComposition, SETTINGS, VERSION } from "./render.mjs";

const HOST = process.env.HOST ?? "127.0.0.1";
const PORT = Number(process.env.PORT ?? 3200);
let busy = false; // renders run one at a time (docs/07 D20)

export function resolveOutput(output) {
  const full = path.resolve(MEDIA_ROOT, output ?? "");
  if (!output || !full.startsWith(MEDIA_ROOT + path.sep) || !full.endsWith(".mp4")) {
    throw new Error("output must be a .mp4 path inside MEDIA_ROOT");
  }
  return full;
}

function send(res, status, body) {
  res.writeHead(status, { "content-type": "application/json" });
  res.end(JSON.stringify(body));
}

async function readJson(req, limit = 1_000_000) {
  let data = "";
  for await (const chunk of req) {
    data += chunk;
    if (data.length > limit) throw new Error("request too large");
  }
  return JSON.parse(data || "{}");
}

export const server = createServer(async (req, res) => {
  try {
    if (req.method === "GET" && req.url === "/health")
      return send(res, 200, { status: "ok", version: VERSION, build: BUILD, settings: SETTINGS, busy });
    if (req.method === "POST" && req.url === "/render") {
      if (busy) return send(res, 409, { error: "a render is already running" });
      const { id, output, props } = await readJson(req, 20_000_000);
      const outputPath = resolveOutput(output);
      busy = true;
      try {
        return send(res, 200, await renderComposition({ id, outputPath, props }));
      } catch (err) {
        rmSync(outputPath, { force: true }); // never leave half a video behind: a retry starts clean
        console.error(JSON.stringify({ event: "render_failed", error: String(err.message ?? err) }));
        return send(res, 500, { error: String(err.message ?? err).slice(0, 2000) });
      } finally {
        busy = false;
      }
    }
    send(res, 404, { error: "not found" });
  } catch (err) {
    send(res, 400, { error: String(err.message ?? err) });
  }
});

if (process.argv[1] && path.resolve(process.argv[1]) === new URL(import.meta.url).pathname) {
  server.listen(PORT, HOST, () => console.log(JSON.stringify({ event: "renderer_listening", host: HOST, port: PORT })));
}
