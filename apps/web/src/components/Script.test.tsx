import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Catalog, ScriptState, Storyboard, Version } from "@/lib/script";

import { Script } from "./Script";
import { SessionProvider } from "./SessionProvider";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const catalog: Catalog = {
  version: "1",
  styles: ["stick_figure", "photo_story", "illustrated", "kinetic_text"],
  poses: ["stand", "point", "wave"],
  expressions: ["neutral", "surprised"],
  props: ["moon", "rocket"],
  backgrounds: ["plain", "space"],
  motions: ["none", "slow_zoom_in"],
  text_visuals: ["text_burst", "big_number"],
};

const payload: Storyboard = {
  title: "The Moon mission",
  hook: "It launched in December.",
  target_seconds: 60,
  style: "stick_figure",
  scenes: [
    {
      index: 0,
      style: "stick_figure",
      narration: "It launched in December.",
      on_screen_text: null,
      claim_ids: ["c-1"],
      visual: {
        kind: "stick_scene",
        characters: [{ id: "a", poses: ["stand", "point"], expression: "surprised" }],
        props: ["moon"],
        background: "space",
        asset_hint: "",
        motion: "none",
        emphasis: [],
      },
    },
    {
      index: 1,
      style: "kinetic_text",
      narration: "Scientists found 3 craters.",
      on_screen_text: "3 craters",
      claim_ids: [],
      visual: {
        kind: "big_number",
        characters: [],
        props: [],
        background: null,
        asset_hint: "",
        motion: "none",
        emphasis: ["3"],
      },
    },
  ],
  platform_copy: {
    youtube: { title: "The Moon mission", description: "Sources: NASA.", tags: ["moon"] },
    instagram: { caption: "Moon", hashtags: ["#moon"] },
    facebook: { caption: "Moon" },
  },
  disclosures: { realistic_ai_imagery: false },
};

const version = (over: Partial<Version> = {}): Version => ({
  id: "v1",
  number: 1,
  parent_id: null,
  based_on_version_id: null,
  pack_id: "p1",
  payload,
  payload_hash: "a".repeat(64),
  change: "AI draft",
  model: "claude:claude-opus-5-5",
  prompt_version: "script_draft/v1",
  author_id: null,
  requested_by: "u-editor",
  author_name: "AI (asked by Ed)",
  created_at: "2026-12-14T08:00:00Z",
  flags: [{ kind: "unsupported", scene: 1, message: "Sounds factual but isn't linked to a claim." }],
  safety_status: "pass",
  safety_reason: "Fine.",
  cost_inr: "9.80",
  estimated_seconds: 3.6,
  approval: null,
  is_latest: true,
  ...over,
});

const state = (over: Partial<ScriptState> = {}): ScriptState => ({
  status: "script_review",
  drafting: false,
  draft_error: null,
  can_draft: true,
  versions: [
    {
      id: "v1",
      number: 1,
      change: "AI draft",
      author_name: "AI (asked by Ed)",
      created_at: "2026-12-14T08:00:00Z",
      approval: null,
    },
  ],
  latest: version(),
  claims: { "c-1": { position: 1, ref: "c1", text: "The mission launched on 1 December 2026.", status: "verified" } },
  comments: [],
  approval_rule: true,
  ...over,
});

type Call = { url: string; method: string; body: unknown };

function stub(userId: string, permissions: string[], answers: Record<string, unknown>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      if (url === "/api/me")
        return Response.json({
          user: { id: userId, email: "e@x.com", name: "E", role: "editor", status: "active" },
          permissions,
          csrf_token: "csrf-1",
        });
      if (url === "/api/catalog") return Response.json(catalog);
      const key = `${method} ${url}`;
      if (key in answers) return Response.json(answers[key], { status: method === "POST" ? 201 : 200 });
      return new Response(null, { status: 404 });
    }),
  );
  return calls;
}

function renderIt() {
  render(
    <SessionProvider>
      <Script id="item1" />
    </SessionProvider>,
  );
}

