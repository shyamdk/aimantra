import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Asset } from "@/lib/assets";
import { asset } from "@/test/assetFixture";

import { Assets } from "./Assets";
import { SessionProvider } from "./SessionProvider";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

type Call = { url: string; method: string; body: unknown };

function stub(role: string, permissions: string[], list: Asset[]) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ url, method, body: init?.body });
      if (url === "/api/me")
        return Response.json({
          user: { id: "u1", email: "e@x.com", name: "E", role, status: "active" },
          permissions,
          csrf_token: "csrf-1",
        });
      if (url.startsWith("/api/assets?")) return Response.json(list);
      if (method === "POST" && url === "/api/assets") return Response.json(asset({ id: "new" }), { status: 201 });
      if (method === "POST" && url.endsWith("/clear"))
        return Response.json(asset({ id: "a2", safety_status: "cleared", usable: true }));
      return new Response(null, { status: 404 });
    }),
  );
  return calls;
}

function renderIt() {
  render(
    <SessionProvider>
      <Assets />
    </SessionProvider>,
  );
}

describe("Assets", () => {
  it("lists pictures with their check and source status", async () => {
    stub(
      "editor",
      ["assets.view", "assets.edit"],
      [
        asset({}),
        asset({
          id: "a2",
          description: "Stock telescope",
          origin: "licensed",
          licence: "",
          provenance_ok: false,
          provenance_problem: "A licensed image needs the licence.",
          usable: false,
        }),
        asset({ id: "a3", description: "Graphic", safety_status: "block", usable: false }),
      ],
    );
    renderIt();
    expect(await screen.findByText("A cratered Moon")).toBeTruthy();
    expect(screen.getByText(/source details missing/)).toBeTruthy();
    expect(screen.getByText("Blocked")).toBeTruthy();
    // a blocked picture is blurred, not shown plainly
    expect(screen.getByAltText("Graphic").className).toContain("blur-md");
    fireEvent.click(screen.getByText("Stock telescope"));
    expect(await screen.findByText("A licensed image needs the licence.")).toBeTruthy();
  });

  it("uploads with the source details as a form", async () => {
    const calls = stub("editor", ["assets.view", "assets.edit"], []);
    renderIt();
    expect(await screen.findByText(/Nothing here yet/)).toBeTruthy();
    const file = new File([new Uint8Array([1, 2, 3])], "crater.jpg", { type: "image/jpeg" });
    fireEvent.change(screen.getByLabelText(/^Pictures/), { target: { files: [file] } });
    fireEvent.change(screen.getByLabelText(/^Tags/), { target: { value: "moon, #crater" } });
    fireEvent.click(screen.getByRole("button", { name: "Upload" }));
    await waitFor(() => expect(screen.getByText(/crater.jpg: uploaded/)).toBeTruthy());
    const post = calls.find((c) => c.method === "POST" && c.url === "/api/assets");
    const form = post?.body as FormData;
    expect(form.get("origin")).toBe("own");
    expect(form.get("tags")).toBe("moon,crater");
    expect((form.get("file") as File).name).toBe("crater.jpg");
  });

  it("lets a reviewer clear a picture the check flagged, with a note", async () => {
    const flagged = asset({ id: "a2", description: "Crowd", safety_status: "review", usable: false });
    const calls = stub("reviewer", ["assets.view", "assets.edit", "assets.clear"], [flagged]);
    renderIt();
    fireEvent.click(await screen.findByText("Crowd"));
    const allow = screen.getByRole("button", { name: "Allow this picture" }) as HTMLButtonElement;
    expect(allow.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("What did you check?"), { target: { value: "No faces stand out." } });
    fireEvent.click(allow);
    await waitFor(() => expect(calls.some((c) => c.url === "/api/assets/a2/clear")).toBe(true));
    const body = calls.find((c) => c.url === "/api/assets/a2/clear")?.body;
    expect(JSON.parse(String(body))).toEqual({ note: "No faces stand out." });
  });

  it("hides upload and clearing from people who can't", async () => {
    stub("editor", ["assets.view"], [asset({ safety_status: "review" })]);
    renderIt();
    fireEvent.click(await screen.findByText("A cratered Moon"));
    expect(screen.queryByText("Upload pictures or music")).toBeNull();
    expect(screen.queryByRole("button", { name: "Allow this picture" })).toBeNull();
  });

  it("shows music with its length and a player, filtered by kind", async () => {
    const calls = stub(
      "editor",
      ["assets.view", "assets.edit"],
      [
        asset({
          id: "m1",
          kind: "music",
          mime: "audio/mp4",
          width: null,
          height: null,
          duration_ms: 125_000,
          filename: "bed.m4a",
          description: "Calm bed",
          safety_status: "review",
          usable: false,
          used_in: 2,
        }),
      ],
    );
    renderIt();
    expect(await screen.findByText("Music · 2:05")).toBeTruthy();
    expect(screen.getByText(/in 2 voice-overs/)).toBeTruthy();
    fireEvent.click(screen.getByText("Calm bed"));
    expect(document.querySelector("audio")?.getAttribute("src")).toBe("/api/assets/m1/file");
    fireEvent.change(screen.getByLabelText("Kind"), { target: { value: "music" } });
    await waitFor(() => expect(calls.some((c) => c.url.includes("kind=music"))).toBe(true));
  });
});
