// @vitest-environment node
import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";

import { proxy } from "@/proxy";

describe("proxy (sign-in gate)", () => {
  it("sends people without a session cookie to sign in, remembering where they were going", () => {
    const r = proxy(new NextRequest("http://localhost:3000/videos?id=1"));
    expect(r.status).toBe(307);
    const to = new URL(r.headers.get("location")!);
    expect(to.pathname).toBe("/signin");
    expect(to.searchParams.get("next")).toBe("/videos?id=1");
  });

  it("lets people with a session cookie through (the API checks it)", () => {
    const req = new NextRequest("http://localhost:3000/videos", { headers: { cookie: "am_session=x" } });
    expect(proxy(req).headers.get("x-middleware-next")).toBe("1");
  });
});
