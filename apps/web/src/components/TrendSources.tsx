"use client";

import { useCallback, useEffect, useState } from "react";

import { useSession } from "@/components/SessionProvider";
import { formatWhen } from "@/lib/format";
import { api, ApiError, type FieldError } from "@/lib/session";
import {
  EMPTY_SOURCE,
  KIND_LABEL,
  POLL_CHOICES,
  pollLabel,
  type Queued,
  queuedMessage,
  type Source,
  type SourceDraft,
  STATUS_LABEL,
  TIER_LABEL,
} from "@/lib/trends";

const STATUS_STYLE: Record<Source["status"], string> = {
  ok: "bg-emerald-50 text-emerald-800",
  error: "bg-red-50 text-red-800",
  never: "bg-zinc-100 text-zinc-700",
  off: "bg-zinc-100 text-zinc-500",
};

/** Settings → Sources: where trend ideas come from, whether each fetch works, and "fetch now". */
export function TrendSources() {
  const { can } = useSession();
  const manage = can("sources.manage");
  const fetchable = can("sources.fetch");
  const [sources, setSources] = useState<Source[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | "new" | null>(null);

  const load = useCallback(() => {
    api<Source[]>("/api/trend-sources")
      .then(setSources)
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(load, [load]);

  async function run(action: () => Promise<string | void>) {
    setError(null);
    setNotice(null);
    try {
      const msg = await action();
      if (msg) setNotice(msg);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    }
  }

  const fetchNow = (path: string) =>
    run(async () => {
      const q = await api<Queued>(path, { method: "POST" });
      [5000, 20000, 60000].forEach((ms) => setTimeout(load, ms)); // show results as they land
      return queuedMessage(q);
    });

  return (
    <section className="max-w-5xl space-y-4" aria-labelledby="sources-heading">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 id="sources-heading" className="text-lg font-semibold">
            Trend sources
          </h2>
          <p className="text-sm text-zinc-600">
            Fetched on their schedule while studio is running. Tier 3 sources show what&apos;s popular but are never
            used as evidence.{manage ? null : " Only the Owner can add or change sources."}
          </p>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={load} className="rounded border border-zinc-300 px-3 py-1.5 text-sm">
            Refresh
          </button>
          {fetchable ? (
            <button
              type="button"
              onClick={() => fetchNow("/api/trend-sources/fetch-all")}
              className="rounded bg-zinc-900 px-3 py-1.5 text-sm text-white"
            >
              Fetch all now
            </button>
          ) : null}
          {manage ? (
            <button
              type="button"
              onClick={() => setEditing("new")}
              className="rounded border border-zinc-300 px-3 py-1.5 text-sm"
            >
              Add source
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
      {editing === "new" ? (
        <SourceForm
          initial={EMPTY_SOURCE}
          submitLabel="Add source"
          onCancel={() => setEditing(null)}
          onSave={async (draft) => {
            await api<Source>("/api/trend-sources", { method: "POST", body: draft });
            setEditing(null);
            load();
          }}
        />
      ) : null}
      {sources === null && !error ? <p className="text-zinc-500">Loading…</p> : null}
      <ul className="divide-y divide-zinc-100 rounded border border-zinc-200">
        {sources?.map((s) => (
          <li key={s.id} className="space-y-2 p-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="font-medium">
                  <span>{s.name}</span>{" "}
                  <span className={`ml-1 rounded px-1.5 py-0.5 text-xs ${STATUS_STYLE[s.status]}`}>
                    {STATUS_LABEL[s.status]}
                  </span>
                </p>
                <p className="truncate text-xs text-zinc-500" title={s.url}>
                  {KIND_LABEL[s.kind]} · {TIER_LABEL[s.tier]} · {pollLabel(s.poll_minutes)} · {s.item_count} items
                </p>
                <p className="text-xs text-zinc-500">
                  {s.last_ok_at ? `Last worked ${formatWhen(s.last_ok_at)}` : "Hasn't worked yet"}
                  {s.status === "ok" && s.last_new_items ? ` · ${s.last_new_items} new` : null}
                </p>
                {s.last_error ? (
                  <p className="text-sm text-red-700">
                    Last try {s.last_attempt_at ? formatWhen(s.last_attempt_at) : ""}: {s.last_error}
                  </p>
                ) : null}
              </div>
              <div className="flex shrink-0 gap-2 text-sm">
                {fetchable ? (
                  <button
                    type="button"
                    onClick={() => fetchNow(`/api/trend-sources/${s.id}/fetch`)}
                    className="rounded border border-zinc-300 px-2 py-1"
                    aria-label={`Fetch ${s.name} now`}
                  >
                    Fetch now
                  </button>
                ) : null}
                {manage ? (
                  <>
                    <button
                      type="button"
                      onClick={() =>
                        run(async () => {
                          await api(`/api/trend-sources/${s.id}`, { method: "PATCH", body: { enabled: !s.enabled } });
                        })
                      }
                      className="rounded border border-zinc-300 px-2 py-1"
                    >
                      {s.enabled ? "Turn off" : "Turn on"}
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditing(editing === s.id ? null : s.id)}
                      className="rounded border border-zinc-300 px-2 py-1"
                    >
                      Edit
                    </button>
                    {s.item_count === 0 ? (
                      <button
                        type="button"
                        onClick={() =>
                          confirm(`Delete ${s.name}?`) &&
                          run(async () => {
                            await api(`/api/trend-sources/${s.id}`, { method: "DELETE" });
                          })
                        }
                        className="rounded border border-red-200 px-2 py-1 text-red-700"
                      >
                        Delete
                      </button>
                    ) : null}
                  </>
                ) : null}
              </div>
            </div>
            {editing === s.id ? (
              <SourceForm
                initial={s}
                submitLabel="Save"
                onCancel={() => setEditing(null)}
                onSave={async (draft) => {
                  await api<Source>(`/api/trend-sources/${s.id}`, { method: "PATCH", body: draft });
                  setEditing(null);
                  load();
                }}
              />
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}

function SourceForm({
  initial,
  submitLabel,
  onSave,
  onCancel,
}: {
  initial: SourceDraft;
  submitLabel: string;
  onSave: (draft: SourceDraft) => Promise<void>;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useState<SourceDraft>({
    name: initial.name,
    kind: initial.kind,
    url: initial.url,
    tier: initial.tier,
    enabled: initial.enabled,
    poll_minutes: initial.poll_minutes,
  });
  const [errors, setErrors] = useState<FieldError[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const set = <K extends keyof SourceDraft>(k: K, v: SourceDraft[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const fieldError = (f: string) => errors.find((e) => e.field === f)?.message;
  const general = errors.filter((e) => !["name", "url", "tier", "poll_minutes", "kind"].includes(e.field));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setErrors([]);
    setMessage(null);
    try {
      await onSave(draft);
    } catch (err) {
      if (err instanceof ApiError && err.errors.length) setErrors(err.errors);
      else setMessage(err instanceof Error ? err.message : "Couldn't save.");
    } finally {
      setSaving(false);
    }
  }

  const input = "w-full rounded border border-zinc-300 px-2 py-1 text-sm";
  return (
    <form onSubmit={submit} className="grid gap-3 rounded bg-zinc-50 p-3 sm:grid-cols-2" aria-label="Source">
      <label className="space-y-1 text-sm">
        <span>Name</span>
        <input className={input} value={draft.name} onChange={(e) => set("name", e.target.value)} />
        {fieldError("name") ? <span className="block text-red-700">{fieldError("name")}</span> : null}
      </label>
      <label className="space-y-1 text-sm">
        <span>Kind</span>
        <select
          className={input}
          value={draft.kind}
          onChange={(e) => set("kind", e.target.value as SourceDraft["kind"])}
        >
          {Object.entries(KIND_LABEL).map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </select>
      </label>
      <label className="space-y-1 text-sm sm:col-span-2">
        <span>Address (URL)</span>
        <input className={input} value={draft.url} onChange={(e) => set("url", e.target.value)} />
        {fieldError("url") ? <span className="block text-red-700">{fieldError("url")}</span> : null}
      </label>
      <label className="space-y-1 text-sm">
        <span>Reliability</span>
        <select
          className={input}
          value={draft.tier}
          onChange={(e) => set("tier", Number(e.target.value) as SourceDraft["tier"])}
        >
          {[1, 2, 3].map((t) => (
            <option key={t} value={t}>
              {TIER_LABEL[t]}
            </option>
          ))}
        </select>
      </label>
      <label className="space-y-1 text-sm">
        <span>Check</span>
        <select
          className={input}
          value={draft.poll_minutes}
          onChange={(e) => set("poll_minutes", Number(e.target.value))}
        >
          {POLL_CHOICES.map((m) => (
            <option key={m} value={m}>
              {pollLabel(m)}
            </option>
          ))}
        </select>
        {fieldError("poll_minutes") ? <span className="block text-red-700">{fieldError("poll_minutes")}</span> : null}
      </label>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={draft.enabled} onChange={(e) => set("enabled", e.target.checked)} />
        Fetch on schedule
      </label>
      {general.length || message ? (
        <div role="alert" className="text-sm text-red-700 sm:col-span-2">
          {message}
          {general.map((e) => (
            <p key={e.field + e.message}>{e.message}</p>
          ))}
        </div>
      ) : null}
      <div className="flex gap-2 sm:col-span-2">
        <button type="submit" disabled={saving} className="rounded bg-zinc-900 px-3 py-1.5 text-sm text-white">
          {submitLabel}
        </button>
        <button type="button" onClick={onCancel} className="rounded border border-zinc-300 px-3 py-1.5 text-sm">
          Cancel
        </button>
      </div>
    </form>
  );
}
