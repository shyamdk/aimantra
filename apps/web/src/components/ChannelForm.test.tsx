import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Channel } from "@/lib/channel";

import { ChannelForm } from "./ChannelForm";
import { SessionProvider } from "./SessionProvider";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const channel: Channel = {
  id: "c1",
  name: "Test Channel",
  niche: "Things",
  audience: "People",
  tone: "Friendly",
  pillars: ["Space", "Oceans"],
  banned_topics: ["Politics"],
  style_defaults: {
    visual_style: "stick_figure",
    caption_style: "word_highlight",
    colours: { primary: "#ffcc00", accent: "#ff4f79", background: "#101828", text: "#ffffff" },
    fonts: { heading: "Inter", body: "Inter" },
    music_mood: "curious",
    illustrated_style_prompt: "",
    watermark: "TC",
  },
  voice_id: "",
  pronunciations: [{ word: "NASA", say: "na-sah" }],
  target_seconds: 60,
  language: "en",
  status: "draft",
  version: 3,
  updated_at: "2026-12-14T10:00:00Z",
};

const opt = (...v: string[]) => v.map((value) => ({ value, label: value }));
const options = {
  visual_style: opt("stick_figure", "photo_story"),
  caption_style: opt("word_highlight", "minimal"),
  music_mood: opt("curious", "none"),
  font: opt("Inter", "Poppins"),
  status: opt("draft", "active"),
};

type Call = { url: string; init?: RequestInit };

function stub(permissions: string[], put?: () => Response) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (url === "/api/me")
        return Response.json({
          user: { id: "u", email: "o@x.com", name: "O", role: "owner", status: "active" },
          permissions,
          csrf_token: "csrf-9",
        });
      if (url === "/api/channel/options") return Response.json(options);
      if (url === "/api/channel" && init?.method === "PUT")
        return put ? put() : Response.json({ ...channel, ...JSON.parse(String(init.body)), version: 4 });
      if (url === "/api/channel") return Response.json(channel);
      return new Response(null, { status: 404 });
    }),
  );
  return calls;
}

function renderForm() {
  render(
    <SessionProvider>
      <ChannelForm />
    </SessionProvider>,
  );
}

describe("ChannelForm", () => {
  it("edits and saves with the version it started from and the CSRF token", async () => {
    const calls = stub(["channel.view", "channel.manage"]);
    renderForm();
    const tone = await screen.findByLabelText(/^Tone/);
    await waitFor(() => expect(screen.getByRole("button", { name: "Save" })).toBeTruthy());
    fireEvent.change(tone, { target: { value: "Calm" } });
    fireEvent.change(screen.getByLabelText(/^Content pillars/), { target: { value: "Space\n\n Robots \n" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Saved"));
    const put = calls.find((c) => c.init?.method === "PUT")!;
    const body = JSON.parse(String(put.init?.body));
    expect(body.version).toBe(3);
    expect(body.tone).toBe("Calm");
    expect(body.pillars).toEqual(["Space", "Robots"]);
    expect(body.id).toBeUndefined();
    expect((put.init?.headers as Record<string, string>)["x-csrf-token"]).toBe("csrf-9");
    expect(screen.getByText(/version 4/)).toBeTruthy();
  });

  it("shows each validation error next to its field", async () => {
    stub(["channel.view", "channel.manage"], () =>
      Response.json(
        {
          detail: "target_seconds: too short",
          errors: [
            { field: "target_seconds", message: "Input should be greater than or equal to 15" },
            { field: "style_defaults.colours.primary", message: "must be a colour like #1a2b3c" },
          ],
        },
        { status: 422 },
      ),
    );
    renderForm();
    await screen.findByLabelText(/^Tone/);
    await waitFor(() => expect(screen.getByRole("button", { name: "Save" })).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText("Input should be greater than or equal to 15");
    expect(screen.getByText("must be a colour like #1a2b3c")).toBeTruthy();
    expect(screen.getAllByRole("alert")[0].textContent).toContain("Some fields need fixing");
  });

  it("offers a reload when someone else saved first", async () => {
    stub(["channel.view", "channel.manage"], () =>
      Response.json({ detail: "Someone saved the channel after you opened it.", code: "stale" }, { status: 409 }),
    );
    renderForm();
    await screen.findByLabelText(/^Tone/);
    await waitFor(() => expect(screen.getByRole("button", { name: "Save" })).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByRole("button", { name: "Reload" });
  });

  it("is read-only for people who can't manage the channel", async () => {
    stub(["channel.view"]);
    renderForm();
    const tone = (await screen.findByLabelText(/^Tone/)) as HTMLTextAreaElement;
    await screen.findByText(/Only the Owner can change it/);
    expect(tone.closest("fieldset")?.disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });
});
