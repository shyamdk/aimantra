import { describe, expect, it } from "vitest";

import { durationLabel } from "./assets";
import { lengthProblem, seconds, voiceLabel, wordAt } from "./audio";

describe("audio helpers", () => {
  const words = [
    { w: "a", s: 100, e: 300, scene: 0 },
    { w: "b", s: 350, e: 600, scene: 0 },
    { w: "c", s: 900, e: 1200, scene: 1 },
  ];

  it("finds the word being spoken for the caption preview", () => {
    expect(wordAt(words, 50)).toBe(-1);
    expect(wordAt(words, 100)).toBe(0);
    expect(wordAt(words, 320)).toBe(-1); // between words
    expect(wordAt(words, 599)).toBe(1);
    expect(wordAt(words, 1100)).toBe(2);
    expect(wordAt([], 10)).toBe(-1);
  });

  it("labels times and voices", () => {
    expect(seconds(62_400)).toBe("62.4 s");
    expect(durationLabel(125_000)).toBe("2:05");
    expect(
      voiceLabel({ id: "kokoro:af_heart", name: "Heart", accent: "American", gender: "female", paid: false }),
    ).toBe("Heart (American female, Kokoro, free)");
  });

  it("warns when the voice-over would fail the length check", () => {
    expect(lengthProblem(64_000, 60)).toBeNull();
    expect(lengthProblem(79_100, 60)).toMatch(/^The voice-over is 79 s for a 60 s target.*Shorten the script/);
    expect(lengthProblem(50_000, 60)).toMatch(/Lengthen the script/);
    expect(lengthProblem(null, 60)).toBeNull();
  });
});
