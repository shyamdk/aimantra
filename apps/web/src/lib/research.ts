/** Research (F5): types, labels and small helpers for the video page. */

import type { Brief, Safety } from "@/lib/topics";

export type PackStatus = "queued" | "reading" | "researching" | "ready" | "blocked" | "failed" | "cancelled";
export type ClaimStatus = "verified" | "single_source" | "disputed" | "removed";
export type ClaimKind = "number" | "date" | "name" | "fact";

export type Source = { id: string; url: string; publisher: string; published_at: string | null; quote: string };

export type Claim = {
  id: string;
  position: number;
  text: string;
  kind: ClaimKind;
  status: ClaimStatus;
  notes: string;
  added_by: string | null;
  edited_by: string | null;
  sources: Source[];
  independent_sources: number;
};

export type PackArticle = {
  url: string;
  final_url: string;
  origin: "trend_item" | "prompt_link";
  publisher: string;
  title: string;
  published_at: string | null;
  status: "ok" | "robots" | "paywall" | "too_short" | "not_html" | "failed";
  note: string;
  chars: number;
};

export type Pack = {
  id: string;
  number: number;
  status: PackStatus;
  model: string;
  prompt_version: string;
  summary: string;
  open_questions: string[];
  error: string | null;
  safety_status: Safety | null;
  safety_reason: string | null;
  requested_by: string;
  requested_by_name: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  cost_inr: string;
  web_searches: number;
  articles: PackArticle[];
  claims: Claim[];
  counts: Record<ClaimStatus, number>;
};

export type PackSummary = { id: string; number: number; status: PackStatus; created_at: string; cost_inr: string };

export type VideoDetail = {
  id: string;
  working_title: string;
  status: string;
  origin: "trend" | "prompt";
  story_id: string;
  brief: Brief | null;
  angle_note: string | null;
  created_by_name: string;
  created_at: string;
  safety_status: Safety | null;
  packs: PackSummary[];
  pack: Pack | null;
  cost_inr: string;
};

export type SourceIn = { url: string; publisher?: string; published_at?: string | null; quote?: string };
export type ClaimIn = { text: string; kind: ClaimKind; notes: string; disputed: boolean; sources: SourceIn[] };

export const RUNNING: PackStatus[] = ["queued", "reading", "researching"];

export const PACK_STATUS_LABEL: Record<PackStatus, string> = {
  queued: "Waiting to start",
  reading: "Reading the source articles",
  researching: "Searching and checking claims",
  ready: "Ready",
  blocked: "Blocked by the safety check",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const CLAIM_STATUS: Record<ClaimStatus, { label: string; hint: string; tone: string }> = {
  verified: {
    label: "Verified",
    hint: "Two or more sources from different publishers",
    tone: "bg-emerald-100 text-emerald-900",
  },
  single_source: {
    label: "Single source",
    hint: "Only one publisher says this: check it before using it",
    tone: "bg-amber-100 text-amber-900",
  },
  disputed: {
    label: "Disputed",
    hint: "Sources disagree: see the note",
    tone: "bg-red-100 text-red-900",
  },
  removed: { label: "Removed", hint: "Taken out by an editor; kept for the record", tone: "bg-zinc-100 text-zinc-500" },
};

export const ARTICLE_STATUS_LABEL: Record<PackArticle["status"], string> = {
  ok: "Read",
  robots: "Not read: the site doesn't allow it",
  paywall: "Not read: behind a paywall",
  too_short: "Not read: too little text",
  not_html: "Not read: not a web page",
  failed: "Couldn't be fetched",
};

export const KIND_LABEL: Record<ClaimKind, string> = { number: "Number", date: "Date", name: "Name", fact: "Fact" };

/** The status a claim will get from its sources, as the API decides it (for the form's preview).
 * Publishers are compared by web address without "www."; the API also merges subdomains. */
export function expectedStatus(urls: string[], disputed: boolean): ClaimStatus {
  if (disputed) return "disputed";
  const hosts = new Set<string>();
  for (const u of urls) {
    try {
      hosts.add(new URL(u).hostname.replace(/^www\./, ""));
    } catch {
      /* not a URL yet */
    }
  }
  return hosts.size >= 2 ? "verified" : "single_source";
}

/** Sources typed one per line: "https://… | quote". */
export function parseSources(text: string): SourceIn[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const [url, ...rest] = line.split("|");
      return { url: url.trim(), quote: rest.join("|").trim() };
    });
}

export function sourcesText(sources: Source[]): string {
  return sources.map((s) => (s.quote ? `${s.url} | ${s.quote}` : s.url)).join("\n");
}

export function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}
