"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useSession } from "@/components/SessionProvider";
import { formatWhen } from "@/lib/format";
import { BOARD_COLUMNS, type BoardCard } from "@/lib/script";
import { api } from "@/lib/session";

/** The shared board (F6): every video in its column, with its assignee, script version, flags and open
 * comments. Open a card for its research and script. */
export function Board() {
  const [cards, setCards] = useState<BoardCard[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mine, setMine] = useState(false);
  const me = useSession().me?.user.id ?? null;

  useEffect(() => {
    api<BoardCard[]>("/api/board")
      .then(setCards)
      .catch((e: Error) => setError(e.message));
  }, []);

  const shown = (cards ?? []).filter((c) => !mine || c.assignee_id === me);

  return (
    <section className="space-y-4" aria-labelledby="board-heading">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 id="board-heading" className="text-2xl font-semibold">
            Videos
          </h1>
          <p className="text-sm text-zinc-600">
            Every video on one board. Research and the first script are written by themselves after Generate.
          </p>
        </div>
        <label className="flex items-center gap-1 text-sm">
          <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} />
          Only mine
        </label>
      </div>
      {error ? (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      ) : null}
      {cards === null && !error ? <p className="text-zinc-500">Loading…</p> : null}
      {cards?.length === 0 ? <p className="text-zinc-500">No videos yet. Pick a topic and press Generate.</p> : null}
      {cards?.length ? (
        <div className="flex gap-3 overflow-x-auto pb-2">
          {BOARD_COLUMNS.map((col) => {
            const inCol = shown.filter((c) => c.status === col.status);
            return (
              <div
                key={col.status}
                className="w-56 shrink-0 rounded bg-zinc-50 p-2"
                role="region"
                aria-label={col.label}
              >
                <h2 className="mb-2 text-sm font-semibold">
                  {col.label} <span className="font-normal text-zinc-500">{inCol.length}</span>
                </h2>
                <ul className="space-y-2">
                  {inCol.map((c) => (
                    <li key={c.id} className="rounded border border-zinc-200 bg-white p-2 text-sm">
                      <Link href={`/videos/${c.id}`} className="font-medium hover:underline">
                        {c.working_title}
                      </Link>
                      <p className="mt-1 text-xs text-zinc-500">
                        {c.assignee_name ? `Assigned to ${c.assignee_name}` : "Unassigned"}
                        {c.latest_version ? ` · script v${c.latest_version}` : ""}
                      </p>
                      <p className="text-xs text-zinc-500">
                        {c.origin === "prompt" ? "From a prompt" : "From a trend"} · {formatWhen(c.updated_at)}
                      </p>
                      {c.flags || c.open_comments ? (
                        <p className="mt-1 flex gap-1 text-xs">
                          {c.flags ? (
                            <span className="rounded bg-amber-100 px-1 text-amber-900">{c.flags} to check</span>
                          ) : null}
                          {c.open_comments ? (
                            <span className="rounded bg-sky-100 px-1 text-sky-900">{c.open_comments} comments</span>
                          ) : null}
                        </p>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      ) : null}
    </section>
  );
}
