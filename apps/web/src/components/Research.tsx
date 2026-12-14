"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useSession } from "@/components/SessionProvider";
import { formatWhen } from "@/lib/format";
import {
  ARTICLE_STATUS_LABEL,
  CLAIM_STATUS,
  type Claim,
  type ClaimIn,
  type ClaimKind,
  expectedStatus,
  hostOf,
  KIND_LABEL,
  PACK_STATUS_LABEL,
  parseSources,
  RUNNING,
  sourcesText,
  type VideoDetail,
} from "@/lib/research";
import { api } from "@/lib/session";
import { formatInr, ITEM_STATUS_LABEL, SAFETY_LABEL } from "@/lib/topics";

const POLL_MS = 5000;

/** One video (F5): its brief and its research pack, with claims, their sources and status. Polls
 * while research runs. Editors add, edit and remove claims on the latest finished pack. */
export function Research({ id, pollMs = POLL_MS }: { id: string; pollMs?: number }) {
  const { can } = useSession();
  const edit = can("research.edit");
  const [video, setVideo] = useState<VideoDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<string | "new" | null>(null);

  const load = useCallback(() => {
    api<VideoDetail>(`/api/videos/${id}`)
      .then((v) => {
        setVideo(v);
        setError(null);
      })
      .catch((e: Error) => setError(e.message));
  }, [id]);

  useEffect(load, [load]);

  const running = !!video?.pack && RUNNING.includes(video.pack.status);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(load, pollMs);
    return () => clearInterval(t);
  }, [running, load, pollMs]);

  async function act(path: string, method: string, body?: unknown) {
    setBusy(true);
    try {
      setVideo(await api<VideoDetail>(path, { method, body }));
      setError(null);
      setEditing(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!video)
    return error ? (
      <p role="alert" className="text-sm text-red-700">
        {error}
      </p>
    ) : (
      <p className="text-zinc-500">Loading…</p>
    );

  const pack = video.pack;
  const editable = edit && pack?.status === "ready";

  return (
    <section className="max-w-4xl space-y-6" aria-labelledby="video-heading">
      <div className="space-y-1">
        <Link href="/videos" className="text-sm text-zinc-500 hover:underline">
          ← Videos
        </Link>
        <h1 id="video-heading" className="text-2xl font-semibold">
          {video.working_title}
        </h1>
        <p className="text-sm text-zinc-600">
          {ITEM_STATUS_LABEL[video.status] ?? video.status} ·{" "}
          {video.origin === "prompt" ? "From a prompt" : "From a trend"} · started by {video.created_by_name}{" "}
          {formatWhen(video.created_at)} · AI cost so far {formatInr(video.cost_inr)}
        </p>
        {video.brief?.angle ? <p className="text-sm">Angle: {video.brief.angle}</p> : null}
      </div>

      {error ? (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      ) : null}

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">Research{pack ? ` #${pack.number}` : ""}</h2>
          {edit ? (
            <div className="flex gap-2">
              {running && pack ? (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => act(`/api/research-packs/${pack.id}/cancel`, "POST")}
                  className="rounded border border-zinc-300 px-3 py-1 text-sm"
                >
                  Stop research
                </button>
              ) : (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => act(`/api/videos/${video.id}/research`, "POST")}
                  className="rounded bg-zinc-900 px-3 py-1 text-sm text-white"
                >
                  {pack ? "Research again" : "Start research"}
                </button>
              )}
            </div>
          ) : null}
        </div>

        {!pack ? <p className="text-zinc-500">No research yet.</p> : null}
        {pack ? (
          <div className="space-y-4">
            <p className="text-sm" role="status">
              <span className="font-medium">{PACK_STATUS_LABEL[pack.status]}</span>
              {running ? " … this page updates by itself." : null}
              {pack.finished_at ? ` · finished ${formatWhen(pack.finished_at)}` : null}
              {` · requested by ${pack.requested_by_name}`}
              {Number(pack.cost_inr) > 0 ? ` · AI cost ${formatInr(pack.cost_inr)}` : null}
              {pack.web_searches ? ` · ${pack.web_searches} web searches` : null}
            </p>
            {pack.error ? <p className="text-sm text-red-700">{pack.error}</p> : null}
            {pack.safety_status && pack.safety_status !== "pass" ? (
              <p className={`text-sm ${pack.safety_status === "block" ? "text-red-700" : "text-amber-800"}`}>
                {SAFETY_LABEL[pack.safety_status]}: {pack.safety_reason}
              </p>
            ) : null}
            {pack.summary ? <p>{pack.summary}</p> : null}

            {pack.claims.length ? (
              <div className="flex flex-wrap gap-2 text-xs" aria-label="Claim counts">
                {(["verified", "single_source", "disputed", "removed"] as const).map((s) =>
                  pack.counts[s] ? (
                    <span key={s} className={`rounded px-1.5 py-0.5 ${CLAIM_STATUS[s].tone}`}>
                      {pack.counts[s]} {CLAIM_STATUS[s].label.toLowerCase()}
                    </span>
                  ) : null,
                )}
              </div>
            ) : null}

            <ol className="space-y-3">
              {pack.claims.map((c) =>
                editing === c.id ? (
                  <li key={c.id}>
                    <ClaimForm
                      initial={c}
                      busy={busy}
                      onCancel={() => setEditing(null)}
                      onSave={(body) => act(`/api/claims/${c.id}`, "PUT", body)}
                    />
                  </li>
                ) : (
                  <ClaimRow
                    key={c.id}
                    claim={c}
                    editable={editable && c.status !== "removed"}
                    busy={busy}
                    onEdit={() => setEditing(c.id)}
                    onRemove={() => act(`/api/claims/${c.id}`, "DELETE")}
                  />
                ),
              )}
            </ol>

            {editable ? (
              editing === "new" ? (
                <ClaimForm
                  busy={busy}
                  onCancel={() => setEditing(null)}
                  onSave={(body) => act(`/api/research-packs/${pack.id}/claims`, "POST", body)}
                />
              ) : (
                <button
                  type="button"
                  onClick={() => setEditing("new")}
                  className="rounded border border-zinc-300 px-3 py-1 text-sm"
                >
                  Add a claim
                </button>
              )
            ) : null}

            {pack.open_questions.length ? (
              <div>
                <h3 className="font-medium">Open questions</h3>
                <ul className="list-disc pl-5 text-sm">
                  {pack.open_questions.map((q) => (
                    <li key={q}>{q}</li>
                  ))}
                </ul>
              </div>
            ) : null}

            {pack.articles.length ? (
              <div>
                <h3 className="font-medium">Source articles</h3>
                <ul className="space-y-1 text-sm">
                  {pack.articles.map((a) => (
                    <li key={a.url}>
                      <a href={a.final_url || a.url} target="_blank" rel="noreferrer noopener" className="underline">
                        {a.title || hostOf(a.url)}
                      </a>{" "}
                      <span className={a.status === "ok" ? "text-zinc-500" : "text-amber-800"}>
                        · {ARTICLE_STATUS_LABEL[a.status]}
                        {a.origin === "prompt_link" ? " · your link" : ""}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        ) : null}

        {video.packs.length > 1 ? (
          <p className="text-xs text-zinc-500">
            Earlier research:{" "}
            {video.packs
              .slice(0, -1)
              .map((p) => `#${p.number} ${PACK_STATUS_LABEL[p.status].toLowerCase()} (${formatInr(p.cost_inr)})`)
              .join(" · ")}
          </p>
        ) : null}
      </div>
    </section>
  );
}

function ClaimRow({
  claim,
  editable,
  busy,
  onEdit,
  onRemove,
}: {
  claim: Claim;
  editable: boolean;
  busy: boolean;
  onEdit: () => void;
  onRemove: () => void;
}) {
  const st = CLAIM_STATUS[claim.status];
  return (
    <li className={`rounded border border-zinc-200 p-3 ${claim.status === "removed" ? "opacity-60" : ""}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className={claim.status === "removed" ? "line-through" : ""}>{claim.text}</p>
        <span className={`shrink-0 rounded px-1.5 py-0.5 text-xs ${st.tone}`} title={st.hint}>
          {st.label}
        </span>
      </div>
      {claim.notes ? <p className="mt-1 text-sm text-zinc-600">{claim.notes}</p> : null}
      <ul className="mt-2 space-y-1 text-sm">
        {claim.sources.map((s) => (
          <li key={s.id}>
            <a href={s.url} target="_blank" rel="noreferrer noopener" className="underline">
              {s.publisher || hostOf(s.url)}
            </a>
            {s.published_at ? <span className="text-zinc-500"> · {s.published_at}</span> : null}
            {s.quote ? <span className="text-zinc-600"> · “{s.quote}”</span> : null}
          </li>
        ))}
      </ul>
      <p className="mt-1 text-xs text-zinc-500">
        {KIND_LABEL[claim.kind]} · {claim.independent_sources} independent source
        {claim.independent_sources === 1 ? "" : "s"}
        {claim.added_by ? " · added by an editor" : claim.edited_by ? " · edited" : ""}
      </p>
      {editable ? (
        <div className="mt-2 flex gap-2 text-sm">
          <button type="button" onClick={onEdit} disabled={busy} className="underline">
            Edit
          </button>
          <button type="button" onClick={onRemove} disabled={busy} className="text-red-700 underline">
            Remove
          </button>
        </div>
      ) : null}
    </li>
  );
}

function ClaimForm({
  initial,
  busy,
  onSave,
  onCancel,
}: {
  initial?: Claim;
  busy: boolean;
  onSave: (body: ClaimIn) => void;
  onCancel: () => void;
}) {
  const [text, setText] = useState(initial?.text ?? "");
  const [kind, setKind] = useState<ClaimKind>(initial?.kind ?? "fact");
  const [notes, setNotes] = useState(initial?.notes ?? "");
  const [disputed, setDisputed] = useState(initial?.status === "disputed");
  const [sources, setSources] = useState(initial ? sourcesText(initial.sources) : "");
  const parsed = parseSources(sources);
  const preview =
    CLAIM_STATUS[
      expectedStatus(
        parsed.map((s) => s.url),
        disputed,
      )
    ];

  return (
    <form
      className="space-y-2 rounded border border-zinc-300 p-3"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ text: text.trim(), kind, notes: notes.trim(), disputed, sources: parsed });
      }}
    >
      <label className="block text-sm">
        Claim
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={2}
          required
          className="mt-1 w-full rounded border border-zinc-300 p-1"
        />
      </label>
      <div className="flex flex-wrap gap-4 text-sm">
        <label>
          Kind{" "}
          <select value={kind} onChange={(e) => setKind(e.target.value as ClaimKind)} className="rounded border p-1">
            {(Object.keys(KIND_LABEL) as ClaimKind[]).map((k) => (
              <option key={k} value={k}>
                {KIND_LABEL[k]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={disputed} onChange={(e) => setDisputed(e.target.checked)} />
          Sources disagree (disputed)
        </label>
      </div>
      <label className="block text-sm">
        Sources, one per line (web address, then optionally “| quote”)
        <textarea
          value={sources}
          onChange={(e) => setSources(e.target.value)}
          rows={3}
          required
          placeholder="https://www.example.org/article | the exact words that support it"
          className="mt-1 w-full rounded border border-zinc-300 p-1 font-mono text-xs"
        />
      </label>
      <label className="block text-sm">
        Note
        <input
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          className="mt-1 w-full rounded border border-zinc-300 p-1"
        />
      </label>
      <p className="text-xs text-zinc-600">
        Will be marked: <span className={`rounded px-1 ${preview.tone}`}>{preview.label}</span> ({preview.hint})
      </p>
      <div className="flex gap-2">
        <button type="submit" disabled={busy} className="rounded bg-zinc-900 px-3 py-1 text-sm text-white">
          Save claim
        </button>
        <button type="button" onClick={onCancel} className="rounded border border-zinc-300 px-3 py-1 text-sm">
          Cancel
        </button>
      </div>
    </form>
  );
}
