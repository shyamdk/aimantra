/** The topic inbox (F4): types, labels and small helpers for Topics, Videos and the team cap. */

import type { Story } from "@/lib/trends";

export type View = "trending" | "prompts" | "shortlisted" | "picked" | "rejected" | "flagged";
export type Style = "stick_figure" | "photo_story" | "illustrated" | "kinetic_text";
export type Safety = "pass" | "review" | "block";

export type Brief = {
  title: string;
  angle: string;
  key_questions: string[];
  style: Style;
  target_seconds: number;
  tone: string;
};

export type Score = {
  total: number;
  weights_version: string;
  components: Partial<Record<Component, number | null>>;
  reason: string;
  flags: { banned_topic?: string; outrage?: boolean };
  model: string;
  cost_inr: string;
};

export type PromptInfo = {
  id: string;
  text: string;
  options: Partial<Pick<Brief, "style" | "target_seconds" | "tone">>;
  source_urls: string[];
  asset_ids?: string[];
  author_id: string;
  author_name: string;
  created_at: string;
  brief_model: string;
  fit: number | null;
  fit_reason: string;
  cost_inr: string;
};

export type Topic = Story & {
  angle_note: string | null;
  brief: Brief | null;
  safety_status: Safety | null;
  safety_reason: string | null;
  score: Score | null;
  prompt: PromptInfo | null;
  content_item_id: string | null;
};

export type PromptResult = {
  prompt_id: string;
  safety_status: Safety;
  safety_reason: string;
  blocked: boolean;
  topic: Topic | null;
  note: string;
  cost_inr: string;
};

export type Video = {
  id: string;
  working_title: string;
  status: string;
  origin: "trend" | "prompt";
  story_id: string;
  created_by: string;
  created_by_name: string;
  created_at: string;
  safety_status: Safety | null;
};

export type Spend = { month_spend_inr: string; monthly_cap_inr: number };

export type Component = "fit" | "momentum" | "novelty" | "visual" | "confidence";

export const COMPONENTS: { key: Component; label: string; hint: string }[] = [
  { key: "fit", label: "Channel fit", hint: "How well it suits the channel's pillars and audience (AI)" },
  { key: "momentum", label: "Momentum", hint: "Sources covering it in the last 24 and 48 hours" },
  { key: "novelty", label: "Novelty", hint: "Not like anything the channel made in the last 30 days" },
  { key: "visual", label: "Visual", hint: "Can it be shown with photos, illustrations or stick figures? (AI)" },
  { key: "confidence", label: "Source confidence", hint: "Best source tier and number of independent sources" },
];

export const VIEWS: { view: View; label: string }[] = [
  { view: "trending", label: "Trending" },
  { view: "prompts", label: "From a prompt" },
  { view: "shortlisted", label: "Shortlisted" },
  { view: "picked", label: "Picked" },
  { view: "rejected", label: "Rejected" },
  { view: "flagged", label: "Banned topic" },
];

export const STYLE_LABEL: Record<Style, string> = {
  photo_story: "Photo story",
  stick_figure: "Stick figure",
  illustrated: "Illustrated",
  kinetic_text: "Kinetic text",
};

export const SAFETY_LABEL: Record<Safety, string> = {
  pass: "Safety: passed",
  review: "Safety: needs a person to check",
  block: "Safety: blocked",
};

export const ITEM_STATUS_LABEL: Record<string, string> = {
  idea: "Idea",
  research: "Research",
  script: "Script",
  script_review: "Script review",
  production: "Production",
  video_review: "Video review",
  ready: "Ready",
  published: "Published",
};

/** ₹ with paise for small AI costs ("₹0.02"), whole rupees for budgets ("₹2,000"). */
export function formatInr(value: string | number, paise = true): string {
  const n = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(n)) return "₹—";
  const digits = paise ? (n > 0 && n < 0.01 ? 4 : 2) : 0;
  return `₹${n.toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
}

/** A 0–1 component as a whole percentage; a missing one says so (it counted as 0.3). */
export function percent(v: number | null | undefined): string {
  return v === null || v === undefined ? "no data" : `${Math.round(v * 100)}`;
}

/** Split a textarea into links, one per line or separated by spaces. */
export function parseLinks(text: string): string[] {
  return text
    .split(/\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

/** Questions, one per line. */
export function parseQuestions(text: string): string[] {
  return text
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
}

/** How much of the month's cap is used, 0–100 (100 when the cap is ₹0). */
export function capUsed(s: Spend): number {
  const spent = Number(s.month_spend_inr);
  if (s.monthly_cap_inr <= 0) return 100;
  return Math.min(100, Math.round((spent / s.monthly_cap_inr) * 100));
}
