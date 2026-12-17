"use client";

import { useCallback, useEffect, useState } from "react";

import { Thumb } from "@/components/Assets";
import { useSession } from "@/components/SessionProvider";
import { type Asset, uploadAsset } from "@/lib/assets";
import { formatWhen } from "@/lib/format";
import { api } from "@/lib/session";
import {
  type Brief,
  COMPONENTS,
  formatInr,
  parseLinks,
  parseQuestions,
  percent,
  type PromptResult,
  SAFETY_LABEL,
  type Style,
  STYLE_LABEL,
  type Topic,
  type View,
  VIEWS,
} from "@/lib/topics";
import { type Queued, queuedMessage } from "@/lib/trends";

const STYLES = Object.keys(STYLE_LABEL) as Style[];

/** Topics (F4): ranked trend stories with their score parts and reason, topics started from a
 * prompt, and the actions that move a topic towards a video. */
export function Topics() {
  const { can } = useSession();
  const [view, setView] = useState<View>("trending");
  const [topics, setTopics] = useState<Topic[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const act = can("stories.act");

  const load = useCallback(() => {
    api<Topic[]>(`/api/topics?view=${view}&limit=200`)
      .then(setTopics)
      .catch((e: Error) => setError(e.message));
  }, [view]);

  useEffect(load, [load]);

  /** Switch lists; the effect above loads the new one. The list already open is just reloaded. */
  function showView(next: View) {
    if (next === view) return load();
    setTopics(null);
    setView(next);
  }

  async function run(work: () => Promise<string | void>) {
    setError(null);
    setNotice(null);
    try {
      const msg = await work();
      if (msg) setNotice(msg);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    }
  }

  async function fetchAll() {
    await run(async () => {
      const q = await api<Queued>("/api/trend-sources/fetch-all", { method: "POST" });
      [20000, 60000].forEach((ms) => setTimeout(load, ms));
      return `${queuedMessage(q)} New stories are scored within 15 minutes.`;
    });
  }

  return (
    <section className="max-w-4xl space-y-4" aria-labelledby="topics-heading">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 id="topics-heading" className="text-2xl font-semibold">
            Topics
          </h1>
          <p className="text-sm text-zinc-600">
            Trending stories ranked for the channel, and topics started from a prompt. Nothing is ranked by outrage.
          </p>
        </div>
        {can("sources.fetch") ? (
          <button type="button" onClick={fetchAll} className="rounded border border-zinc-300 px-3 py-1.5 text-sm">
            Fetch all now
          </button>
        ) : null}
      </div>

      {act ? (
        <PromptBox
          onDone={(msg) => {
            setNotice(msg);
            showView("prompts");
          }}
          onError={setError}
        />
      ) : null}

      <div role="tablist" aria-label="Topic lists" className="flex flex-wrap gap-1 border-b border-zinc-200">
        {VIEWS.map((v) => (
          <button
            key={v.view}
            role="tab"
            type="button"
            aria-selected={view === v.view}
            onClick={() => showView(v.view)}
            className={`-mb-px border-b-2 px-3 py-1.5 text-sm ${
              view === v.view ? "border-zinc-900 font-medium" : "border-transparent text-zinc-600"
            }`}
          >
            {v.label}
          </button>
        ))}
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
      {topics === null && !error ? <p className="text-zinc-500">Loading…</p> : null}
      {topics?.length === 0 ? <p className="text-zinc-500">{EMPTY[view]}</p> : null}
      <ul className="space-y-3">
        {topics?.map((t, n) => (
          <TopicCard key={t.id} topic={t} rank={view === "trending" ? n + 1 : null} canAct={act} run={run} />
        ))}
      </ul>
    </section>
  );
}

const EMPTY: Record<View, string> = {
  trending:
    "No ranked stories from the last 3 days yet. Sources are fetched every 1–3 hours and scored every 15 minutes.",
  prompts: "No topics from a prompt yet. Use “New video from a prompt” above.",
  shortlisted: "Nothing shortlisted.",
  picked: "Nothing picked yet.",
  rejected: "Nothing rejected.",
  flagged: "No stories matched a banned topic.",
};

type Run = (work: () => Promise<string | void>) => Promise<void>;

function TopicCard({ topic: t, rank, canAct, run }: { topic: Topic; rank: number | null; canAct: boolean; run: Run }) {
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState(t.angle_note ?? "");
  const hasVideo = Boolean(t.content_item_id);
  const cost = t.score?.cost_inr ?? t.prompt?.cost_inr;

  const setStatus = (status: string, angle_note?: string) =>
    run(async () => {
      await api(`/api/topics/${t.id}/status`, { method: "POST", body: { status, angle_note } });
    });

  const generate = () =>
    run(async () => {
      await api(`/api/topics/${t.id}/generate`, { method: "POST" });
      return `“${t.brief?.title ?? t.title}” is on the board as an idea (Videos).`;
    });

  return (
    <li className="rounded border border-zinc-200 p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium">
            {rank ? <span className="mr-2 text-zinc-400">#{rank}</span> : null}
            {t.brief?.title ?? t.title}
          </p>
          <p className="text-xs text-zinc-500">
            <span className="mr-2 rounded bg-zinc-100 px-1.5 py-0.5 text-zinc-700">
              {t.origin === "prompt" ? "From a prompt" : "Trend"}
            </span>
            {t.origin === "prompt" && t.prompt
              ? `by ${t.prompt.author_name} · ${formatWhen(t.prompt.created_at)}`
              : `${t.source_count} source${t.source_count === 1 ? "" : "s"} · last seen ${formatWhen(t.last_seen_at)}`}
            {cost !== undefined ? ` · AI cost ${formatInr(cost)}` : null}
          </p>
        </div>
        {t.score ? (
          <p className="text-right text-sm" title={`Weights ${t.score.weights_version}`}>
            <span className="text-lg font-semibold">{percent(t.score.total)}</span>
            <span className="text-zinc-500"> / 100</span>
          </p>
        ) : t.prompt?.fit != null ? (
          <p className="text-right text-sm">
            Fit <span className="font-semibold">{percent(t.prompt.fit)}</span>
          </p>
        ) : t.origin === "trend" ? (
          <p className="text-xs text-zinc-500">Not scored yet</p>
        ) : null}
      </div>

      {t.score?.reason || t.prompt?.fit_reason ? (
        <p className="mt-1 text-sm text-zinc-700">{t.score?.reason || t.prompt?.fit_reason}</p>
      ) : null}
      {t.score?.flags.banned_topic ? (
        <p className="mt-1 text-sm text-red-700">Matches the banned topic “{t.score.flags.banned_topic}”.</p>
      ) : null}
      {t.safety_status ? (
        <p className={`mt-1 text-sm ${t.safety_status === "block" ? "text-red-700" : "text-zinc-700"}`}>
          {SAFETY_LABEL[t.safety_status]}
          {t.safety_status !== "pass" && t.safety_reason ? ` — ${t.safety_reason}` : null}
        </p>
      ) : null}

      {t.score ? (
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer text-zinc-600">Score breakdown</summary>
          <table className="mt-1 text-sm">
            <tbody>
              {COMPONENTS.map((c) => (
                <tr key={c.key} title={c.hint}>
                  <td className="pr-4 text-zinc-600">{c.label}</td>
                  <td>{percent(t.score?.components[c.key])}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-1 text-xs text-zinc-500">
            Weights {t.score.weights_version}; missing data counts as 30. Scored by {t.score.model}.
          </p>
        </details>
      ) : null}

      {t.prompt ? (
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer text-zinc-600">The prompt, as typed</summary>
          <p className="mt-1 whitespace-pre-wrap rounded bg-zinc-50 p-2">{t.prompt.text}</p>
          {t.prompt.source_urls.length ? (
            <ul className="mt-1 list-disc pl-5">
              {t.prompt.source_urls.map((u) => (
                <li key={u}>
                  <a href={u} target="_blank" rel="noreferrer noopener" className="text-blue-700 underline">
                    {u}
                  </a>
                </li>
              ))}
            </ul>
          ) : null}
        </details>
      ) : null}

      {t.items.length ? (
        <ul className="mt-2 space-y-1 text-sm">
          {t.items.map((i) => (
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
      ) : null}

      {t.brief && !editing ? <BriefView brief={t.brief} /> : null}
      {editing ? (
        <BriefEditor
          initial={t.brief ?? defaultBrief(t)}
          onCancel={() => setEditing(false)}
          onSave={(b) =>
            run(async () => {
              await api(`/api/topics/${t.id}/brief`, { method: "PUT", body: b });
              setEditing(false);
              return "Brief saved.";
            })
          }
        />
      ) : null}

      {canAct && !hasVideo && t.status !== "rejected" ? (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          {t.status !== "shortlisted" ? (
            <button type="button" className="rounded border px-2 py-1" onClick={() => setStatus("shortlisted")}>
              Shortlist
            </button>
          ) : null}
          <button type="button" className="rounded border px-2 py-1" onClick={() => setStatus("rejected")}>
            Reject
          </button>
          {!editing ? (
            <button type="button" className="rounded border px-2 py-1" onClick={() => setEditing(true)}>
              {t.brief ? "Edit brief" : "Write a brief"}
            </button>
          ) : null}
          <input
            aria-label="Angle note"
            placeholder="Angle note (optional)"
            value={note}
            maxLength={1000}
            onChange={(e) => setNote(e.target.value)}
            className="min-w-48 flex-1 rounded border border-zinc-300 px-2 py-1"
          />
          {t.status !== "picked" ? (
            <button type="button" className="rounded border px-2 py-1" onClick={() => setStatus("picked", note)}>
              Pick for video
            </button>
          ) : null}
          <button type="button" className="rounded bg-zinc-900 px-3 py-1 text-white" onClick={generate}>
            Generate
          </button>
        </div>
      ) : null}
      {canAct && t.status === "rejected" ? (
        <div className="mt-3 text-sm">
          <button type="button" className="rounded border px-2 py-1" onClick={() => setStatus("new")}>
            Move back to the inbox
          </button>
        </div>
      ) : null}
      {hasVideo ? <p className="mt-2 text-sm text-zinc-600">On the board as a video.</p> : null}
    </li>
  );
}

function defaultBrief(t: Topic): Brief {
  return {
    title: t.title.slice(0, 120),
    angle: t.angle_note ?? "",
    key_questions: [],
    style: "photo_story",
    target_seconds: 45,
    tone: "",
  };
}

function BriefView({ brief }: { brief: Brief }) {
  return (
    <div className="mt-2 rounded bg-zinc-50 p-2 text-sm">
      <p>
        <span className="font-medium">Brief:</span> {brief.angle || "No angle yet."}
      </p>
      {brief.key_questions.length ? (
        <ul className="mt-1 list-disc pl-5">
          {brief.key_questions.map((q) => (
            <li key={q}>{q}</li>
          ))}
        </ul>
      ) : null}
      <p className="mt-1 text-xs text-zinc-500">
        {STYLE_LABEL[brief.style]} · {brief.target_seconds} seconds{brief.tone ? ` · ${brief.tone}` : ""}
      </p>
    </div>
  );
}

function BriefEditor({
  initial,
  onSave,
  onCancel,
}: {
  initial: Brief;
  onSave: (b: Brief) => void;
  onCancel: () => void;
}) {
  const [b, setB] = useState(initial);
  const [questions, setQuestions] = useState(initial.key_questions.join("\n"));
  return (
    <form
      className="mt-2 space-y-2 rounded border border-zinc-200 p-2 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ ...b, key_questions: parseQuestions(questions) });
      }}
    >
      <label className="block">
        Title
        <input
          required
          maxLength={120}
          value={b.title}
          onChange={(e) => setB({ ...b, title: e.target.value })}
          className="mt-0.5 w-full rounded border border-zinc-300 px-2 py-1"
        />
      </label>
      <label className="block">
        Angle
        <textarea
          maxLength={1000}
          rows={2}
          value={b.angle}
          onChange={(e) => setB({ ...b, angle: e.target.value })}
          className="mt-0.5 w-full rounded border border-zinc-300 px-2 py-1"
        />
      </label>
      <label className="block">
        Key questions (one per line)
        <textarea
          rows={4}
          value={questions}
          onChange={(e) => setQuestions(e.target.value)}
          className="mt-0.5 w-full rounded border border-zinc-300 px-2 py-1"
        />
      </label>
      <StyleFields style={b.style} seconds={b.target_seconds} tone={b.tone} onChange={(p) => setB({ ...b, ...p })} />
      <div className="flex gap-2">
        <button type="submit" className="rounded bg-zinc-900 px-3 py-1 text-white">
          Save brief
        </button>
        <button type="button" className="rounded border px-3 py-1" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function StyleFields({
  style,
  seconds,
  tone,
  onChange,
  allowDefault = false,
}: {
  style: Style | "";
  seconds: number | "";
  tone: string;
  onChange: (p: { style?: Style; target_seconds?: number; tone?: string }) => void;
  allowDefault?: boolean;
}) {
  return (
    <div className="flex flex-wrap gap-3">
      <label>
        Style{" "}
        <select
          value={style}
          onChange={(e) => onChange({ style: (e.target.value || undefined) as Style })}
          className="rounded border border-zinc-300 px-2 py-1"
        >
          {allowDefault ? <option value="">Channel default</option> : null}
          {STYLES.map((s) => (
            <option key={s} value={s}>
              {STYLE_LABEL[s]}
            </option>
          ))}
        </select>
      </label>
      <label>
        Length (seconds){" "}
        <input
          type="number"
          min={15}
          max={180}
          placeholder={allowDefault ? "default" : undefined}
          value={seconds}
          onChange={(e) => onChange({ target_seconds: e.target.value ? Number(e.target.value) : undefined })}
          className="w-24 rounded border border-zinc-300 px-2 py-1"
        />
      </label>
      <label className="min-w-48 flex-1">
        Tone{" "}
        <input
          maxLength={200}
          value={tone}
          placeholder="within the channel's tone"
          onChange={(e) => onChange({ tone: e.target.value })}
          className="w-full rounded border border-zinc-300 px-2 py-1"
        />
      </label>
    </div>
  );
}

function PromptBox({ onDone, onError }: { onDone: (msg: string) => void; onError: (msg: string | null) => void }) {
  const [text, setText] = useState("");
  const [style, setStyle] = useState<Style | "">("");
  const [seconds, setSeconds] = useState<number | "">("");
  const [tone, setTone] = useState("");
  const [links, setLinks] = useState("");
  const [images, setImages] = useState<Asset[]>([]);
  const [uploading, setUploading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [blocked, setBlocked] = useState<string | null>(null);

  async function attach(files: File[]) {
    setUploading(true);
    onError(null);
    for (const f of files.slice(0, 6 - images.length)) {
      try {
        const a = await uploadAsset(f);
        setImages((all) => [...all, a]);
      } catch (err) {
        onError(`${f.name}: ${err instanceof Error ? err.message : "upload failed"}`);
      }
    }
    setUploading(false);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    onError(null);
    setBlocked(null);
    setBusy(true);
    try {
      const options: Record<string, unknown> = {};
      if (style) options.style = style;
      if (seconds) options.target_seconds = seconds;
      if (tone.trim()) options.tone = tone.trim();
      const r = await api<PromptResult>("/api/topic-prompts", {
        method: "POST",
        body: { text, options, source_urls: parseLinks(links), asset_ids: images.map((a) => a.id) },
      });
      if (r.blocked) {
        setBlocked(`Blocked: ${r.safety_reason} (AI cost ${formatInr(r.cost_inr)})`);
        return;
      }
      setText("");
      setLinks("");
      setImages([]);
      const parts = [`Brief ready: “${r.topic?.brief?.title ?? ""}”. Edit it, then press Generate.`];
      if (r.note) parts.push(r.note);
      if (r.safety_status === "review") parts.push(`A person must check it: ${r.safety_reason}`);
      parts.push(`AI cost ${formatInr(r.cost_inr)}.`);
      onDone(parts.join(" "));
    } catch (err) {
      onError(err instanceof Error ? err.message : "Couldn't start from that prompt.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="rounded border border-zinc-200 p-3">
      <summary className="cursor-pointer font-medium">New video from a prompt</summary>
      <form className="mt-2 space-y-2 text-sm" onSubmit={submit}>
        <label className="block">
          Your idea
          <textarea
            required
            minLength={3}
            maxLength={2000}
            rows={3}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="e.g. Why does the Moon look bigger near the horizon?"
            className="mt-0.5 w-full rounded border border-zinc-300 px-2 py-1"
          />
        </label>
        <StyleFields
          allowDefault
          style={style}
          seconds={seconds}
          tone={tone}
          onChange={(p) => {
            if ("style" in p) setStyle(p.style ?? "");
            if ("target_seconds" in p) setSeconds(p.target_seconds ?? "");
            if ("tone" in p) setTone(p.tone ?? "");
          }}
        />
        <label className="block">
          Links to start research from (optional, up to 5)
          <textarea
            rows={2}
            value={links}
            onChange={(e) => setLinks(e.target.value)}
            placeholder="https://…"
            className="mt-0.5 w-full rounded border border-zinc-300 px-2 py-1"
          />
        </label>
        <label className="block">
          Your own pictures (optional, up to 6; they go into Assets as your own photos)
          <input
            type="file"
            multiple
            accept="image/jpeg,image/png,image/webp"
            disabled={uploading || images.length >= 6}
            onChange={(e) => {
              void attach(Array.from(e.target.files ?? []));
              e.target.value = "";
            }}
            className="mt-0.5 block w-full"
          />
        </label>
        {images.length ? (
          <ul className="flex flex-wrap gap-2">
            {images.map((a) => (
              <li key={a.id} className="w-20 text-xs">
                <Thumb asset={a} />
                <button
                  type="button"
                  onClick={() => setImages((all) => all.filter((x) => x.id !== a.id))}
                  className="underline"
                >
                  Detach
                </button>
              </li>
            ))}
          </ul>
        ) : null}
        <p className="text-xs text-zinc-500">
          Your prompt is saved exactly as typed and screened against the channel’s banned topics. Pictures are checked
          and safety-screened like any upload.
        </p>
        {blocked ? (
          <p role="alert" className="text-sm text-red-700">
            {blocked}
          </p>
        ) : null}
        <button
          type="submit"
          disabled={busy || uploading}
          className="rounded bg-zinc-900 px-3 py-1.5 text-white disabled:opacity-50"
        >
          {busy ? "Writing the brief…" : uploading ? "Uploading pictures…" : "Make a brief"}
        </button>
      </form>
    </details>
  );
}
