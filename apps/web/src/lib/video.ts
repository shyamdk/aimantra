/** Video render (F9): types and helpers for the Video tab. */

export type Check = { key: string; label: string; ok: boolean; value: string; expected: string; reason: string | null };

export type RenderStatus = "queued" | "rendering" | "checking" | "ready" | "failed";

export type Render = {
  id: string;
  number: number;
  version_id: string;
  version_number: number;
  status: RenderStatus;
  queue_position: number | null;
  inputs_hash: string;
  renderer_version: string;
  concurrency: number | null;
  sha256: string | null;
  bytes: number | null;
  duration_ms: number | null;
  render_ms: number | null;
  checks: Check[];
  checks_ok: boolean | null;
  error: string | null;
  has_file: boolean;
  created_by_name: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export type RenderBrief = {
  id: string;
  number: number;
  version_number: number;
  status: RenderStatus;
  checks_ok: boolean | null;
  render_ms: number | null;
  created_by_name: string;
  created_at: string;
};

export type VideoState = {
  version_id: string;
  version_number: number;
  can_render: boolean;
  why_not: string | null;
  setup_problem: string | null;
  target_seconds: number;
  render: Render | null;
  stale: boolean;
  history: RenderBrief[];
};

export const RENDER_POLL_MS = 3000;

export const isBusy = (s: RenderStatus | undefined) => s === "queued" || s === "rendering" || s === "checking";

const ORDINAL: Record<number, string> = { 1: "1st", 2: "2nd", 3: "3rd" };

/** What a render is doing, in words. */
export function renderStatus(r: Pick<Render, "status" | "queue_position" | "checks_ok">): string {
  switch (r.status) {
    case "queued":
      return r.queue_position && r.queue_position > 1
        ? `Waiting to render (${ORDINAL[r.queue_position] ?? `${r.queue_position}th`} in line)`
        : "Waiting to render (next)";
    case "rendering":
      return "Rendering";
    case "checking":
      return "Checking";
    case "failed":
      return "Failed";
    default:
      return r.checks_ok ? "Ready · every check passed" : "Ready · some checks failed";
  }
}

export function seconds(ms: number | null): string {
  return ms == null ? "–" : `${(ms / 1000).toFixed(1)} s`;
}