describe("Script", () => {
  it("shows the storyboard with its checks and the claims behind each scene", async () => {
    stub("u-editor", ["scripts.edit"], { "GET /api/videos/item1/script": state() });
    renderIt();
    expect((await screen.findAllByLabelText("Narration"))[0]).toHaveProperty("value", "It launched in December.");
    expect(screen.getByText(/Sounds factual but isn't linked to a claim/)).toBeTruthy();
    const claim = screen.getAllByText("The mission launched on 1 December 2026.")[0].closest("label")!;
    expect((claim.querySelector("input") as HTMLInputElement).checked).toBe(true);
    expect(screen.getByText(/AI cost ₹9\.80/)).toBeTruthy();
  });

  it("saves an edit as a new version based on the one opened, and warns when someone saved meanwhile", async () => {
    const calls = stub("u-editor", ["scripts.edit"], {
      "GET /api/videos/item1/script": state(),
      "POST /api/videos/item1/versions": {
        version: version({ id: "v3", number: 3 }),
        stale: true,
        others_changes: [
          { path: "scenes[1].narration", before: "Scientists found 3 craters.", after: "Three craters." },
        ],
      },
    });
    renderIt();
    const narration = (await screen.findAllByLabelText("Narration"))[1];
    fireEvent.change(narration, { target: { value: "Researchers counted 3 craters." } });
    fireEvent.change(screen.getByLabelText("What you changed"), { target: { value: "clearer" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as v2" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/videos/item1/versions")).toBe(true));
    const sent = calls.find((c) => c.url === "/api/videos/item1/versions")?.body as {
      payload: Storyboard;
      based_on_version_id: string;
      change: string;
    };
    expect(sent.based_on_version_id).toBe("v1");
    expect(sent.change).toBe("clearer");
    expect(sent.payload.scenes[1].narration).toBe("Researchers counted 3 craters.");
    const alert = await screen.findByText(/someone else saved a version/);
    expect(alert.closest("div")?.textContent).toContain("Scene 2 · narration");
  });

  it("lets a reviewer approve the exact version, but not one they asked for", async () => {
    const calls = stub("u-rev", ["scripts.edit", "scripts.approve"], {
      "GET /api/videos/item1/script": state(),
      "POST /api/versions/v1/approve": state({ status: "production" }),
    });
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Approve v1" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/versions/v1/approve")).toBe(true));
    expect(calls.find((c) => c.url === "/api/versions/v1/approve")?.body).toEqual({
      payload_hash: "a".repeat(64),
      notes: "",
    });
    cleanup();
    stub("u-editor", ["scripts.edit", "scripts.approve"], { "GET /api/videos/item1/script": state() });
    renderIt();
    expect(await screen.findByText(/someone else on the team must approve it/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve v1" })).toBeNull();
  });

  it("asks the AI to rewrite one scene", async () => {
    const calls = stub("u-editor", ["scripts.edit"], {
      "GET /api/videos/item1/script": state(),
      "POST /api/videos/item1/rewrite-scene": {
        version: version({ id: "v2", number: 2 }),
        stale: false,
        others_changes: [],
      },
    });
    renderIt();
    fireEvent.change(await screen.findByLabelText("What to change in scene 2"), { target: { value: "Simpler" } });
    fireEvent.click(screen.getByRole("button", { name: "Rewrite scene 2" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/videos/item1/rewrite-scene")).toBe(true));
    expect(calls.find((c) => c.url === "/api/videos/item1/rewrite-scene")?.body).toEqual({
      based_on_version_id: "v1",
      scene_index: 1,
      request: "Simpler",
    });
  });

  it("is read-only without the edit permission and offers the draft when there is none", async () => {
    stub("u-x", [], { "GET /api/videos/item1/script": state() });
    renderIt();
    const field = (await screen.findAllByLabelText("Narration"))[0];
    expect((field as HTMLTextAreaElement).disabled).toBe(true);
    cleanup();
    const calls = stub("u-editor", ["scripts.edit"], {
      "GET /api/videos/item1/script": state({ latest: null, versions: [], status: "research" }),
      "POST /api/videos/item1/script/draft": state({ latest: null, versions: [], drafting: true }),
    });
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Write the draft" }));
    expect(await screen.findByText(/The AI is writing the draft/)).toBeTruthy();
    expect(calls.some((c) => c.url === "/api/videos/item1/script/draft" && c.method === "POST")).toBe(true);
  });
});
