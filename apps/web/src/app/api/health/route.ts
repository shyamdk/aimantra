import { connection } from "next/server";

/** Server-side proxy to the API's readiness check, so the browser only ever talks to the web app. */
export async function GET() {
  await connection(); // read the API address at request time, never at build time
  const api = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";
  try {
    const r = await fetch(`${api}/health/ready`, { cache: "no-store", signal: AbortSignal.timeout(3000) });
    return Response.json(await r.json(), { status: r.status });
  } catch {
    return Response.json({ status: "down" }, { status: 503 });
  }
}
