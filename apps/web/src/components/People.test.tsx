import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { People } from "./People";
import { SessionProvider } from "./SessionProvider";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const owner = {
  id: "u1",
  email: "o@example.com",
  name: "Owner One",
  avatar_url: null,
  role: "owner",
  status: "active",
  last_seen_at: null,
  created_at: "2026-12-14T10:00:00Z",
};

function stubApi(permissions: string[]) {
  const calls: { url: string; init?: RequestInit }[] = [];
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    if (url === "/api/me") return Response.json({ user: owner, permissions, csrf_token: "csrf-1" });
    if (url === "/api/people") return Response.json({ users: [owner], invites: [] });
    if (url === "/api/invites") return Response.json({}, { status: 201 });
    return new Response(null, { status: 404 });
  });
  vi.stubGlobal("fetch", fetch);
  return calls;
}

describe("People", () => {
  it("invites by Google email and role, sending the CSRF token", async () => {
    const calls = stubApi(["team.manage", "self"]);
    render(
      <SessionProvider>
        <People />
      </SessionProvider>,
    );
    await screen.findByText("Owner One");
    fireEvent.change(screen.getByLabelText("Google email"), { target: { value: "b@example.com" } });
    fireEvent.change(screen.getByLabelText("Role"), { target: { value: "reviewer" } });
    fireEvent.click(screen.getByRole("button", { name: "Invite" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Invited b@example.com"));
    const post = calls.find((c) => c.url === "/api/invites")!;
    expect(post.init?.method).toBe("POST");
    expect((post.init?.headers as Record<string, string>)["x-csrf-token"]).toBe("csrf-1");
    expect(JSON.parse(String(post.init?.body))).toEqual({ email: "b@example.com", role: "reviewer" });
    expect(screen.getByText("you")).toBeTruthy(); // no disable button on your own row
  });

  it("tells non-Owners they can't manage people", async () => {
    const calls = stubApi(["self", "activity.view"]);
    render(
      <SessionProvider>
        <People />
      </SessionProvider>,
    );
    await screen.findByText("Only the Owner can manage people.");
    expect(calls.some((c) => c.url === "/api/people")).toBe(false);
  });
});
