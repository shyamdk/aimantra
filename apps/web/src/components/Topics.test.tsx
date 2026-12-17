import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PromptResult, Topic } from "@/lib/topics";

import { SessionProvider } from "./SessionProvider";
import { Topics } from "./Topics";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ranked: Topic = {
  id: "t1",
  title: "NASA rover finds ice on the Moon",
  origin: "trend",
  status: "new",
  first_seen_at: "2026-12-14T08:00:00Z",
  last_seen_at: "2026-12-14T10:00:00Z",
  source_count: 2,
  items: [
    {
      id: "i1",
      title: "NASA rover finds ice on the Moon",
      url: "https://nasa.example/ice",
      source_id: "s1",
      source_name: "NASA",
      source_tier: 1,
      published_at: null,
      fetched_at: "2026-12-14T10:00:00Z",
      metrics: {},
    },
  ],
  angle_note: null,
  brief: null,
  safety_status: null,
  safety_reason: null,
  score: {
    total: 0.81,
    weights_version: "v1",
    components: { fit: 0.9, momentum: 0.6, novelty: 1, visual: 0.8, confidence: null },
    reason: "A clear space story for the channel.",
    flags: { banned_topic: "", outrage: false },
    model: "claude:claude-haiku-5-5",
    cost_inr: "0.0040",
  },
  prompt: null,
  content_item_id: null,
};

type Call = { url: string; method: string; body: unknown };

function stub(permissions: string[], prompt?: PromptResult) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      if (url === "/api/me")
        return Response.json({
          user: { id: "u", email: "e@x.com", name: "E", role: "editor", status: "active" },
          permissions,
          csrf_token: "csrf-1",
        });
      if (url.startsWith("/api/topics?view=trending")) return Response.json([ranked]);
      if (url.startsWith("/api/topics?")) return Response.json([]);
      if (url === "/api/topic-prompts" && prompt) return Response.json(prompt, { status: 201 });
      if (url.endsWith("/status") || url.endsWith("/generate")) return Response.json(ranked);
      return new Response(null, { status: 404 });
    }),
  );
  return calls;
}

function renderIt() {
  render(
    <SessionProvider>
      <Topics />
    </SessionProvider>,
  );
}

describe("Topics", () => {
  it("shows the ranking with its score, reason, breakdown and cost", async () => {
    stub(["stories.view", "stories.act"]);
    renderIt();
    expect(await screen.findByText("NASA rover finds ice on the Moon", { selector: "p *, p" })).toBeTruthy();
    expect(screen.getByText("81")).toBeTruthy();
    expect(screen.getByText("A clear space story for the channel.")).toBeTruthy();
    expect(screen.getByText(/AI cost ₹0\.0040/)).toBeTruthy();
    expect(screen.getByText("Source confidence").closest("tr")?.textContent).toContain("no data");
  });

  it("sends shortlist and generate actions", async () => {
    const calls = stub(["stories.view", "stories.act"]);
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Shortlist" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/topics/t1/status")).toBe(true));
    expect(calls.find((c) => c.url === "/api/topics/t1/status")?.body).toEqual({ status: "shortlisted" });
    fireEvent.click(screen.getByRole("button", { name: "Generate" }));
    await waitFor(() =>
      expect(calls.some((c) => c.url === "/api/topics/t1/generate" && c.method === "POST")).toBe(true),
    );
  });

  it("keeps the list when the open tab is clicked again", async () => {
    stub(["stories.view", "stories.act"]);
    renderIt();
    await screen.findByText("A clear space story for the channel.");
    fireEvent.click(screen.getByRole("tab", { name: "Trending" }));
    await waitFor(() => expect(screen.queryByText("Loading…")).toBeNull());
    expect(screen.getByText("A clear space story for the channel.")).toBeTruthy();
  });

  it("hides actions from someone who can only view", async () => {
    stub(["stories.view"]);
    renderIt();
    await screen.findByText("A clear space story for the channel.");
    expect(screen.queryByRole("button", { name: "Generate" })).toBeNull();
    expect(screen.queryByText("New video from a prompt")).toBeNull();
  });

  it("shows why a prompt was blocked", async () => {
    const calls = stub(["stories.view", "stories.act"], {
      prompt_id: "p1",
      safety_status: "block",
      safety_reason: "It falls under the channel's banned topic: Politics.",
      blocked: true,
      topic: null,
      note: "",
      cost_inr: "0.0180",
    });
    renderIt();
    fireEvent.click(await screen.findByText("New video from a prompt"));
    fireEvent.change(screen.getByLabelText("Your idea"), { target: { value: "Who wins the election?" } });
    fireEvent.change(screen.getByLabelText(/Links to start research/), {
      target: { value: "https://a.example\nhttps://b.example" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Make a brief" }));
    expect((await screen.findByRole("alert")).textContent).toContain("banned topic: Politics");
    const sent = calls.find((c) => c.url === "/api/topic-prompts");
    expect(sent?.body).toEqual({
      text: "Who wins the election?",
      options: {},
      source_urls: ["https://a.example", "https://b.example"],
      asset_ids: [],
    });
  });
});
