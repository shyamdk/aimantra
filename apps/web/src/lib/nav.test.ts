import { describe, expect, it } from "vitest";

import { NAV, visibleNav } from "@/lib/nav";

describe("navigation", () => {
  it("has the F0 sections plus Activity and People (F1), in order", () =>
    expect(NAV.map((n) => n.label)).toEqual([
      "Topics",
      "Videos",
      "Assets",
      "Results",
      "Activity",
      "People",
      "Settings",
    ]));

  it("shows People only to someone who can manage the team", () => {
    const owner = visibleNav(() => true).map((n) => n.label);
    const editor = visibleNav((p) => p !== "team.manage").map((n) => n.label);
    expect(owner).toContain("People");
    expect(editor).not.toContain("People");
    expect(editor).toContain("Activity");
  });
});
