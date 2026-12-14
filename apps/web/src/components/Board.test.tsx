import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { BoardCard } from "@/lib/script";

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
    fireEvent.click(screen.getByLabelText("Only mine"));
    expect(screen.queryByText("Bees see colour")).toBeNull();
  });
});
