import { describe, expect, it } from "vitest";

import { frameStyle, parseTags, sizeLabel } from "./assets";

describe("asset helpers", () => {
  it("cleans tags like the API", () => {
    expect(parseTags("Moon, #crater ,, moon,  Night   Sky")).toEqual(["moon", "crater", "night sky"]);
  });

  it("keeps the focus point in view when zooming", () => {
    expect(frameStyle({ x: 0.25, y: 0.6, zoom: 1.5 })).toEqual({
      objectPosition: "25% 60%",
      transform: "scale(1.5)",
      transformOrigin: "25% 60%",
    });
  });

  it("shows sizes people read", () => {
    expect(sizeLabel(512 * 1024)).toBe("512 KB");
    expect(sizeLabel(3.2 * 1024 * 1024)).toBe("3.2 MB");
  });
});
