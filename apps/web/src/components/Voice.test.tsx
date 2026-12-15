import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AudioState, Track } from "@/lib/audio";
import { asset } from "@/test/assetFixture";

import { SessionProvider } from "./SessionProvider";
import { Voice } from "./Voice";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const track: Track = {
  id: "t1",
  number: 1,
  version_id: "v1",
  status: "ready",
  provider: "kokoro",
  voice_id: "kokoro:af_heart",
  voice_label: "af_heart (Kokoro, free)",
  redo_scene: null,
  music_asset_id: null,
  music_name: null,
  duration_ms: 4200,
  lufs: -14.1,
  true_peak: -1.2,
  mix_lufs: null,
  mix_true_peak: null,
  loudness_ok: true,
  has_mix: false,
  scenes: [
    { index: 0, text: "Hello ISS.", spoken: "Hello I S S.", start_ms: 0, end_ms: 2000, characters: 12, new: true },
    { index: 1, text: "Bye.", spoken: "Bye.", start_ms: 2250, end_ms: 4200, characters: 4, new: false },
  ],
  words: [
    { w: "Hello", s: 100, e: 400, scene: 0 },
    { w: "ISS.", s: 450, e: 1200, scene: 0 },
    { w: "Bye.", s: 2400, e: 2900, scene: 1 },
  ],
  cost_inr: 0,
  error: null,
  created_by: "u1",
  created_by_name: "E",
  created_at: "2026-12-15T10:00:00Z",
  finished_at: "2026-12-15T10:00:09Z",
};

const state: AudioState = {
  version_id: "v1",
  version_number: 2,
  editable: true,
  why_not: null,
  voice_id: "kokoro:af_heart",
  voice_label: "af_heart (Kokoro, free)",
  voice_paid: false,
  setup_problem: null,
  scenes: [
    { index: 0, narration: "Hello ISS.", spoken: "Hello I S S." },
    { index: 1, narration: "Bye.", spoken: "Bye." },
  ],
  track: null,
  history: [],
  target_lufs: -14,
  tolerance: 1,
  target_seconds: 4,
};

type Call = { url: string; method: string; body: unknown };

function stub(answers: Record<string, unknown>, permissions = ["videos.view", "audio.edit"]) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      if (url === "/api/me")
        return Response.json({
          user: { id: "u1", email: "e@x.com", name: "E", role: "editor", status: "active" },
          permissions,
          csrf_token: "csrf-1",
        });
      const key = `${method} ${url}`;
      if (key in answers) {
        const a = answers[key];
        return Response.json(Array.isArray(a) && key.startsWith("GET /api/videos") ? a.shift() : a);
      }
      return new Response(null, { status: 404 });
    }),
  );
  return calls;
}

function renderIt() {
  render(
    <SessionProvider>
      <Voice id="item1" />
    </SessionProvider>,
  );
}

describe("Voice", () => {
  it("waits for the approved script", async () => {
    stub({ "GET /api/videos/item1/audio": null, "GET /api/assets?usable=true&kind=music": [] });
    renderIt();
    expect(await screen.findByText(/once the script is approved/)).toBeTruthy();
  });

  it("makes a voice-over with the chosen music", async () => {
    const music = asset({ id: "m1", kind: "music", filename: "bed.m4a", mime: "audio/mp4", duration_ms: 90_000 });
    const calls = stub({
      "GET /api/videos/item1/audio": [state, { ...state, track: { ...track, status: "queued" } }],
      "GET /api/assets?usable=true&kind=music": [music],
      "POST /api/videos/item1/audio": { ...track, status: "queued" },
    });
    renderIt();
    expect(await screen.findByText("No voice-over yet.")).toBeTruthy();
    fireEvent.change(await screen.findByLabelText("Music"), { target: { value: "m1" } });
    fireEvent.click(screen.getByRole("button", { name: "Make the voice-over" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ music_asset_id: "m1", redo_scene: null });
    expect(await screen.findByText(/Waiting to start/)).toBeTruthy();
  });

  it("shows a finished track: loudness, scenes, what was said, and redo", async () => {
    const calls = stub({
      "GET /api/videos/item1/audio": [
        { ...state, track },
        { ...state, track },
      ],
      "GET /api/assets?usable=true&kind=music": [],
      "POST /api/videos/item1/audio": { ...track, id: "t2", status: "queued" },
    });
    renderIt();
    expect(await screen.findByText(/Loudness -14.1 LUFS, peak -1.2 dBTP: within target/)).toBeTruthy();
    expect(screen.getByText("Said as: Hello I S S.")).toBeTruthy();
    expect(screen.getByText(/2.3 s–4.2 s · reused/)).toBeTruthy();
    const audio = document.querySelector("audio");
    expect(audio?.getAttribute("src")).toBe("/api/audio/t1/voice");
    fireEvent.click(screen.getByRole("button", { name: "Redo scene 2" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ music_asset_id: null, redo_scene: 1 });
  });

  it("explains missing setup and a failure, and hides actions from viewers", async () => {
    stub(
      {
        "GET /api/videos/item1/audio": [
          {
            ...state,
            setup_problem: "FFmpeg isn't installed. On a Mac run `brew install ffmpeg`.",
            track: { ...track, status: "failed", error: "The voice failed." },
          },
        ],
        "GET /api/assets?usable=true&kind=music": [],
      },
      ["videos.view"],
    );
    renderIt();
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      expect.stringContaining("brew install ffmpeg"),
    );
    expect(screen.getByText(/Failed · The voice failed./)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Make/ })).toBeNull();
  });
});
