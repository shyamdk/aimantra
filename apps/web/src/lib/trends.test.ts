import { describe, expect, it } from "vitest";

import { pollLabel, queuedMessage } from "./trends";

describe("trends labels", () => {
  it("describes the polling interval", () => {
    expect([60, 120, 180, 1440, 90].map(pollLabel)).toEqual([
      "every hour",
      "every 2 hours",
      "every 3 hours",
      "once a day",
      "every 90 minutes",
    ]);
  });

  it("says what fetch-now did", () => {
    expect(queuedMessage({ queued: 1, already_queued: 0 })).toMatch(/^1 fetch queued\./);
    expect(queuedMessage({ queued: 14, already_queued: 1 })).toMatch(/^14 fetches queued, 1 already waiting\./);
    expect(queuedMessage({ queued: 0, already_queued: 0 })).toMatch(/^Nothing to fetch\./);
  });
});
