"use client";

import { useEffect, useState } from "react";

import { useSession } from "@/components/SessionProvider";
import { api } from "@/lib/session";

type Flag = { key: string; description: string; enabled: boolean; notes: string };

/** Settings → Feature flags: unfinished work merges switched off; the Owner turns it on here. */
export function FeatureFlags() {
  const { can } = useSession();
  const editable = can("settings.manage");
  const [flags, setFlags] = useState<Flag[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Flag[]>("/api/feature-flags")
      .then(setFlags)
      .catch((e: Error) => setError(e.message));
  }, []);

  async function change(key: string, patch: Partial<Pick<Flag, "enabled" | "notes">>) {
    setError(null);
    try {
      const updated = await api<Flag>(`/api/feature-flags/${encodeURIComponent(key)}`, {
        method: "PATCH",
        body: patch,
      });
      setFlags((fs) => fs?.map((f) => (f.key === key ? updated : f)) ?? null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save.");
    }
  }

  return (
    <section className="max-w-3xl space-y-3" aria-labelledby="flags-heading">
      <h2 id="flags-heading" className="text-lg font-semibold">
        Feature flags
      </h2>
      <p className="text-sm text-zinc-600">
        New features that aren&apos;t finished arrive switched off.
        {editable ? null : " Only the Owner can switch them."}
      </p>
      {error ? (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      ) : null}
      {flags?.length === 0 ? <p className="text-zinc-500">No feature flags right now.</p> : null}
      <ul className="divide-y divide-zinc-100">
        {flags?.map((f) => (
          <li key={f.key} className="space-y-1 py-3">
            <label className="flex items-start gap-3">
              <input
                type="checkbox"
                className="mt-1"
                checked={f.enabled}
                disabled={!editable}
                onChange={(e) => change(f.key, { enabled: e.target.checked })}
              />
              <span>
                <span className="font-mono text-sm">{f.key}</span>
                <span className="block text-sm text-zinc-600">{f.description}</span>
              </span>
            </label>
            <input
              aria-label={`Notes for ${f.key}`}
              placeholder="Notes"
              defaultValue={f.notes}
              disabled={!editable}
              onBlur={(e) => e.target.value !== f.notes && change(f.key, { notes: e.target.value })}
              className="ml-7 w-[calc(100%-1.75rem)] rounded border border-zinc-200 px-2 py-1 text-sm"
            />
          </li>
        ))}
      </ul>
    </section>
  );
}
