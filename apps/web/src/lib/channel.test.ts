import { describe, expect, it } from "vitest";

import { linesToList } from "@/lib/channel";

describe("linesToList", () => {
  it("keeps one trimmed item per non-empty line", () => {
    expect(linesToList(" Space \n\nOceans\n  \n")).toEqual(["Space", "Oceans"]);
  });
});
