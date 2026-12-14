import { describe, expect, it } from "vitest";

import { describeEvent, formatWhen, type ActivityEvent } from "@/lib/format";
import { afterSignOutUrl } from "@/lib/session";

const ev = (action: string, data: Record<string, unknown> = {}): ActivityEvent => ({
  id: "1",
  at: "2026-12-14T10:00:00Z",
  action,
  actor: null,
  subject_type: null,
  subject_id: null,
  data,
});

describe("describeEvent", () => {
  it("reads like a sentence", () => {
    expect(describeEvent(ev("invite.created", { email: "b@x.com", role: "reviewer" }))).toBe(
      "invited b@x.com as Reviewer",
    );
    expect(describeEvent(ev("auth.signin_refused", { email: "s@x.com", reason: "not_invited" }))).toBe(
      "refused sign-in for s@x.com (not invited)",
    );
    expect(describeEvent(ev("settings.approval_rule", { enabled: false }))).toContain("self-approval allowed");
    expect(describeEvent(ev("something.new"))).toBe("something.new");
  });

  it("describes trend source events", () => {
    expect(describeEvent(ev("source.fetch_requested", { name: "Phys.org" }))).toBe("asked to fetch Phys.org now");
    expect(describeEvent(ev("source.fetch_requested", { all: true, sources: 15 }))).toBe(
      "asked to fetch all 15 sources now",
    );
    expect(
      describeEvent(ev("source.updated", { name: "Nature", changes: { tier: { from: 2, to: 1 }, enabled: {} } })),
    ).toBe("changed the trend source Nature (tier, enabled)");
  });
});

describe("formatWhen", () => {
  it("uses Indian date order", () => expect(formatWhen("2026-12-14T10:00:00Z", "Asia/Kolkata")).toMatch(/14 Dec 2026/));
});

describe("afterSignOutUrl", () => {
  it("also signs out of Cloudflare on the tunnel address", () => {
    expect(afterSignOutUrl("localhost")).toBe("/signin");
    expect(afterSignOutUrl("studio.aimantra.net")).toBe("/cdn-cgi/access/logout");
  });
});
