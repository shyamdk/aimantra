/** The asset library (F7, music from F8): types and small helpers shared by the Assets page, the
 * Pictures tab and the Voice tab. */

import { apiUpload } from "@/lib/session";

export type Origin = "own" | "licensed" | "public_domain" | "generated";

export type Asset = {
  id: string;
  kind: string;
  mime: string;
  width: number | null;
  height: number | null;
  duration_ms?: number | null;
  bytes: number;
  filename: string;
  origin: Origin;
  licence: string;
  source_url: string | null;
  credit: string;
  tags: string[];
  description: string;
  safety_status: "pending" | "pass" | "review" | "cleared" | "block";
  safety_reason: string | null;
  provenance_ok: boolean;
  provenance_problem: string | null;
  usable: boolean;
  uploaded_by: string;
  uploaded_by_name: string;
  created_at: string;
  removed: boolean;
  used_in: number;
};

export type AssetMeta = {
  origin: Origin;
  licence: string;
  source_url: string | null;
  credit: string;
  tags: string[];
  description: string;
};

export type Crop = { x: number; y: number; zoom: number };

export type SceneVisual = {
  scene_index: number;
  style: string;
  narration: string;
  hint: string;
  needs_picture: boolean;
  asset: Asset | null;
  crop: Crop | null;
  can_make: boolean; // an illustrated scene: "Make picture" applies
  made: Picture[]; // newest first
};

/** One "Make picture" attempt (D34). */
export type Picture = {
  id: string;
  status: "queued" | "working" | "ready" | "failed";
  error: string | null;
  seconds: number | null;
  created_at: string;
  requested_by_name: string;
  asset: Asset | null;
};

export type MakeInfo = { enabled: boolean; problem: string | null; style: string };

export const PICTURE_STATUS: Record<Picture["status"], string> = {
  queued: "Waiting its turn…",
  working: "Drawing… (about 30 seconds)",
  ready: "Ready",
  failed: "Failed",
};

/** Something on the Pictures tab is still being drawn or checked, so it should look again soon. */
export function picturesBusy(v: Visuals): boolean {
  return v.scenes.some((s) =>
    (s.made ?? []).some((m) => m.status === "queued" || m.status === "working" || m.asset?.safety_status === "pending"),
  );
}

export type Visuals = {
  version_id: string;
  version_number: number;
  editable: boolean;
  why_not: string | null;
  scenes: SceneVisual[];
  prompt_asset_ids: string[];
  make?: MakeInfo | null;
};

export type Suggestion = { scene_index: number; asset: Asset; fit: number; reason: string };
export type SuggestResult = { suggestions: Suggestion[]; considered: number; cost_inr: number };

export const ORIGIN_LABEL: Record<Origin, string> = {
  own: "My own photo",
  licensed: "Licensed (stock or bought)",
  public_domain: "Public domain",
  generated: "AI-generated",
};

export const ORIGIN_HELP: Record<Origin, string> = {
  own: "Taken or made by someone on the team.",
  licensed: "Needs the licence name and a link or credit.",
  public_domain: "Needs a link to where it was found (for example NASA or Wikimedia Commons).",
  generated: "Needs the model and its terms in the licence field.",
};

export const SAFETY_LABEL: Record<Asset["safety_status"], string> = {
  pending: "Checking…",
  pass: "Checked",
  review: "Needs a person to look",
  cleared: "Cleared by a person",
  block: "Blocked",
};

export const DEFAULT_CROP: Crop = { x: 0.5, y: 0.5, zoom: 1 };

/** Split "moon, #crater ,, space" into clean tags (the API cleans them too). */
export function parseTags(raw: string): string[] {
  const out: string[] = [];
  for (const t of raw.split(",")) {
    const tag = t.trim().replace(/^#/, "").toLowerCase().replace(/\s+/g, " ");
    if (tag && !out.includes(tag)) out.push(tag);
  }
  return out;
}

/** The 9:16 window a picture is shown through, as CSS: the focus point stays in view at any zoom. */
export function frameStyle(crop: Crop): { objectPosition: string; transform: string; transformOrigin: string } {
  const x = `${Math.round(crop.x * 100)}%`;
  const y = `${Math.round(crop.y * 100)}%`;
  return { objectPosition: `${x} ${y}`, transform: `scale(${crop.zoom})`, transformOrigin: `${x} ${y}` };
}

export function sizeLabel(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.round(bytes / 1024)} KB`;
}

export async function uploadAsset(file: File, meta: Partial<AssetMeta> = {}): Promise<Asset> {
  const form = new FormData();
  form.append("file", file);
  form.append("origin", meta.origin ?? "own");
  if (meta.licence) form.append("licence", meta.licence);
  if (meta.source_url) form.append("source_url", meta.source_url);
  if (meta.credit) form.append("credit", meta.credit);
  if (meta.tags?.length) form.append("tags", meta.tags.join(","));
  if (meta.description) form.append("description", meta.description);
  return apiUpload<Asset>("/api/assets", form);
}

/** "2:05" for 125,000 ms. */
export function durationLabel(ms: number | null | undefined): string {
  if (ms == null) return "";
  const s = Math.round(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
