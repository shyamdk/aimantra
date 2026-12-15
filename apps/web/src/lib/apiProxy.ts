/**
 * Passing /api/* requests on to the FastAPI service (F1). The browser only ever talks to the web
 * app, so the session cookie stays on the site address people opened. The API decides who is signed
 * in; this layer only copies requests and responses across faithfully.
 */

// range / if-range: audio players ask for parts of a file to seek (F8)
const FORWARD = [
  "cookie",
  "content-type",
  "accept",
  "user-agent",
  "origin",
  "x-csrf-token",
  "x-request-id",
  "range",
  "if-range",
];
const DROP_FROM_RESPONSE = new Set([
  "content-encoding",
  "content-length",
  "transfer-encoding",
  "connection",
  "set-cookie",
]);

export function apiBase(): string {
  return process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";
}

/** Headers for the API: the ones it needs, plus where the browser really was (for redirects and cookies). */
export function upstreamHeaders(req: Request): Headers {
  const out = new Headers();
  for (const name of FORWARD) {
    const v = req.headers.get(name);
    if (v) out.set(name, v);
  }
  const url = new URL(req.url);
  // behind Cloudflare Tunnel the original host and scheme arrive as headers
  out.set("x-forwarded-host", req.headers.get("x-forwarded-host") ?? req.headers.get("host") ?? url.host);
  out.set("x-forwarded-proto", req.headers.get("x-forwarded-proto") ?? url.protocol.replace(":", ""));
  const ip = req.headers.get("cf-connecting-ip") ?? req.headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  if (ip) out.set("x-forwarded-for", ip);
  return out;
}

/** Copy the API's response, keeping every Set-Cookie header and leaving redirects for the browser. */
export function downstreamResponse(upstream: Response): Response {
  const headers = new Headers();
  upstream.headers.forEach((value, name) => {
    if (!DROP_FROM_RESPONSE.has(name.toLowerCase())) headers.set(name, value);
  });
  for (const cookie of upstream.headers.getSetCookie()) headers.append("set-cookie", cookie);
  // an uncompressed body passes through unchanged, so its length still holds (Safari's audio needs it)
  const length = upstream.headers.get("content-length");
  if (length && !upstream.headers.get("content-encoding")) headers.set("content-length", length);
  headers.set("cache-control", "no-store");
  const body = upstream.status === 204 || upstream.status === 304 ? null : upstream.body;
  return new Response(body, { status: upstream.status, statusText: upstream.statusText, headers });
}

export async function forward(req: Request): Promise<Response> {
  const url = new URL(req.url);
  const hasBody = !["GET", "HEAD"].includes(req.method);
  try {
    const upstream = await fetch(`${apiBase()}${url.pathname}${url.search}`, {
      method: req.method,
      headers: upstreamHeaders(req),
      body: hasBody ? await req.arrayBuffer() : undefined,
      redirect: "manual",
      cache: "no-store",
      signal: AbortSignal.timeout(30_000),
    });
    return downstreamResponse(upstream);
  } catch {
    return Response.json({ detail: "The studio API is unreachable." }, { status: 502 });
  }
}
