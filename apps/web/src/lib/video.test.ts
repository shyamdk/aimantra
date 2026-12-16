import { describe, expect, it } from "vitest";

import { isBusy, renderStatus, seconds } from "./video";

describe("video", () => {
  it("says what a render is doing", () => {
    expect(renderStatus({ status: "queued", queue_position: 1, checks_ok: null })).toBe("Waiting to render (next)");
    expect(renderStatus({ status: "queued", queue_position: 3, checks_ok: null })).toBe(
      "Waiting to render (3rd in line)",
    );
    expect(renderStatus({ status: "ready", queue_position: null, checks_ok: true })).toBe("Ready · every check passed");
    expect(renderStatus({ status: "ready", queue_position: null, checks_ok: false })).toBe(
      "Ready · some checks failed",
    );
    expect(isBusy("checking")).toBe(true);
    expect(isBusy("failed")).toBe(false);
    expect(seconds(14_250)).toBe("14.3 s");
  });
});
