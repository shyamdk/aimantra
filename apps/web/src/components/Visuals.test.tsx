import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SceneVisual, Visuals as VisualsData } from "@/lib/assets";
import { asset } from "@/test/assetFixture";

import { SessionProvider } from "./SessionProvider";
import { Visuals } from "./Visuals";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function scene(p: Partial<SceneVisual>): SceneVisual {
  return {
    scene_index: 0,
    style: "stick_figure",
    narration: "It launched.",
    hint: "",
    needs_picture: false,
    asset: null,
    crop: null,
    ...p,
  };
}

const visuals: VisualsData = {
  version_id: "v1",
  version_number: 2,
  editable: true,
  why_not: null,
  prompt_asset_ids: [],
  scenes: [
    scene({}),
    scene({
      scene_index: 2,
      style: "photo_story",
      narration: "Scientists found craters.",
      hint: "a crater",
      needs_picture: true,
    }),
  ],
};

type Call = { url: string; method: string; body: unknown };

function stub(answers: Record<string, unknown>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      if (url === "/api/me")
        return Response.json({
          user: { id: "u1", email: "e@x.com", name: "E", role: "editor", status: "active" },
          permissions: ["assets.view", "assets.edit"],
          csrf_token: "csrf-1",
        });
      const key = `${method} ${url}`;
      if (key in answers) return Response.json(answers[key]);
      return new Response(null, { status: 404 });
    }),
  );
  return calls;
}

function renderIt() {
  render(
    <SessionProvider>
      <Visuals id="item1" />
    </SessionProvider>,
  );
}

describe("Visuals", () => {
  it("waits for the approved script", async () => {
    stub({ "GET /api/videos/item1/visuals": null, "GET /api/assets?usable=true&kind=image": [] });
    renderIt();
    expect(await screen.findByText(/once the script is approved/)).toBeTruthy();
  });

  it("shows AI suggestions with reasons and uses one", async () => {
    const pick = asset({ id: "a7", description: "Crater close-up" });
    const after = {
      ...visuals,
      scenes: [visuals.scenes[0], { ...visuals.scenes[1], asset: pick, crop: { x: 0.5, y: 0.5, zoom: 1 } }],
    };
    const calls = stub({
      "GET /api/videos/item1/visuals": visuals,
      "GET /api/assets?usable=true&kind=image": [pick],
      "POST /api/videos/item1/suggest-pictures": {
        considered: 1,
        cost_inr: 0.04,
        suggestions: [{ scene_index: 2, asset: pick, fit: 4, reason: "Shows a crater, as the line says." }],
      },
      "PUT /api/videos/item1/scenes/2/picture": after,
    });
    renderIt();
    expect(await screen.findByText("Scene 3")).toBeTruthy();
    expect(screen.queryByText("Scene 1")).toBeNull(); // the stick-figure scene takes no picture
    expect(screen.getByText("Should show: a crater")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Suggest pictures" }));
    expect(await screen.findByText("Fit 4/5: Shows a crater, as the line says.")).toBeTruthy();
    expect(screen.getByText(/Looked at 1 picture; 1 suggestion \(AI cost ₹0.04\)/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Use this" }));
    await waitFor(() => expect(screen.getByAltText("9:16 preview")).toBeTruthy());
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.body).toEqual({ asset_id: "a7", crop: { x: 0.5, y: 0.5, zoom: 1 } });
  });

  it("is read-only once the video has moved on", async () => {
    stub({
      "GET /api/videos/item1/visuals": {
        ...visuals,
        editable: false,
        why_not: "Pictures can be changed only while the video is in Production.",
      },
      "GET /api/assets?usable=true&kind=image": [],
    });
    renderIt();
    expect(await screen.findByText(/only while the video is in Production/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Suggest pictures" })).toBeNull();
  });
});
