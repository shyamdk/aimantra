import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Render, VideoState } from "@/lib/video";

import { SessionProvider } from "./SessionProvider";
import { VideoRender } from "./VideoRender";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const done: Render = {
  id: "r1",
  number: 1,
  version_id: "v1",
  version_number: 2,
  status: "ready",
  queue_position: null,
  inputs_hash: "a".repeat(64),
  renderer_version: "0.2.0+abc",
  concurrency: 8,
  sha256: "b".repeat(64),
  bytes: 9_300_000,
  duration_ms: 49_000,
  render_ms: 14_000,
  checks: [
    { key: "resolution", label: "Size", ok: true, value: "1080 x 1920", expected: "1080 x 1920", reason: null },
    {
      key: "duration",
      label: "Length",
      ok: false,
      value: "49.0 s",
      expected: "54 to 66 s (target 60 s)",
      reason: "Too short: lengthen the script, then remake the voice-over.",
    },
  ],
  checks_ok: false,
  error: null,
  has_file: true,
  created_by_name: "E",
  created_at: "2026-12-16T10:00:00Z",
  started_at: "2026-12-16T10:00:01Z",
  finished_at: "2026-12-16T10:00:20Z",
};

const state: VideoState = {
  version_id: "v1",
  version_number: 2,
  can_render: true,
  why_not: null,
  setup_problem: null,
  target_seconds: 60,
  render: null,
  stale: false,
  history: [],
};

type Call = { url: string; method: string };

function stub(answers: Record<string, unknown>, permissions = ["videos.view", "video.render"]) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ url, method });
      if (url === "/api/me")
        return Response.json({
          user: { id: "u1", email: "e@x.com", name: "E", role: "editor", status: "active" },
          permissions,
          csrf_token: "csrf-1",
        });
      const key = `${method} ${url}`;
      if (key in answers) {
        const a = answers[key];
        return Response.json(Array.isArray(a) ? (a.length > 1 ? a.shift() : a[0]) : a);
      }
      return new Response(null, { status: 404 });
    }),
  );
  return calls;
}

function renderIt() {
  render(
    <SessionProvider>
      <VideoRender id="item1" />
    </SessionProvider>,
  );
}

describe("VideoRender", () => {
  it("waits for the approved script, then says what is missing", async () => {
    stub({ "GET /api/videos/item1/video": null });
    renderIt();
    expect(await screen.findByText(/once the script is approved/)).toBeTruthy();
    cleanup();
    stub({
      "GET /api/videos/item1/video": {
        ...state,
        can_render: false,
        why_not: "Choose a picture for scene 3 first (Pictures tab).",
      },
    });
    renderIt();
    expect(await screen.findByText("Choose a picture for scene 3 first (Pictures tab).")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Render the video" })).toHaveProperty("disabled", true);
  });

  it("starts a render and shows its place in the queue", async () => {
    const queued = { ...done, status: "queued", queue_position: 2, checks: [], checks_ok: null, has_file: false };
    const calls = stub({
      "GET /api/videos/item1/video": [state, { ...state, can_render: false, render: queued }],
      "POST /api/videos/item1/render": { render: queued, reused: false },
    });
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Render the video" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(await screen.findByText(/Waiting to render \(2nd in line\)/)).toBeTruthy();
  });

  it("shows the video next to its checks, with the reason a check failed", async () => {
    stub({ "GET /api/videos/item1/video": { ...state, render: done, stale: true } });
    renderIt();
    expect(await screen.findByText(/Ready · some checks failed/)).toBeTruthy();
    expect(document.querySelector("video")?.getAttribute("src")).toBe("/api/renders/r1/file");
    expect(screen.getByText("Too short: lengthen the script, then remake the voice-over.")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toMatch(/can't be approved until every check passes/);
    expect(screen.getByText(/changed since this render/)).toBeTruthy();
    expect(screen.getByText(/made in 14.0 s \(8 at once\)/)).toBeTruthy();
  });

  it("says when nothing changed, and hides the button from people who can't render", async () => {
    stub({
      "GET /api/videos/item1/video": { ...state, render: done },
      "POST /api/videos/item1/render": { render: done, reused: true },
    });
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Render again" }));
    expect(await screen.findByText("Nothing has changed since render #1, so it was kept.")).toBeTruthy();
    cleanup();
    stub(
      {
        "GET /api/videos/item1/video": {
          ...state,
          render: { ...done, status: "failed", error: "Chromium crashed", has_file: false },
        },
      },
      ["videos.view"],
    );
    renderIt();
    expect(await screen.findByText(/Failed · Chromium crashed/)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
