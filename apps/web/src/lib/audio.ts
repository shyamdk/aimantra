/** Voice and audio (F8): types and helpers for the Voice tab. */

export type Word = { w: string; s: number; e: number; scene: number };

export type TrackScene = {
  index: number;
  text: string;
  spoken: string;
  start_ms: number;
  end_ms: number;
  characters: number;
  new: boolean;
};

export type Track = {
  id: string;
  number: number;
  version_id: string;
  status: "queued" | "working" | "ready" | "failed";
  provider: string;
  voice_id: string;
  voice_label: string;
  redo_scene: number | null;
  music_asset_id: string | null;
  music_name: string | null;
  duration_ms: number | null;
  lufs: number | null;
  true_peak: number | null;
  mix_lufs: number | null;
  mix_true_peak: number | null;
  loudness_ok: boolean | null;
  has_mix: boolean;
  scenes: TrackScene[];
  words: Word[];
  cost_inr: number;
  error: string | null;
  created_by: string;
  created_by_name: string;
  created_at: string;
  finished_at: string | null;
};

export type TrackBrief = {
  id: string;
  number: number;
  version_number: number;
  status: Track["status"];
  voice_label: string;
  redo_scene: number | null;
  music_name: string | null;
  cost_inr: number;
  created_by_name: string;
  created_at: string;
};

export type AudioState = {
  version_id: string;
  version_number: number;
  editable: boolean;
  why_not: string | null;
  voice_id: string;
  voice_label: string;
  voice_paid: boolean;
  setup_problem: string | null;
  scenes: { index: number; narration: string; spoken: string }[];
  track: Track | null;
  history: TrackBrief[];
  target_lufs: number;
  tolerance: number;
  target_seconds: number;
};

export type Voice = { id: string; name: string; accent: string; gender: string; paid: boolean };

export const STATUS_LABEL: Record<Track["status"], string> = {
  queued: "Waiting to start",
  working: "Being made",
  ready: "Ready",
  failed: "Failed",
};

/** The word being spoken at `ms`, or -1 (captions preview). */
export function wordAt(words: Word[], ms: number): number {
  let lo = 0;
  let hi = words.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (words[mid].e <= ms) lo = mid + 1;
    else if (words[mid].s > ms) hi = mid - 1;
    else return mid;
  }
  return -1;
}

/** "62.4 s" */
export function seconds(ms: number | null | undefined): string {
  return ms == null ? "" : `${(ms / 1000).toFixed(1)} s`;
}

export function voiceLabel(v: Voice): string {
  return `${v.name} (${v.accent} ${v.gender}${v.paid ? ", ElevenLabs, paid" : ", Kokoro, free"})`;
}

/** Why the voice-over's length would fail the render check (±10 % of the target), or null. */
export function lengthProblem(durationMs: number | null, targetSeconds: number): string | null {
  if (durationMs == null) return null;
  const secs = durationMs / 1000;
  if (Math.abs(secs - targetSeconds) <= targetSeconds * 0.1) return null;
  return `The voice-over is ${secs.toFixed(0)} s for a ${targetSeconds} s target; the video check allows ±10 %. ${
    secs > targetSeconds ? "Shorten the script" : "Lengthen the script"
  } and make it again.`;
}
