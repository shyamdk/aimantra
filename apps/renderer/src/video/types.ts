/** The props a video is rendered from (props.json, written by the API: apps/api/.../render/props.py).
 * Field names are snake_case, as the API writes them. Media are storage keys under MEDIA_ROOT; the
 * renderer turns them into URLs on its own read-only media server (`media_base`, added at render time,
 * not part of the inputs hash). */
import type { Background, Expression, Motion, Pose, Prop } from "../catalog";

export type CaptionStyle = "word_highlight" | "bold_pop" | "minimal";

export type Theme = {
  primary: string;
  accent: string;
  background: string;
  text: string;
  heading: string; // font family, one of the bundled fonts (fonts.ts)
  body: string;
  caption_style: CaptionStyle;
  watermark: string;
};

export type Word = { w: string; s: number; e: number; scene: number };

export type Crop = { x: number; y: number; zoom: number };

export type SceneIn = {
  index: number;
  kind: string; // stick_scene | photo | illustration | one of the text visuals
  start_ms: number;
  end_ms: number;
  narration: string;
  on_screen_text: string | null;
  characters: { id: string; poses: Pose[]; expression: Expression }[];
  props: Prop[];
  background: Background | null;
  motion: Motion;
  emphasis: string[];
  picture: { src: string; crop: Crop; credit: string } | null;
};

export type VideoProps = {
  title: string;
  hook: string;
  duration_ms: number;
  theme: Theme;
  audio: string | null;
  words: Word[];
  scenes: SceneIn[];
  end_card: { title: string; subtitle: string };
  media_base?: string;
};

export const mediaUrl = (base: string | undefined, key: string) =>
  `${(base ?? "").replace(/\/$/, "")}/${key.split("/").map(encodeURIComponent).join("/")}`;
