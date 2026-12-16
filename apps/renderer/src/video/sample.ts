/** A short video that needs no media files: the default props in Remotion Studio, and the renderer's
 * determinism test. One scene of each kind of drawing. */
import type { VideoProps } from "./types";

const scene = (
  index: number,
  kind: string,
  start: number,
  end: number,
  extra: Partial<VideoProps["scenes"][number]> = {},
) => ({
  index,
  kind,
  start_ms: start,
  end_ms: end,
  narration: "",
  on_screen_text: null,
  characters: [],
  props: [],
  background: null,
  motion: "none" as const,
  emphasis: [],
  picture: null,
  ...extra,
});

const words = (text: string, scene: number, from: number) =>
  text.split(" ").map((w, i) => ({ w, s: from + i * 420, e: from + i * 420 + 360, scene }));

export const SAMPLE: VideoProps = {
  title: "Why do astronauts get taller?",
  hook: "Astronauts come home taller?!",
  duration_ms: 6000,
  theme: {
    primary: "#ffcc00",
    accent: "#ff4f79",
    background: "#101828",
    text: "#ffffff",
    heading: "Bebas Neue",
    body: "Inter",
    caption_style: "word_highlight",
    watermark: "Wait, What?!",
  },
  audio: null,
  words: [
    ...words("Astronauts come back up to five centimetres taller.", 0, 200),
    ...words("Gravity squeezes your spine all day.", 1, 3200),
  ],
  scenes: [
    scene(0, "stick_scene", 0, 3000, {
      narration: "Astronauts come back up to five centimetres taller.",
      characters: [
        { id: "a", poses: ["stand", "surprised"], expression: "surprised" },
        { id: "b", poses: ["think", "point"], expression: "confused" },
      ],
      props: ["rocket", "ruler"],
      background: "space",
    }),
    scene(1, "big_number", 3000, 6000, { on_screen_text: "5 cm taller", emphasis: ["5 cm"] }),
  ],
  end_card: { title: "Wait, What?!", subtitle: "Follow for more" },
};
