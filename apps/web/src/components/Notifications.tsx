"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { formatWhen } from "@/lib/format";
import type { Notice } from "@/lib/script";
import { api } from "@/lib/session";

const POLL_MS = 60_000;

/** In-app notifications (F6): assigned to you, waiting for your review, approved or rejected. */
export function Notifications({ pollMs = POLL_MS }: { pollMs?: number }) {
  const [unread, setUnread] = useState(0);
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Notice[] | null>(null);

  const count = useCallback(() => {
    api<{ unread: number }>("/api/notifications/unread")
      .then((r) => setUnread(r.unread))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    count();
    const t = setInterval(count, pollMs);
    return () => clearInterval(t);
  }, [count, pollMs]);

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next) {
      setItems(await api<Notice[]>("/api/notifications").catch(() => []));
      if (unread) {
        const r = await api<{ unread: number }>("/api/notifications/read", { method: "POST", body: {} }).catch(
          () => null,
        );
        if (r) setUnread(r.unread);
      }
    }
  }

  return (
    <div className="relative">
      <button
        type="button"
        onClick={toggle}
        aria-expanded={open}
        aria-label={unread ? `Notifications, ${unread} new` : "Notifications"}
        className="rounded px-2 py-1 text-sm hover:bg-zinc-100"
      >
        🔔{unread ? <span className="ml-1 rounded-full bg-red-600 px-1.5 text-xs text-white">{unread}</span> : null}
      </button>
      {open ? (
        <div className="absolute right-0 z-10 mt-1 w-80 rounded border border-zinc-200 bg-white p-2 shadow">
          {items === null ? <p className="text-sm text-zinc-500">Loading…</p> : null}
          {items?.length === 0 ? <p className="text-sm text-zinc-500">Nothing yet.</p> : null}
          <ul className="max-h-96 space-y-1 overflow-y-auto">
            {items?.map((n) => (
              <li key={n.id} className={`rounded p-1 text-sm ${n.read_at ? "" : "bg-sky-50"}`}>
                {n.item_id ? (
                  <Link href={`/videos/${n.item_id}`} onClick={() => setOpen(false)} className="hover:underline">
                    {n.text}
                  </Link>
                ) : (
                  n.text
                )}
                <p className="text-xs text-zinc-500">{formatWhen(n.created_at)}</p>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}
