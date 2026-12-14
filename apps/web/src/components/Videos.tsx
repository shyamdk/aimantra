"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { formatWhen } from "@/lib/format";
import { api } from "@/lib/session";
import { ITEM_STATUS_LABEL, SAFETY_LABEL, type Video } from "@/lib/topics";

/** Videos: every video started with Generate, labelled by where it came from; each opens its research
 * (F5). F6 turns this into the board with columns, assignees and versions. */
export function Videos() {
  const [videos, setVideos] = useState<Video[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Video[]>("/api/videos")
      .then(setVideos)
      .catch((e: Error) => setError(e.message));
  }, []);

  return (
    <section className="max-w-4xl space-y-4" aria-labelledby="videos-heading">
      <div>
        <h1 id="videos-heading" className="text-2xl font-semibold">
          Videos
        </h1>
        <p className="text-sm text-zinc-600">
          Videos started from Topics. Research starts by itself; open a video to check its claims and sources.
        </p>
      </div>
      {error ? (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      ) : null}
      {videos === null && !error ? <p className="text-zinc-500">Loading…</p> : null}
      {videos?.length === 0 ? <p className="text-zinc-500">No videos yet. Pick a topic and press Generate.</p> : null}
      <ul className="space-y-2">
        {videos?.map((v) => (
          <li
            key={v.id}
            className="flex flex-wrap items-center justify-between gap-2 rounded border border-zinc-200 p-3"
          >
            <div>
              <Link href={`/videos/${v.id}`} className="font-medium hover:underline">
                {v.working_title}
              </Link>
              <p className="text-xs text-zinc-500">
                Started by {v.created_by_name} · {formatWhen(v.created_at)}
                {v.safety_status && v.safety_status !== "pass" ? ` · ${SAFETY_LABEL[v.safety_status]}` : null}
              </p>
            </div>
            <div className="flex gap-2 text-xs">
              <span className="rounded bg-zinc-100 px-1.5 py-0.5 text-zinc-700">
                {v.origin === "prompt" ? "From a prompt" : "From a trend"}
              </span>
              <span className="rounded bg-zinc-900 px-1.5 py-0.5 text-white">
                {ITEM_STATUS_LABEL[v.status] ?? v.status}
              </span>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
