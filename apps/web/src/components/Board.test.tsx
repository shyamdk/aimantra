import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BOARD_POLL_MS, type BoardCard } from "@/lib/script";

import { Board } from "./Board";
import { SessionProvider } from "./SessionProvider";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const card = (over: Partial<BoardCard>): BoardCard => ({
  id: "i1",
  working_title: "Moon rover finds ice",
  status: "script_review",
  origin: "trend",
  assignee_id: "u1",
  assignee_name: "Ed",
  created_by_name: "Ed",
  updated_at: "2026-12-14T08:00:00Z",
  latest_version: 2,
  flags: 1,
  open_comments: 3,
  progress: {
    step: 2,
    steps: ["Research", "Script", "Review", "Pictures and voice", "Video", "Publish"],
    who: "you",
    text: "Your turn: read script v2, then approve it or send it back.",
    busy: false,
  },
  ...over,
});

describe("Board", () => {
  it("puts each video in its column with its assignee, version, flags and comments", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/me")
          return Response.json({
            user: { id: "u1", email: "e@x.com", name: "E", role: "editor", status: "active" },
            permissions: ["videos.view"],
            csrf_token: "c",
          });
        return Response.json([
          card({}),
          card({
            id: "i2",
            working_title: "Bees see colour",
            status: "research",
            assignee_id: "u2",
            assignee_name: "Rae",
            latest_version: null,
            flags: 0,
            open_comments: 0,
            progress: {
              step: 0,
              steps: ["Research"],
              who: "studio",
              text: "Queued for research (2nd in line).",
              busy: false,
            },
          }),
        ]);
      }),
    );
    render(
      <SessionProvider>
        <Board />
      </SessionProvider>,
    );
    const review = await screen.findByRole("region", { name: "Script review" });
    expect(review.textContent).toContain("Moon rover finds ice");
    expect(review.textContent).toContain("Assigned to Ed · script v2");
    expect(review.textContent).toContain("1 to check");
    expect(review.textContent).toContain("3 comments");
    expect(screen.getByRole("region", { name: "Research" }).textContent).toContain("Bees see colour");
    expect(screen.getByRole("link", { name: "Moon rover finds ice" }).getAttribute("href")).toBe("/videos/i1");
    expect(screen.getByLabelText("Your turn").textContent).toContain("approve it or send it back");
    expect(screen.getByLabelText("Studio is working").textContent).toContain("2nd in line");
    fireEvent.click(screen.getByLabelText("Only mine"));
    expect(screen.queryByText("Bees see colour")).toBeNull();
  });

  it("checks again while studio is working, and stops when it is done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let calls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/me")
          return Response.json({
            user: { id: "u1", email: "e@x.com", name: "E", role: "editor", status: "active" },
            permissions: ["videos.view"],
            csrf_token: "c",
          });
        calls += 1;
        const done = calls > 1;
        return Response.json([
          card({
            status: done ? "script_review" : "research",
            progress: {
              step: done ? 2 : 0,
              steps: ["Research", "Script", "Review"],
              who: done ? "others" : "studio",
              text: done ? "Waiting for Rae to approve it." : "Researching…",
              busy: !done,
            },
          }),
        ]);
      }),
    );
    render(
      <SessionProvider>
        <Board />
      </SessionProvider>,
    );
    expect((await screen.findByRole("region", { name: "Research" })).textContent).toContain("Researching…");
    await vi.advanceTimersByTimeAsync(BOARD_POLL_MS + 100);
    expect((await screen.findByRole("region", { name: "Script review" })).textContent).toContain("Waiting for Rae");
    await vi.advanceTimersByTimeAsync(BOARD_POLL_MS * 3);
    expect(calls).toBe(2); // nothing busy any more: no more checks
    vi.useRealTimers();
  });
});
