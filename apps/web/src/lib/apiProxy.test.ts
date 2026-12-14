// @vitest-environment node
import { describe, expect, it } from "vitest";

import { downstreamResponse, upstreamHeaders } from "@/lib/apiProxy";

describe("upstreamHeaders", () => {
  it("passes the session cookie and CSRF token, and says where the browser was", () => {
    const req = new Request("http://127.0.0.1:3100/api/me", {
      headers: {
        cookie: "am_session=abc",
        "x-csrf-token": "t",
        authorization: "Bearer nope",
        host: "studio.aimantra.net",
        "x-forwarded-proto": "https",
        "cf-connecting-ip": "203.0.113.9",
        "x-forwarded-for": "10.0.0.1",
      },
    });
    const h = upstreamHeaders(req);
    expect(h.get("cookie")).toBe("am_session=abc");
    expect(h.get("x-csrf-token")).toBe("t");
    expect(h.get("authorization")).toBeNull();
    expect(h.get("x-forwarded-host")).toBe("studio.aimantra.net");
    expect(h.get("x-forwarded-proto")).toBe("https");
    expect(h.get("x-forwarded-for")).toBe("203.0.113.9");
  });

  it("falls back to the request URL locally", () => {
    const h = upstreamHeaders(new Request("http://localhost:3000/api/me"));
    expect(h.get("x-forwarded-host")).toBe("localhost:3000");
    expect(h.get("x-forwarded-proto")).toBe("http");
  });
});

describe("downstreamResponse", () => {
  it("keeps redirects and every Set-Cookie header", () => {
    const headers = new Headers({ location: "https://accounts.google.com/o/oauth2/v2/auth?x=1" });
    headers.append("set-cookie", "am_oauth=1; Path=/api/auth/google; HttpOnly");
    headers.append("set-cookie", "am_session=2; Path=/; HttpOnly");
    const out = downstreamResponse(new Response(null, { status: 303, headers }));
    expect(out.status).toBe(303);
    expect(out.headers.get("location")).toContain("accounts.google.com");
    expect(out.headers.getSetCookie()).toEqual([
      "am_oauth=1; Path=/api/auth/google; HttpOnly",
      "am_session=2; Path=/; HttpOnly",
    ]);
    expect(out.headers.get("cache-control")).toBe("no-store");
  });

  it("passes errors through with their body", async () => {
    const out = downstreamResponse(Response.json({ detail: "Sign in first." }, { status: 401 }));
    expect(out.status).toBe(401);
    expect(await out.json()).toEqual({ detail: "Sign in first." });
  });
});
