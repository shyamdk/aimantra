"use client";

import { useCallback, useEffect, useState } from "react";

import { useSession } from "@/components/SessionProvider";
import { formatWhen } from "@/lib/format";
import { api } from "@/lib/session";
import { type Queued, queuedMessage, type Story } from "@/lib/trends";

const WINDOWS = [
  { hours: 24, label: "Last 24 hours" },
  { hours: 72, label: "Last 3 days" },
  { hours: 168, label: "Last 7 days" },
];

/** Topics (F3 part): stories grouped from the trend sources, newest first, with every source link.
 * Ranking, reasons and actions arrive in F4. */
export function Stories() {
  const { can } = useSession();
  const [hours, setHours] = useState(72);
  const [stories, setStories] = useState<Story[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Story[]>(`/api/stories?since_hours=${hours}&limit=200`)
      .then(setStories)
      .catch((e: Error) => setError(e.message));
  }, [hours]);

  useEffect(load, [load]);

  async function fetchAll() {
    setError(null);
    try {
      const q = await api<Queued>("/api/trend-sources/fetch-all", { method: "POST" });
      setNotice(queuedMessage(q));
      [20000, 60000].forEach((ms) => setTimeout(load, ms));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't queue the fetch.");
    }
  }

  return (
    <section className="max-w-4xl space-y-4" aria-labelledby="topics-heading">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 id="topics-heading" className="text-2xl font-semibold">
            Topics
          </h1>
          <p className="text-sm text-zinc-600">
            Stories from the trend sources, newest first. Ranking for the channel arrives in F4.
          </p>
        </div>
        <div className="flex gap-2">
          <select
            aria-label="Time window"
            value={hours}
            onChange={(e) => setHours(Number(e.target.value))}
            className="rounded border border-zinc-300 px-2 py-1.5 text-sm"
          >
            {WINDOWS.map((w) => (
              <option key={w.hours} value={w.hours}>
                {w.label}
              </option>
            ))}
          </select>
          {can("sources.fetch") ? (
            <button type="button" onClick={fetchAll} className="rounded bg-zinc-900 px-3 py-1.5 text-sm text-white">
              Fetch all now
            </button>
          ) : null}
        </div>
      </div>
      {error ? (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p role="status" className="text-sm text-zinc-700">
          {notice}
        </p>
      ) : null}
      {stories === null && !error ? <p className="text-zinc-500">Loading…</p> : null}
      {stories?.length === 0 ? (
        <p className="text-zinc-500">No stories in this window yet. Sources are fetched every 1–3 hours.</p>
      ) : null}
      <ul className="space-y-3">
        {stories?.map((s) => (
          <li key={s.id} className="rounded border border-zinc-200 p-3">
            <p className="font-medium">{s.title}</p>
            <p className="text-xs text-zinc-500">
              {s.source_count} source{s.source_count === 1 ? "" : "s"} · last seen {formatWhen(s.last_seen_at)}
            </p>
            <ul className="mt-2 space-y-1 text-sm">
              {s.items.map((i) => (
                <li key={i.id}>
                  <span className="mr-2 rounded bg-zinc-100 px-1.5 py-0.5 text-xs text-zinc-700">
                    T{i.source_tier} · {i.source_name}
                  </span>
                  <a href={i.url} target="_blank" rel="noreferrer noopener" className="text-blue-700 underline">
                    {i.title}
                  </a>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  );
}
