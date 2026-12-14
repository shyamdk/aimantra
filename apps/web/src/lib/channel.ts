/** The channel profile (F2) as the API sends it, and helpers for the form. */

export type Option = { value: string; label: string };
export type ChannelOptions = Record<"visual_style" | "caption_style" | "music_mood" | "font" | "status", Option[]>;

export type Channel = {
  id: string;
  name: string;
  niche: string;
  audience: string;
  tone: string;
  pillars: string[];
  banned_topics: string[];
  style_defaults: {
    visual_style: string;
    caption_style: string;
    colours: { primary: string; accent: string; background: string; text: string };
    fonts: { heading: string; body: string };
    music_mood: string;
    illustrated_style_prompt: string;
    watermark: string;
  };
  voice_id: string;
  pronunciations: { word: string; say: string }[];
  target_seconds: number;
  language: string;
  status: string;
  version: number;
  updated_at: string;
};

/** The body for PUT /api/channel: everything editable, plus the version the edit started from. */
export function toUpdate(c: Channel): Omit<Channel, "id" | "updated_at"> {
  const body: Partial<Channel> = { ...c };
  delete body.id;
  delete body.updated_at;
  return body as Omit<Channel, "id" | "updated_at">;
}

/** Text areas hold one item per line. */
export function linesToList(text: string): string[] {
  return text
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
}

export const COLOUR_KEYS = ["primary", "accent", "background", "text"] as const;
