"use client";

import { useCallback, useEffect, useState } from "react";

import { Research } from "@/components/Research";
import { Script } from "@/components/Script";
import { Visuals } from "@/components/Visuals";
import { VideoRender } from "@/components/VideoRender";
import { Voice } from "@/components/Voice";
import { useSession } from "@/components/SessionProvider";
import { ProgressLine } from "@/components/Board";
import { BOARD_POLL_MS, type BoardCard, type Member } from "@/lib/script";
import { api, CHANGED_EVENT } from "@/lib/session";

const TABS = [
  { key: "script", label: "Script" },
  { key: "visuals", label: "Pictures" },
  { key: "voice", label: "Voice" },
  { key: "video", label: "Video" },
  { key: "research", label: "Research" },
] as const;

/** One video: its script (F6), pictures (F7), voice-over (F8), render (F9) and research (F5), one tab each. */
export function VideoPage({ id }: { id: string }) {
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("script");
  return (
    <div className="max-w-4xl space-y-4">
      <Header id={id} />
      <div role="tablist" aria-label="Video" className="flex gap-1 border-b border-zinc-200">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => setTab(t.key)}
            className={`px-3 py-1.5 text-sm ${tab === t.key ? "border-b-2 border-zinc-900 font-medium" : "text-zinc-500"}`}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === "script" ? (
        <Script id={id} />
      ) : tab === "visuals" ? (
        <Visuals id={id} />
      ) : tab === "voice" ? (
        <Voice id={id} />
      ) : tab === "video" ? (
        <VideoRender id={id} />
      ) : (
        <Research id={id} />
      )}
    </div>
  );
}

/** The steps the video goes through, where it is now and what happens next, and who it's assigned to.
 * Changing the assignee notifies them. Refreshes after any change saved on the page, and every few
 * seconds while the studio is working on the video. */
function Header({ id }: { id: string }) {
  const { can } = useSession();
  const [card, setCard] = useState<BoardCard | null>(null);
  const [team, setTeam] = useState<Member[]>([]);
  const [error, setError] = useState<string | null>(null);
  const edit = can("scripts.edit");

  const load = useCallback(() => {
    api<BoardCard[]>("/api/board")
      .then((cards) => setCard(cards.find((c) => c.id === id) ?? null))
      .catch(() => undefined);
  }, [id]);

  useEffect(() => {
    load();
    if (edit)
      api<Member[]>("/api/team")
        .then(setTeam)
        .catch(() => undefined);
  }, [load, edit]);

  // anything saved in a tab (approving, choosing a picture, starting the voice-over…) can move the video on
  useEffect(() => {
    window.addEventListener(CHANGED_EVENT, load);
    return () => window.removeEventListener(CHANGED_EVENT, load);
  }, [load]);

  const busy = card?.progress.busy ?? false;
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(load, BOARD_POLL_MS);
    return () => clearInterval(t);
  }, [busy, load]);

  if (!card) return null;
  const { step, steps } = card.progress;
  return (
    <div className="space-y-2">
      <ol aria-label="Steps" className="flex flex-wrap items-center gap-1 text-xs">
        {steps.map((name, i) => (
          <li
            key={name}
            aria-current={i === step ? "step" : undefined}
            className={`rounded-full px-2 py-0.5 ${
              i === step
                ? "bg-zinc-900 text-white"
                : i < step
                  ? "bg-zinc-200 text-zinc-700"
                  : "border border-zinc-200 text-zinc-400"
            }`}
          >
            {i < step ? "✓ " : ""}
            {name}
          </li>
        ))}
      </ol>
      <ProgressLine progress={card.progress} />
      <div className="flex items-center gap-2 text-sm">
        {edit && team.length ? (
          <label>
            Assigned to{" "}
            <select
              value={card.assignee_id ?? ""}
              onChange={(e) =>
                api<BoardCard>(`/api/videos/${id}`, {
                  method: "PATCH",
                  body: { assignee_id: e.target.value || null },
                })
                  .then((c) => {
                    setCard(c);
                    setError(null);
                  })
                  .catch((err: Error) => setError(err.message))
              }
              className="rounded border p-1"
            >
              <option value="">Nobody</option>
              {team.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <span>Assigned to {card.assignee_name ?? "nobody"}</span>
        )}
        {error ? <span className="text-red-700">{error}</span> : null}
      </div>
    </div>
  );
}
