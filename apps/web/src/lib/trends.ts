/** Trend sources and stories (F3): types and labels shared by Settings → Sources and Topics. */

export type SourceKind = "rss" | "wikipedia" | "youtube_chart";
export type SourceStatus = "ok" | "error" | "never" | "off";

export type Source = {
  id: string;
  name: string;
  kind: SourceKind;
  url: string;
  tier: 1 | 2 | 3;
  enabled: boolean;
  poll_minutes: number;
  last_attempt_at: string | null;
  last_ok_at: string | null;
  last_error: string | null;
  last_new_items: number;
  item_count: number;
  status: SourceStatus;
};

export type SourceDraft = Pick<Source, "name" | "kind" | "url" | "tier" | "enabled" | "poll_minutes">;

export type Queued = { queued: number; already_queued: number };

export type StoryItem = {
  id: string;
  title: string;
  url: string;
  source_id: string;
  source_name: string;
  source_tier: number;
  published_at: string | null;
  fetched_at: string;
  metrics: Record<string, unknown>;
};

export type Story = {
  id: string;
  title: string;
  origin: "trend" | "prompt";
  status: "new" | "shortlisted" | "rejected" | "picked";
  first_seen_at: string;
  last_seen_at: string;
  source_count: number;
  items: StoryItem[];
};

export const KIND_LABEL: Record<SourceKind, string> = {
  rss: "RSS or Atom feed",
  wikipedia: "Wikipedia most viewed",
  youtube_chart: "YouTube chart",
};

export const TIER_LABEL: Record<number, string> = {
  1: "Tier 1 · official or peer-reviewed",
  2: "Tier 2 · science newsroom",
  3: "Tier 3 · popularity signal only",
};

export const STATUS_LABEL: Record<SourceStatus, string> = {
  ok: "OK",
  error: "Error",
  never: "Not fetched yet",
  off: "Off",
};

export const POLL_CHOICES = [60, 120, 180, 360, 720, 1440];

/** "every hour", "every 3 hours", "once a day" */
export function pollLabel(minutes: number): string {
  if (minutes === 1440) return "once a day";
  if (minutes === 60) return "every hour";
  if (minutes % 60 === 0) return `every ${minutes / 60} hours`;
  return `every ${minutes} minutes`;
}

export const EMPTY_SOURCE: SourceDraft = {
  name: "",
  kind: "rss",
  url: "",
  tier: 2,
  enabled: true,
  poll_minutes: 120,
};

/** What a "fetch now" request did, in words. */
export function queuedMessage(q: Queued): string {
  const parts: string[] = [];
  if (q.queued) parts.push(`${q.queued} fetch${q.queued === 1 ? "" : "es"} queued`);
  if (q.already_queued) parts.push(`${q.already_queued} already waiting`);
  return `${parts.join(", ") || "Nothing to fetch"}. New items appear here in a minute or two.`;
}
