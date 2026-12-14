import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Pack, VideoDetail } from "@/lib/research";

import { Research } from "./Research";
import { SessionProvider } from "./SessionProvider";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const src = (id: string, url: string, publisher: string) => ({
  id,
  url,
  publisher,
  published_at: "2026-12-01",
  quote: "A short quote.",
});

const pack: Pack = {
  id: "p1",
  number: 1,
  status: "ready",
  model: "claude:claude-opus-5-5",
  prompt_version: "research_pack/v1",
  summary: "What is known about the rover.",
  open_questions: ["When does it reach orbit?"],
  error: null,
  safety_status: "pass",
  safety_reason: "Fine.",
  requested_by: "u",
  requested_by_name: "Ed",
  created_at: "2026-12-14T08:00:00Z",
  started_at: "2026-12-14T08:00:01Z",
  finished_at: "2026-12-14T08:03:00Z",
  cost_inr: "31.20",
  web_searches: 6,
  articles: [
    {
      url: "https://open.example/a",
      final_url: "https://open.example/a",
      origin: "trend_item",
      publisher: "Open",
      title: "Rover finds ice",
      published_at: null,
      status: "ok",
      note: "",
      chars: 4000,
    },
    {
      url: "https://paper.example/b",
      final_url: "https://paper.example/b",
      origin: "prompt_link",
      publisher: "Paper",
      title: "",
      published_at: null,
      status: "paywall",
      note: "only a teaser",
      chars: 0,
    },
  ],
  claims: [
    {
      id: "c1",
      position: 1,
      text: "The rover launched on 1 December 2026.",
      kind: "date",
      status: "verified",
      notes: "",
      added_by: null,
      edited_by: null,
      sources: [src("s1", "https://www.nasa.gov/a", "NASA"), src("s2", "https://www.bbc.co.uk/b", "BBC")],
      independent_sources: 2,
    },
    {
      id: "c2",
      position: 2,
      text: "It carries 12 instruments.",
      kind: "number",
      status: "single_source",
      notes: "Marked single-source: its sources aren't from different publishers.",
      added_by: null,
      edited_by: null,
      sources: [src("s3", "https://www.nasa.gov/c", "NASA")],
      independent_sources: 1,
    },
    {
      id: "c3",
      position: 3,
      text: "It cost 2 billion dollars.",
      kind: "number",
      status: "disputed",
      notes: "Reports give 1.8 and 2 billion.",
      added_by: null,
      edited_by: null,
      sources: [src("s4", "https://www.reuters.com/c", "Reuters")],
      independent_sources: 1,
    },
  ],
  counts: { verified: 1, single_source: 1, disputed: 1, removed: 0 },
};

const video = (p: Pack | null): VideoDetail => ({
  id: "v1",
  working_title: "Moon rover finds ice",
  status: "research",
  origin: "trend",
  story_id: "s1",
  brief: null,
  angle_note: null,
  created_by_name: "Ed",
  created_at: "2026-12-14T08:00:00Z",
  safety_status: "pass",
  packs: p ? [{ id: p.id, number: p.number, status: p.status, created_at: p.created_at, cost_inr: p.cost_inr }] : [],
  pack: p,
  cost_inr: "31.25",
});

type Call = { url: string; method: string; body: unknown };

function stub(permissions: string[], answers: VideoDetail[]) {
  const calls: Call[] = [];
  let n = 0;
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
      const answer = answers[Math.min(n, answers.length - 1)];
      n += 1;
      return Response.json(answer, { status: method === "POST" ? 201 : 200 });
    }),
  );
  return calls;
}

function renderIt(pollMs?: number) {
  render(
    <SessionProvider>
      <Research id="v1" pollMs={pollMs} />
    </SessionProvider>,
  );
}

describe("Research", () => {
  it("shows every claim with its sources and flags single-source and disputed ones", async () => {
    stub(["research.view", "research.edit"], [video(pack)]);
    renderIt();
    expect(await screen.findByText("The rover launched on 1 December 2026.")).toBeTruthy();
    const row = (text: string) => screen.getByText(text).closest("li")!;
    expect(row("The rover launched on 1 December 2026.").textContent).toContain("Verified");
    expect(row("The rover launched on 1 December 2026.").textContent).toContain("BBC");
    expect(row("It carries 12 instruments.").textContent).toContain("Single source");
    expect(row("It cost 2 billion dollars.").textContent).toContain("Disputed");
    expect(row("It cost 2 billion dollars.").textContent).toContain("Reports give 1.8 and 2 billion.");
    expect(screen.getByText(/Not read: behind a paywall/)).toBeTruthy();
    expect(screen.getByText(/AI cost ₹31\.20/)).toBeTruthy();
    expect(screen.getByText("When does it reach orbit?")).toBeTruthy();
  });

  it("adds a claim with its sources and removes one", async () => {
    const calls = stub(["research.view", "research.edit"], [video(pack)]);
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Add a claim" }));
    fireEvent.change(screen.getByLabelText("Claim"), { target: { value: "The rover weighs 450 kg." } });
    fireEvent.change(screen.getByLabelText(/Sources, one per line/), {
      target: { value: "https://www.nasa.gov/rover | 450 kg\nhttps://www.esa.int/rover" },
    });
    expect(screen.getByText(/Will be marked/).textContent).toContain("Verified");
    fireEvent.click(screen.getByRole("button", { name: "Save claim" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/research-packs/p1/claims")).toBe(true));
    expect(calls.find((c) => c.url === "/api/research-packs/p1/claims")?.body).toEqual({
      text: "The rover weighs 450 kg.",
      kind: "fact",
      notes: "",
      disputed: false,
      sources: [
        { url: "https://www.nasa.gov/rover", quote: "450 kg" },
        { url: "https://www.esa.int/rover", quote: "" },
      ],
    });
    fireEvent.click((await screen.findAllByRole("button", { name: "Remove" }))[1]);
    await waitFor(() => expect(calls.some((c) => c.url === "/api/claims/c2" && c.method === "DELETE")).toBe(true));
  });

  it("polls while research runs and offers to stop it", async () => {
    const running = { ...pack, status: "researching" as const, claims: [], counts: pack.counts };
    const calls = stub(["research.view", "research.edit"], [video(running), video(running), video(pack)]);
    renderIt(20);
    expect(await screen.findByText(/Searching and checking claims/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Stop research" })).toBeTruthy();
    expect(await screen.findByText("The rover launched on 1 December 2026.", {}, { timeout: 2000 })).toBeTruthy();
    expect(calls.filter((c) => c.url === "/api/videos/v1").length).toBeGreaterThanOrEqual(3);
    expect(screen.getByRole("button", { name: "Research again" })).toBeTruthy();
  });

  it("is read-only without the edit permission", async () => {
    stub(["research.view"], [video(pack)]);
    renderIt();
    await screen.findByText("It carries 12 instruments.");
    expect(screen.queryByRole("button", { name: "Add a claim" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Research again" })).toBeNull();
  });
});
