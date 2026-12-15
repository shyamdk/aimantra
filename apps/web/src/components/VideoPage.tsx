"use client";

import { useEffect, useState } from "react";

import { Research } from "@/components/Research";
import { Script } from "@/components/Script";
import { Visuals } from "@/components/Visuals";
import { Voice } from "@/components/Voice";
import { useSession } from "@/components/SessionProvider";
import type { BoardCard, Member } from "@/lib/script";
import { api } from "@/lib/session";

const TABS = [
  { key: "script", label: "Script" },
  { key: "visuals", label: "Pictures" },
  { key: "voice", label: "Voice" },
  { key: "research", label: "Research" },
] as const;

/** One video: its script (F6), pictures (F7), voice-over (F8) and research (F5), one tab each. */
export function VideoPage({ id }: { id: string }) {
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("script");
  return (
    <div className="max-w-4xl space-y-4">
      <Assignee id={id} />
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
      ) : (
        <Research id={id} />
      )}
    </div>
  );
}

/** Who is working on this video. Changing it notifies the new assignee. */
function Assignee({ id }: { id: string }) {
  const { can } = useSession();
  const [card, setCard] = useState<BoardCard | null>(null);
  const [team, setTeam] = useState<Member[]>([]);
  const [error, setError] = useState<string | null>(null);
  const edit = can("scripts.edit");

  useEffect(() => {
    api<BoardCard[]>("/api/board")
      .then((cards) => setCard(cards.find((c) => c.id === id) ?? null))
      .catch(() => undefined);
    if (edit)
      api<Member[]>("/api/team")
        .then(setTeam)
        .catch(() => undefined);
  }, [id, edit]);

  if (!card) return null;
  return (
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
  );
}
