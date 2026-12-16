"use client";

import { useCallback, useEffect, useState } from "react";

import { useSession } from "@/components/SessionProvider";
import { formatWhen } from "@/lib/format";
import { api } from "@/lib/session";
import { isBusy, type Render, RENDER_POLL_MS, renderStatus, seconds, type VideoState } from "@/lib/video";

/** The video (F9): render it from the approved script, voice-over and pictures, watch it, and see the
 * quality checks next to it. A render with the very same inputs is reused rather than made again. */
export function VideoRender({ id }: { id: string }) {
  const { can } = useSession();
  const [data, setData] = useState<VideoState | null | undefined>(undefined);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    () =>
      api<VideoState | null>(`/api/videos/${id}/video`)
        .then(setData)
        .catch((e: Error) => setMsg(e.message)),
    [id],
  );

  useEffect(() => {
    load();
  }, [load]);

  const running = isBusy(data?.render?.status);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => load(), RENDER_POLL_MS);
    return () => clearInterval(t);
  }, [running, load]);

  if (data === undefined) return <p className="text-zinc-500">Loading…</p>;
  if (data === null) return <p className="text-zinc-500">The video is rendered once the script is approved.</p>;

  async function make() {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api<{ render: Render; reused: boolean }>(`/api/videos/${id}/render`, { method: "POST" });
      if (r.reused) setMsg(`Nothing has changed since render #${r.render.number}, so it was kept.`);
      await load();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Couldn't start the render.");
    } finally {
      setBusy(false);
    }
  }

  const r = data.render;
  const label = !r ? "Render the video" : r.status === "failed" ? "Try again" : "Render again";
  return (
    <div className="space-y-4 text-sm">
      <p className="text-zinc-600">
        Script v{data.version_number} · target {data.target_seconds} s. The video is timed by the voice-over and uses
        the pictures chosen for each scene and the channel&apos;s style.
      </p>
      {data.setup_problem ? (
        <p role="alert" className="rounded border border-amber-300 bg-amber-50 p-2 text-amber-900">
          Setup needed: {data.setup_problem}
        </p>
      ) : null}
      {data.why_not && !running ? <p className="text-zinc-700">{data.why_not}</p> : null}
      {can("video.render") ? (
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={make}
            disabled={busy || !data.can_render}
            className="rounded bg-zinc-900 px-3 py-1 text-white disabled:opacity-50"
          >
            {label}
          </button>
          {r?.status === "ready" && data.stale ? (
            <span className="text-xs text-amber-700">
              The voice-over, pictures or channel style changed since this render.
            </span>
          ) : null}
        </div>
      ) : null}
      {msg ? <p role="status">{msg}</p> : null}
      {r ? <RenderView key={r.id} r={r} /> : <p className="text-zinc-500">Not rendered yet.</p>}
      {data.history.length > 1 ? (
        <details>
          <summary className="cursor-pointer text-zinc-600">Earlier renders ({data.history.length - 1})</summary>
          <ul className="mt-1 space-y-0.5 text-xs text-zinc-600">
            {data.history.slice(1).map((h) => (
              <li key={h.id}>
                #{h.number} for script v{h.version_number}: {renderStatus({ ...h, queue_position: null })}
                {h.render_ms != null ? `, made in ${seconds(h.render_ms)}` : ""} · {h.created_by_name},{" "}
                {formatWhen(h.created_at)}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

function RenderView({ r }: { r: Render }) {
  const failed = r.checks.filter((c) => !c.ok);
  return (
    <div className="space-y-2">
      <p>
        <span className="font-medium">Render #{r.number}</span> · {renderStatus(r)}
        {isBusy(r.status) ? "…" : ""}
        {r.error ? ` · ${r.error}` : ""}
      </p>
      {r.has_file ? (
        <div className="flex flex-wrap items-start gap-4">
          <video
            controls
            preload="metadata"
            src={`/api/renders/${r.id}/file`}
            className="w-64 rounded border border-zinc-200 bg-black"
            aria-label={`Render ${r.number}`}
          />
          <div className="min-w-64 flex-1 space-y-2">
            {failed.length ? (
              <p role="alert" className="rounded border border-red-300 bg-red-50 p-2 text-red-900">
                This render can&apos;t be approved until every check passes.
              </p>
            ) : null}
            <table className="w-full text-xs">
              <caption className="sr-only">Quality checks</caption>
              <tbody>
                {r.checks.map((c) => (
                  <tr key={c.key} className="border-b border-zinc-100 align-top">
                    <td className="py-1 pr-2">{c.ok ? "✓" : "✗"}</td>
                    <th scope="row" className="py-1 pr-2 text-left font-medium">
                      {c.label}
                    </th>
                    <td className="py-1 pr-2">
                      {c.value}
                      <span className="text-zinc-500"> (expected {c.expected})</span>
                      {c.reason ? <div className="text-red-700">{c.reason}</div> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-xs text-zinc-500">
              {seconds(r.duration_ms)} long · made in {seconds(r.render_ms)}
              {r.concurrency ? ` (${r.concurrency} at once)` : ""} · {((r.bytes ?? 0) / 1024 / 1024).toFixed(1)} MB ·
              renderer {r.renderer_version} · sha256 {r.sha256?.slice(0, 12)}… · {r.created_by_name},{" "}
              {formatWhen(r.created_at)}
            </p>
          </div>
        </div>
      ) : null}
    </div>
  );
}
