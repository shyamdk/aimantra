import { describe, expect, it } from "vitest";

import { failedChecks, healthState } from "./health";

const checks = { database: { ok: true, detail: "reachable" }, renderer: { ok: false, detail: "unreachable" } };

describe("healthState", () => {
  it("is checking before the first answer", () => expect(healthState(null, null)).toBe("checking"));
  it("is down when the API gives no checks", () => expect(healthState(false, { status: "down" })).toBe("down"));
  it("is degraded when a check fails", () =>
    expect(healthState(false, { status: "degraded", checks })).toBe("degraded"));
  it("is ok only when the API says ok", () =>
    expect(healthState(true, { status: "ok", checks: { database: checks.database } })).toBe("ok"));
  it("lists the failing checks", () => expect(failedChecks({ checks })).toEqual(["renderer: unreachable"]));
});
