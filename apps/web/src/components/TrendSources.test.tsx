import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Source } from "@/lib/trends";

import { SessionProvider } from "./SessionProvider";
import { TrendSources } from "./TrendSources";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const base: Source = {
  id: "s1",
  name: "NASA news releases",
  kind: "rss",
  url: "https://www.nasa.gov/news-release/feed/",
  tier: 1,
  enabled: true,
  poll_minutes: 60,
  last_attempt_at: "2026-12-14T10:00:00Z",
  last_ok_at: "2026-12-14T10:00:00Z",
  last_error: null,
  last_new_items: 3,
  item_count: 10,
  status: "ok",
};
const broken: Source = {
  ...base,
  id: "s2",
  name: "Moved feed",
  tier: 2,
  last_ok_at: null,
  last_error: "not a valid RSS or Atom feed",
  item_count: 0,
  status: "error",
};

type Call = { url: string; init?: RequestInit };

function stub(permissions: string[], post?: (url: string, body: unknown) => Response) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (url === "/api/me")
        return Response.json({
          user: { id: "u", email: "o@x.com", name: "O", role: "owner", status: "active" },
          permissions,
          csrf_token: "csrf-1",
        });
      const method = init?.method ?? "GET";
      if (url === "/api/trend-sources" && method === "GET") return Response.json([base, broken]);
      if (method !== "GET" && post) return post(url, init?.body ? JSON.parse(String(init?.body)) : undefined);
      return new Response(null, { status: 404 });
    }),
  );
  return calls;
}

function renderIt() {
  render(
    <SessionProvider>
      <TrendSources />
    </SessionProvider>,
  );
}

describe("TrendSources", () => {
  it("shows each source's status and its last error", async () => {
    stub(["sources.view"]);
    renderIt();
    const row = (await screen.findByText("Moved feed")).closest("li")!;
    expect(within(row).getByText("Error")).toBeTruthy();
    expect(within(row).getByText(/not a valid RSS or Atom feed/)).toBeTruthy();
    expect(screen.getByText(/Tier 1 · official/)).toBeTruthy();
    expect(screen.getByText(/Only the Owner can add or change sources/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Fetch all now" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("lets an Editor fetch now, with the CSRF token", async () => {
    const calls = stub(["sources.view", "sources.fetch"], () => Response.json({ queued: 1, already_queued: 0 }));
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Fetch NASA news releases now" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("1 fetch queued"));
    const post = calls.find((c) => c.init?.method === "POST")!;
    expect(post.url).toBe("/api/trend-sources/s1/fetch");
    expect((post.init?.headers as Record<string, string>)["x-csrf-token"]).toBe("csrf-1");
    expect(screen.queryByRole("button", { name: "Add source" })).toBeNull();
  });

  it("lets the Owner add a source and shows field errors from the API", async () => {
    const calls = stub(["sources.view", "sources.fetch", "sources.manage"], () =>
      Response.json(
        { detail: "url: bad", errors: [{ field: "url", message: "url must be a web address starting with https://" }] },
        { status: 422 },
      ),
    );
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Add source" }));
    const form = screen.getByRole("form", { name: "Source" });
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Quanta" } });
    fireEvent.change(within(form).getByLabelText("Address (URL)"), { target: { value: "ftp://q" } });
    fireEvent.change(within(form).getByLabelText("Reliability"), { target: { value: "3" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add source" }));
    await screen.findByText("url must be a web address starting with https://");
    const post = calls.find((c) => c.init?.method === "POST")!;
    expect(JSON.parse(String(post.init?.body))).toEqual({
      name: "Quanta",
      kind: "rss",
      url: "ftp://q",
      tier: 3,
      enabled: true,
      poll_minutes: 120,
    });
  });

  it("offers delete only for sources without items", async () => {
    stub(["sources.view", "sources.manage"]);
    renderIt();
    const used = (await screen.findByText("NASA news releases")).closest("li")!;
    const unused = screen.getByText("Moved feed").closest("li")!;
    expect(within(used).queryByRole("button", { name: "Delete" })).toBeNull();
    expect(within(unused).getByRole("button", { name: "Delete" })).toBeTruthy();
    expect(within(used).getByRole("button", { name: "Turn off" })).toBeTruthy();
  });
});
