import { describe, expect, it } from "vitest";

import { describePath, estimateSeconds, splitList, type Storyboard, visualFor } from "./script";

const blank = {
  kind: "stick_scene",
  characters: [{ id: "a", poses: ["stand"], expression: "neutral" }],
  props: ["moon"],
  background: "space",
  asset_hint: "",
  motion: "none",
  emphasis: [],
};
const catalog = { text_visuals: ["text_burst", "big_number"] };

describe("script helpers", () => {
  it("gives a scene the visual its new style needs", () => {
    expect(visualFor("stick_figure", blank, catalog)).toBe(blank);
    expect(visualFor("photo_story", blank, catalog)).toMatchObject({
      kind: "photo",
      characters: [],
      motion: "slow_zoom_in",
    });
    expect(visualFor("kinetic_text", blank, catalog).kind).toBe("text_burst");
    const back = visualFor("stick_figure", { ...blank, kind: "photo", characters: [] }, catalog);
    expect(back.kind).toBe("stick_scene");
    expect(back.characters).toHaveLength(1);
  });

  it("estimates narration at 2.0 words a second", () => {
    const sb = { scenes: [{ narration: "one two three four five" }, { narration: " six  seven eight nine ten " }] };
    expect(estimateSeconds(sb as unknown as Storyboard)).toBe(5);
  });

  it("reads lists and describes changed fields", () => {
    expect(splitList(" stand, point ,, wave ")).toEqual(["stand", "point", "wave"]);
    expect(describePath("scenes[2].narration")).toBe("Scene 3 · narration");
    expect(describePath("scenes[0].visual.characters[0].poses")).toBe("Scene 1 · visual · characters[0] · poses");
    expect(describePath("platform_copy.youtube.title")).toBe("platform copy · youtube · title");
  });
});
