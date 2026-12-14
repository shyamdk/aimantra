import { describe, expect, it } from "vitest";

import { expectedStatus, hostOf, parseSources, sourcesText } from "./research";

describe("research helpers", () => {
  it("previews a claim's status the way the API decides it", () => {
    expect(expectedStatus(["https://www.nasa.gov/a"], false)).toBe("single_source");
    expect(expectedStatus(["https://www.nasa.gov/a", "https://nasa.gov/b"], false)).toBe("single_source");
    expect(expectedStatus(["https://nasa.gov/a", "https://bbc.co.uk/b"], false)).toBe("verified");
    expect(expectedStatus(["https://nasa.gov/a", "not a url"], false)).toBe("single_source");
    expect(expectedStatus(["https://nasa.gov/a"], true)).toBe("disputed");
  });

  it("reads sources one per line with an optional quote", () => {
    const parsed = parseSources("https://a.example/x | it weighs 450 kg\n\n  https://b.example/y  ");
    expect(parsed).toEqual([
      { url: "https://a.example/x", quote: "it weighs 450 kg" },
      { url: "https://b.example/y", quote: "" },
    ]);
    const back = sourcesText([
      { id: "1", url: "https://a.example/x", publisher: "", published_at: null, quote: "q | with bar" },
      { id: "2", url: "https://b.example/y", publisher: "", published_at: null, quote: "" },
    ]);
    expect(back).toBe("https://a.example/x | q | with bar\nhttps://b.example/y");
    expect(parseSources(back)[0].quote).toBe("q | with bar");
  });

  it("shows a host for a link", () => {
    expect(hostOf("https://www.bbc.co.uk/news/1")).toBe("bbc.co.uk");
    expect(hostOf("nonsense")).toBe("nonsense");
  });
});
