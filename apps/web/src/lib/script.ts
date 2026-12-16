/** Scripts and storyboards (F6): types, labels and small helpers for the board and the script editor. */

/** What the renderer can draw (GET /api/catalog): the only choices the editor offers. */
export type Catalog = {
  version: string;
  styles: string[];
  poses: string[];
  expressions: string[];
  props: string[];
  backgrounds: string[];
  motions: string[];
  text_visuals: string[];
};
export type Style = string;

export type Character = { id: string; poses: string[]; expression: string };
export type Visual = {
  kind: string;
  characters: Character[];
  props: string[];
  background: string | null;
  asset_hint: string;
  motion: string;
  emphasis: string[];
};
export type Scene = {
  index: number;
  style: Style;
  narration: string;
  on_screen_text: string | null;
  claim_ids: string[];
  visual: Visual;
};
export type Storyboard = {
  title: string;
  hook: string;
  target_seconds: number;
  style: Style;
  scenes: Scene[];
  platform_copy: {
    youtube: { title: string; description: string; tags: string[] };
    instagram: { caption: string; hashtags: string[] };
    facebook: { caption: string };
  };
  disclosures: { realistic_ai_imagery: boolean };
};

export type Flag = { kind: string; scene: number | null; message: string };
export type Approval = {
  id: string;
  decision: "approved" | "rejected";
  notes: string;
  decided_by: string;
  decided_by_name: string;
  decided_at: string;
  self_approval: boolean;
  subject_hash: string;
};
export type Version = {
  id: string;
  number: number;
  parent_id: string | null;
  based_on_version_id: string | null;
  pack_id: string | null;
  payload: Storyboard;
  payload_hash: string;
  change: string;
  model: string;
  prompt_version: string;
  author_id: string | null;
  requested_by: string;
  author_name: string;
  created_at: string;
  flags: Flag[];
  safety_status: "pass" | "review" | "block" | null;
  safety_reason: string | null;
  cost_inr: string;
  estimated_seconds: number;
  approval: Approval | null;
  is_latest: boolean;
};
export type VersionSummary = {
  id: string;
  number: number;
  change: string;
  author_name: string;
  created_at: string;
  approval: Approval | null;
};
export type ScriptComment = {
  id: string;
  subject_id: string;
  version_number: number | null;
  scene_index: number | null;
  author_id: string;
  author_name: string;
  body: string;
  created_at: string;
  resolved_by_name: string | null;
  resolved_at: string | null;
};
export type ClaimRef = { position: number; ref: string; text: string; status: string };
export type ScriptState = {
  status: string;
  drafting: boolean;
  draft_error: string | null;
  can_draft: boolean;
  versions: VersionSummary[];
  latest: Version | null;
  claims: Record<string, ClaimRef>;
  comments: ScriptComment[];
  approval_rule: boolean;
};
export type Change = { path: string; before: unknown; after: unknown };
export type SaveResult = { version: Version; stale: boolean; others_changes: Change[] };
export type BoardCard = {
  id: string;
  working_title: string;
  status: string;
  origin: "trend" | "prompt";
  assignee_id: string | null;
  assignee_name: string | null;
  created_by_name: string;
  updated_at: string;
  latest_version: number | null;
  flags: number;
  open_comments: number;
  progress: Progress;
};
/** Where a video is and whose move it is; worked out by the API for the person looking. */
export type Progress = {
  step: number;
  steps: string[];
  who: "studio" | "you" | "others" | "problem";
  text: string;
  busy: boolean;
};
export const PROGRESS_STYLE: Record<Progress["who"], { icon: string; className: string; label: string }> = {
  studio: { icon: "⏳", className: "bg-sky-50 text-sky-900", label: "Studio is working" },
  you: { icon: "👉", className: "bg-emerald-50 text-emerald-900", label: "Your turn" },
  others: { icon: "…", className: "bg-zinc-100 text-zinc-700", label: "Waiting for someone else" },
  problem: { icon: "⚠", className: "bg-amber-100 text-amber-900", label: "Needs attention" },
};
/** How often the board checks again while studio is working on something. */
export const BOARD_POLL_MS = 4000;
export type Member = { id: string; name: string; email: string; role: string };
export type Notice = {
  id: string;
  kind: string;
  text: string;
  item_id: string | null;
  created_at: string;
  read_at: string | null;
};

export const BOARD_COLUMNS: { status: string; label: string }[] = [
  { status: "idea", label: "Idea" },
  { status: "research", label: "Research" },
  { status: "script", label: "Script" },
  { status: "script_review", label: "Script review" },
  { status: "production", label: "Production" },
  { status: "video_review", label: "Video review" },
  { status: "ready", label: "Ready" },
  { status: "published", label: "Published" },
];

export const STYLE_LABEL: Record<string, string> = {
  stick_figure: "Stick figure",
  photo_story: "Photo story",
  illustrated: "Illustrated",
  kinetic_text: "Kinetic text",
};

/** The visual kind a style uses, and an empty visual of that kind (when an editor changes a scene's style). */
export function visualFor(style: Style, current: Visual, catalog: Pick<Catalog, "text_visuals">): Visual {
  const blank: Visual = {
    kind: "stick_scene",
    characters: [],
    props: [],
    background: null,
    asset_hint: "",
    motion: "none",
    emphasis: [],
  };
  if (style === "stick_figure")
    return current.kind === "stick_scene"
      ? current
      : {
          ...blank,
          characters: [{ id: "a", poses: ["stand"], expression: "neutral" }],
          background: "plain",
        };
  if (style === "photo_story")
    return current.kind === "photo"
      ? current
      : { ...blank, kind: "photo", asset_hint: current.asset_hint, motion: "slow_zoom_in" };
  if (style === "illustrated")
    return current.kind === "illustration"
      ? current
      : { ...blank, kind: "illustration", asset_hint: current.asset_hint, motion: "slow_zoom_in" };
  return catalog.text_visuals.includes(current.kind)
    ? current
    : { ...blank, kind: "text_burst", emphasis: current.emphasis };
}

/** Narration length as the API estimates it (2.0 words a second, D33). */
export function estimateSeconds(sb: Storyboard): number {
  const words = sb.scenes.reduce((n, s) => n + s.narration.split(/\s+/).filter(Boolean).length, 0);
  return Math.round((words / 2.0) * 10) / 10;
}

/** A list typed as "a, b, c". */
export function splitList(text: string): string[] {
  return text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

export function showValue(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "string") return v || "(empty)";
  return JSON.stringify(v);
}

/** "scenes[2].narration" → "Scene 3 · narration". */
export function describePath(path: string): string {
  return path
    .replace(/^scenes\[(\d+)\]\.?/, (_, n: string) => `Scene ${Number(n) + 1} · `)
    .replace(/\.$/, "")
    .replace(/ · $/, "")
    .replaceAll("_", " ")
    .replaceAll(".", " · ");
}
