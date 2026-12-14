"use client";

import { useCallback, useEffect, useState } from "react";

import { describeEvent, formatWhen, type ActivityEvent } from "@/lib/format";
import { api } from "@/lib/session";

const PAGE = 50;

/** The activity log: who did what, newest first. */
export function Activity() {
  const [events, setEvents] = useState<ActivityEvent[]>([]);
  const [more, setMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (before?: string) => {
    const q = new URLSearchParams({ limit: String(PAGE) });
    if (before) q.set("before", before);
    const page = await api<ActivityEvent[]>(`/api/activity?${q}`);
    setEvents((prev) => (before ? [...prev, ...page] : page));
    setMore(page.length === PAGE);
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- loading the first page on mount
    load().catch((e: Error) => setError(e.message));
  }, [load]);

  return (
    <section className="max-w-3xl space-y-4">
      <h1 className="text-2xl font-semibold">Activity</h1>
      {error ? (
        <p role="alert" className="text-red-700">
          {error}
        </p>
      ) : null}
      <ol className="divide-y divide-zinc-100">
        {events.map((e) => (
          <li key={e.id} className="flex justify-between gap-4 py-2 text-sm">
            <span>
              <span className="font-medium">{e.actor ? (e.actor.name ?? e.actor.email) : "System"}</span>{" "}
              {describeEvent(e)}
            </span>
            <time dateTime={e.at} className="shrink-0 text-zinc-500">
              {formatWhen(e.at)}
            </time>
          </li>
        ))}
      </ol>
      {events.length === 0 && !error ? <p className="text-zinc-500">Nothing yet.</p> : null}
      {more ? (
        <button
          type="button"
          onClick={() => load(events.at(-1)?.at).catch((e: Error) => setError(e.message))}
          className="rounded border border-zinc-300 px-3 py-1 text-sm hover:bg-zinc-100"
        >
          Older
        </button>
      ) : null}
    </section>
  );
}
