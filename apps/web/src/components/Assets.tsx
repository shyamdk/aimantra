"use client";

import { useCallback, useEffect, useState } from "react";

import { useSession } from "@/components/SessionProvider";
import {
  type Asset,
  type AssetMeta,
  durationLabel,
  ORIGIN_HELP,
  ORIGIN_LABEL,
  type Origin,
  parseTags,
  SAFETY_LABEL,
  sizeLabel,
  uploadAsset,
} from "@/lib/assets";
import { formatWhen } from "@/lib/format";
import { api } from "@/lib/session";

const ORIGINS = Object.keys(ORIGIN_LABEL) as Origin[];

/** The asset library (F7, music from F8): upload pictures and music with where they came from, find
 * them, fix their details. */
export function Assets() {
  const { can } = useSession();
  const [assets, setAssets] = useState<Asset[] | null>(null);
  const [q, setQ] = useState("");
  const [showRemoved, setShowRemoved] = useState(false);
  const [kind, setKind] = useState<"" | "image" | "music">("");
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const edit = can("assets.edit");

  const load = useCallback(() => {
    const params = new URLSearchParams();
    if (q.trim()) params.set("q", q.trim());
    if (showRemoved) params.set("removed", "true");
    if (kind) params.set("kind", kind);
    api<Asset[]>(`/api/assets?${params}`)
      .then((a) => {
        setAssets(a);
        setError(null);
      })
      .catch((e: Error) => setError(e.message));
  }, [q, showRemoved, kind]);

  useEffect(() => {
    load();
  }, [load]);

  // the safety check runs in the background: look again while any picture is still being checked
  const checking = assets?.some((a) => a.safety_status === "pending") ?? false;
  useEffect(() => {
    if (!checking) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [checking, load]);

  const replace = (a: Asset) => setAssets((all) => (all ?? []).map((x) => (x.id === a.id ? a : x)));

  return (
    <div className="max-w-5xl space-y-4">
      {edit ? <UploadForm onUploaded={load} /> : null}
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <input
          type="search"
          aria-label="Search the library"
          placeholder="Search descriptions, tags, credits…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          className="w-72 rounded border border-zinc-300 px-2 py-1"
        />
        <label className="flex items-center gap-1">
          Show
          <select
            aria-label="Kind"
            value={kind}
            onChange={(e) => setKind(e.target.value as "" | "image" | "music")}
            className="rounded border border-zinc-300 p-1"
          >
            <option value="">everything</option>
            <option value="image">pictures</option>
            <option value="music">music</option>
          </select>
        </label>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={showRemoved} onChange={(e) => setShowRemoved(e.target.checked)} />
          Show removed
        </label>
      </div>
      {error ? (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      ) : null}
      {assets === null ? (
        <p className="text-zinc-500">Loading…</p>
      ) : assets.length === 0 ? (
        <p className="text-zinc-500">{showRemoved ? "Nothing removed." : "Nothing here yet. Upload the first one."}</p>
      ) : (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {assets.map((a) => (
            <li key={a.id} className="rounded border border-zinc-200 p-2 text-sm">
              <button
                type="button"
                className="block w-full text-left"
                onClick={() => setOpen(open === a.id ? null : a.id)}
              >
                <Thumb asset={a} />
                <span className="mt-1 block truncate font-medium">{a.description || a.filename || "Untitled"}</span>
              </button>
              <Status asset={a} />
              {open === a.id ? <AssetDetails asset={a} onChange={replace} onGone={load} /> : null}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function Thumb({ asset, className = "" }: { asset: Asset; className?: string }) {
  if (asset.kind === "music")
    return (
      <div
        className={`flex aspect-square w-full flex-col items-center justify-center rounded bg-zinc-100 text-zinc-500 ${className}`}
      >
        <span aria-hidden className="text-3xl">
          ♪
        </span>
        <span className="text-xs">Music · {durationLabel(asset.duration_ms)}</span>
      </div>
    );
  // a blocked picture is blurred: people can see why without being shown it in full
  const blur = asset.safety_status === "block" ? "blur-md" : "";
  return (
    // eslint-disable-next-line @next/next/no-img-element -- served by the API behind sign-in
    <img
      src={`/api/assets/${asset.id}/thumb`}
      alt={asset.description || asset.filename || "Uploaded picture"}
      className={`aspect-square w-full rounded bg-zinc-100 object-cover ${blur} ${className}`}
    />
  );
}

function Status({ asset }: { asset: Asset }) {
  const tone =
    asset.safety_status === "block"
      ? "text-red-700"
      : asset.safety_status === "review" || !asset.provenance_ok
        ? "text-amber-700"
        : "text-zinc-500";
  return (
    <p className={`text-xs ${tone}`}>
      {SAFETY_LABEL[asset.safety_status]}
      {asset.provenance_ok ? "" : " · source details missing"}
      {asset.used_in
        ? asset.kind === "music"
          ? ` · in ${asset.used_in} voice-over${asset.used_in === 1 ? "" : "s"}`
          : ` · in ${asset.used_in} scene${asset.used_in === 1 ? "" : "s"}`
        : ""}
      {asset.removed ? " · removed" : ""}
    </p>
  );
}

function MetaFields({ meta, onChange }: { meta: AssetMeta; onChange: (m: AssetMeta) => void }) {
  return (
    <div className="space-y-2">
      <label className="block">
        Where it came from
        <select
          value={meta.origin}
          onChange={(e) => onChange({ ...meta, origin: e.target.value as Origin })}
          className="mt-0.5 block w-full rounded border border-zinc-300 p-1"
        >
          {ORIGINS.map((o) => (
            <option key={o} value={o}>
              {ORIGIN_LABEL[o]}
            </option>
          ))}
        </select>
        <span className="text-xs text-zinc-500">{ORIGIN_HELP[meta.origin]}</span>
      </label>
      <label className="block">
        Licence
        <input
          value={meta.licence}
          maxLength={255}
          onChange={(e) => onChange({ ...meta, licence: e.target.value })}
          placeholder={meta.origin === "own" ? "Own work" : "e.g. Unsplash licence, CC BY 4.0"}
          className="mt-0.5 block w-full rounded border border-zinc-300 px-2 py-1"
        />
      </label>
      <label className="block">
        Link to the source
        <input
          type="url"
          value={meta.source_url ?? ""}
          onChange={(e) => onChange({ ...meta, source_url: e.target.value || null })}
          placeholder="https://…"
          className="mt-0.5 block w-full rounded border border-zinc-300 px-2 py-1"
        />
      </label>
      <label className="block">
        Credit
        <input
          value={meta.credit}
          maxLength={255}
          onChange={(e) => onChange({ ...meta, credit: e.target.value })}
          placeholder="e.g. NASA/JPL-Caltech"
          className="mt-0.5 block w-full rounded border border-zinc-300 px-2 py-1"
        />
      </label>
    </div>
  );
}

const EMPTY_META: AssetMeta = { origin: "own", licence: "", source_url: null, credit: "", tags: [], description: "" };

function UploadForm({ onUploaded }: { onUploaded: () => void }) {
  const [files, setFiles] = useState<File[]>([]);
  const [meta, setMeta] = useState<AssetMeta>(EMPTY_META);
  const [tags, setTags] = useState("");
  const [busy, setBusy] = useState(false);
  const [notes, setNotes] = useState<string[]>([]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    const out: string[] = [];
    for (const f of files) {
      try {
        await uploadAsset(f, { ...meta, tags: parseTags(tags) });
        out.push(
          f.type.startsWith("audio/")
            ? `${f.name}: uploaded; an Owner or Reviewer listens to it and clears it before it's used.`
            : `${f.name}: uploaded; the safety check runs now.`,
        );
      } catch (err) {
        out.push(`${f.name}: ${err instanceof Error ? err.message : "upload failed"}`);
      }
    }
    setNotes(out);
    setFiles([]);
    setBusy(false);
    onUploaded();
  }

  return (
    <details className="rounded border border-zinc-200 p-3" open>
      <summary className="cursor-pointer font-medium">Upload pictures or music</summary>
      <form className="mt-2 grid gap-3 text-sm sm:grid-cols-2" onSubmit={submit}>
        <div className="space-y-2">
          <label className="block">
            Pictures (JPEG, PNG or WebP; up to 20 MB; at least 720 pixels on the short side) or music (MP3, WAV, M4A,
            FLAC or OGG; up to 40 MB)
            <input
              type="file"
              multiple
              accept="image/jpeg,image/png,image/webp,audio/mpeg,audio/wav,audio/x-wav,audio/mp4,audio/x-m4a,audio/flac,audio/ogg,.mp3,.wav,.m4a,.flac,.ogg"
              onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
              className="mt-0.5 block w-full"
            />
          </label>
          <label className="block">
            Tags (comma-separated)
            <input
              value={tags}
              onChange={(e) => setTags(e.target.value)}
              placeholder="moon, crater"
              className="mt-0.5 block w-full rounded border border-zinc-300 px-2 py-1"
            />
          </label>
          <p className="text-xs text-zinc-500">
            Location, camera and other hidden details are removed from every picture. Each one is safety-checked and
            described by AI (about ₹0.06 each).
          </p>
        </div>
        <MetaFields meta={meta} onChange={setMeta} />
        <div className="sm:col-span-2">
          <button
            type="submit"
            disabled={busy || files.length === 0}
            className="rounded bg-zinc-900 px-3 py-1.5 text-white disabled:opacity-50"
          >
            {busy ? "Uploading…" : files.length > 1 ? `Upload ${files.length} pictures` : "Upload"}
          </button>
          {notes.length ? (
            <ul className="mt-2 space-y-0.5 text-xs" aria-live="polite">
              {notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          ) : null}
        </div>
      </form>
    </details>
  );
}

function AssetDetails({ asset, onChange, onGone }: { asset: Asset; onChange: (a: Asset) => void; onGone: () => void }) {
  const { can, me } = useSession();
  const [meta, setMeta] = useState<AssetMeta>({
    origin: asset.origin,
    licence: asset.licence,
    source_url: asset.source_url,
    credit: asset.credit,
    tags: asset.tags,
    description: asset.description,
  });
  const [tags, setTags] = useState(asset.tags.join(", "));
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const edit = can("assets.edit") && !asset.removed;
  const mine = me?.user.id === asset.uploaded_by || me?.user.role === "owner";

  const act = (path: string, body?: unknown) =>
    api<Asset>(`/api/assets/${asset.id}/${path}`, { method: "POST", body })
      .then((a) => {
        onChange(a);
        setMsg(null);
        if (path === "remove" || path === "restore") onGone();
      })
      .catch((e: Error) => setMsg(e.message));

  return (
    <div className="mt-2 space-y-2 border-t border-zinc-200 pt-2 text-xs">
      <p className="text-zinc-500">
        {asset.kind === "music" ? durationLabel(asset.duration_ms) : `${asset.width}×${asset.height}`} ·{" "}
        {sizeLabel(asset.bytes)} · {asset.uploaded_by_name}, {formatWhen(asset.created_at)}
      </p>
      {asset.safety_reason ? <p>Safety check: {asset.safety_reason}</p> : null}
      {asset.provenance_problem ? <p className="text-amber-700">{asset.provenance_problem}</p> : null}
      {asset.kind === "music" ? (
        <audio controls preload="none" src={`/api/assets/${asset.id}/file`} className="w-full">
          <track kind="captions" />
        </audio>
      ) : (
        <a href={`/api/assets/${asset.id}/file`} target="_blank" rel="noreferrer" className="underline">
          Open full size
        </a>
      )}
      {edit ? (
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            api<Asset>(`/api/assets/${asset.id}`, { method: "PUT", body: { ...meta, tags: parseTags(tags) } })
              .then((a) => {
                onChange(a);
                setMsg("Saved.");
              })
              .catch((err: Error) => setMsg(err.message));
          }}
        >
          <label className="block">
            Description
            <textarea
              rows={2}
              value={meta.description}
              onChange={(e) => setMeta({ ...meta, description: e.target.value })}
              className="mt-0.5 block w-full rounded border border-zinc-300 px-1"
            />
          </label>
          <label className="block">
            Tags
            <input
              value={tags}
              onChange={(e) => setTags(e.target.value)}
              className="mt-0.5 block w-full rounded border border-zinc-300 px-1"
            />
          </label>
          <MetaFields meta={meta} onChange={setMeta} />
          <button type="submit" className="rounded bg-zinc-900 px-2 py-1 text-white">
            Save details
          </button>
        </form>
      ) : null}
      {asset.safety_status === "review" && can("assets.clear") ? (
        <div className="space-y-1 rounded bg-amber-50 p-2">
          <label className="block">
            What did you check?
            <input
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="mt-0.5 block w-full rounded border border-zinc-300 px-1"
            />
          </label>
          <button
            type="button"
            disabled={!note.trim()}
            onClick={() => act("clear", { note })}
            className="rounded border px-2 py-0.5 disabled:opacity-50"
          >
            Allow this picture
          </button>
        </div>
      ) : null}
      {asset.safety_status === "review" && edit ? (
        <button type="button" onClick={() => act("rescreen")} className="mr-2 rounded border px-2 py-0.5">
          Check again
        </button>
      ) : null}
      {asset.removed ? (
        <button type="button" onClick={() => act("restore")} className="rounded border px-2 py-0.5">
          Restore
        </button>
      ) : mine && can("assets.edit") ? (
        <button type="button" onClick={() => act("remove")} className="rounded border px-2 py-0.5 text-red-700">
          Remove
        </button>
      ) : null}
      {msg ? <p role="status">{msg}</p> : null}
    </div>
  );
}
