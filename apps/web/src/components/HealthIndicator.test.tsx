import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { NAV } from "@/lib/nav";

import { HealthIndicator } from "./HealthIndicator";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stubFetch(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status })));
}

describe("HealthIndicator", () => {
  it("shows ready and the version when the API is healthy", async () => {
    stubFetch(200, { status: "ok", version: "0.1.0", checks: { database: { ok: true, detail: "reachable" } } });
    render(<HealthIndicator />);
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("All systems ready"));
    expect(screen.getByRole("status").textContent).toContain("v0.1.0");
  });

  it("shows unreachable when the request fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    render(<HealthIndicator />);
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("API unreachable"));
  });
});

describe("navigation", () => {
  it("has the five F0 sections in order", () =>
    expect(NAV.map((n) => n.label)).toEqual(["Topics", "Videos", "Assets", "Results", "Settings"]));
});
