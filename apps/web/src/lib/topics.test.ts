import { describe, expect, it } from "vitest";

import { capUsed, formatInr, parseLinks, parseQuestions, percent } from "@/lib/topics";

describe("topics helpers", () => {
  it("shows rupees with paise for AI costs and whole rupees for budgets", () => {
    expect(formatInr("0.0180")).toBe("₹0.02");
    expect(formatInr("0.0040")).toBe("₹0.0040");
    expect(formatInr(0)).toBe("₹0.00");
    expect(formatInr(2000, false)).toBe("₹2,000");
    expect(formatInr("x")).toBe("₹—");
  });

  it("says when a score part has no data", () => {
    expect(percent(0.734)).toBe("73");
    expect(percent(null)).toBe("no data");
    expect(percent(undefined)).toBe("no data");
  });

  it("parses links and questions", () => {
    expect(parseLinks(" https://a.example\nhttps://b.example  https://c.example ")).toEqual([
      "https://a.example",
      "https://b.example",
      "https://c.example",
    ]);
    expect(parseQuestions("What?\n\n  Why? \n")).toEqual(["What?", "Why?"]);
  });

  it("works out how much of the cap is used", () => {
    expect(capUsed({ month_spend_inr: "500", monthly_cap_inr: 2000 })).toBe(25);
    expect(capUsed({ month_spend_inr: "2500", monthly_cap_inr: 2000 })).toBe(100);
    expect(capUsed({ month_spend_inr: "0", monthly_cap_inr: 0 })).toBe(100);
  });
});
