import { afterEach, describe, expect, it, vi } from "vitest";

import { api, CHANGED_EVENT } from "./session";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("api", () => {
  it("announces a change the API accepted, and only then", async () => {
    let status = 200;
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ ok: true }, { status })),
    );
    const seen = vi.fn();
    window.addEventListener(CHANGED_EVENT, seen);
    await api("/api/board");
    expect(seen).not.toHaveBeenCalled(); // reading changes nothing
    await api("/api/versions/v1/approve", { method: "POST", body: {} });
    expect(seen).toHaveBeenCalledTimes(1);
    status = 409;
    await expect(api("/api/versions/v1/approve", { method: "POST", body: {} })).rejects.toThrow();
    expect(seen).toHaveBeenCalledTimes(1); // a refused change isn't announced
    window.removeEventListener(CHANGED_EVENT, seen);
  });
});
