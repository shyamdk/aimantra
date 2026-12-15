"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useSession } from "@/components/SessionProvider";
import type { Asset } from "@/lib/assets";
import { type AudioState, lengthProblem, seconds, STATUS_LABEL, type Track, wordAt } from "@/lib/audio";
import { formatWhen } from "@/lib/format";
import { api } from "@/lib/session";

/** The voice-over for the approved script (F8): make it, hear it with the captions' timing, redo one
 * scene, and lay music under it. */
export function Voice({ id }: { id: string }) {
  const { can } = useSession();
  const [data, setData] = useState<AudioState | null | undefined>(undefined);
  const [music, setMusic] = useState<Asset[]>([]);
  const [musicId, setMusicId] = useState<string>("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const edit = can("audio.edit") && (data?.editable ?? false);

  const load = useCallback(
    (first = false) =>
      api<AudioState | null>(`/api/videos/${id}/audio`)
        .then((d) => {
          setData(d);
          if (first) setMusicId(d?.track?.music_asset_id ?? "");
        })
        .catch((e: Error) => setMsg(e.message)),
    [id],
  );

  useEffect(() => {
    load(true);
    api<Asset[]>("/api/assets?usable=true&kind=music")
      .then(setMusic)
      .catch(() => undefined);
  }, [load]);

  // the voice-over is made in the background: look again until it's finished
  const running = data?.track?.status === "queued" || data?.track?.status === "working";
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => load(), 2000);
    return () => clearInterval(t);
  }, [running, load]);

  if (data === undefined) return <p className="text-zinc-500">Loading…</p>;
  if (data === null) return <p className="text-zinc-500">The voice-over is made once the script is approved.</p>;

  async function make(redo_scene?: number) {
    setBusy(true);
    setMsg(null);
    try {
      await api<Track>(`/api/videos/${id}/audio`, {
        method: "POST",
        body: { music_asset_id: musicId || null, redo_scene: redo_scene ?? null },
      });
      await load();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Couldn't start the voice-over.");
    } finally {
      setBusy(false);
    }
  }

  const track = data.track;
  return (
    <div className="space-y-4 text-sm">
      <p className="text-zinc-600">
        Script v{data.version_number} · voice: {data.voice_label}
        {data.voice_paid ? " (paid per character)" : ""}. The voice is set in Settings → Channel.
        {data.why_not ? ` ${data.why_not}` : ""}
      </p>
      {data.setup_problem ? (
        <p role="alert" className="rounded border border-amber-300 bg-amber-50 p-2 text-amber-900">
          Setup needed: {data.setup_problem}
        </p>
      ) : null}
      {edit ? (
        <div className="flex flex-wrap items-center gap-3">
          <label>
            Music{" "}
            <select
              aria-label="Music"
              value={musicId}
              onChange={(e) => setMusicId(e.target.value)}
              className="rounded border border-zinc-300 p-1"
            >
              <option value="">No music</option>
              {music.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.filename || m.description || "Untitled"}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={() => make()}
            disabled={busy || running || !!data.setup_problem}
            className="rounded bg-zinc-900 px-3 py-1 text-white disabled:opacity-50"
          >
            {track ? "Make it again" : "Make the voice-over"}
          </button>
          {music.length === 0 ? (
            <span className="text-xs text-zinc-500">Upload music in Assets to use a music bed.</span>
          ) : null}
        </div>
      ) : null}
      {msg ? <p role="status">{msg}</p> : null}
      {track ? (
        <TrackView key={track.id} track={track} data={data} edit={edit && !running && !busy} onRedo={make} />
      ) : (
        <p className="text-zinc-500">No voice-over yet.</p>
      )}
      {data.history.length > 1 ? (
        <details>
          <summary className="cursor-pointer text-zinc-600">Earlier voice-overs ({data.history.length - 1})</summary>
          <ul className="mt-1 space-y-0.5 text-xs text-zinc-600">
            {data.history.slice(1).map((h) => (
              <li key={h.id}>
                #{h.number} for script v{h.version_number}: {STATUS_LABEL[h.status]}, {h.voice_label}
                {h.redo_scene != null ? `, scene ${h.redo_scene + 1} redone` : ""}
                {h.music_name ? `, music ${h.music_name}` : ""}, ₹{h.cost_inr.toFixed(2)} · {h.created_by_name},{" "}
                {formatWhen(h.created_at)}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

function TrackView({
  track,
  data,
  edit,
  onRedo,
}: {
  track: Track;
  data: AudioState;
  edit: boolean;
  onRedo: (scene: number) => void;
}) {
  const player = useRef<HTMLAudioElement>(null);
  const [now, setNow] = useState(-1);
  const current = wordAt(track.words, now);

  if (track.status !== "ready")
    return (
      <p role="status" className={track.status === "failed" ? "text-red-700" : "text-zinc-600"}>
        Voice-over #{track.number}: {STATUS_LABEL[track.status]}
        {track.status === "failed" && track.error ? ` · ${track.error}` : ""}
        {track.status === "queued" || track.status === "working" ? "…" : ""}
      </p>
    );

  const src = `/api/audio/${track.id}/${track.has_mix ? "mix" : "voice"}`;
  const playFrom = (ms: number) => {
    const a = player.current;
    if (!a) return;
    a.currentTime = ms / 1000;
    void a.play().catch(() => undefined);
  };
  const lufs = track.has_mix ? track.mix_lufs : track.lufs;
  const peak = track.has_mix ? track.mix_true_peak : track.true_peak;
  const caption = track.words.filter((w) => current >= 0 && Math.abs(track.words.indexOf(w) - current) <= 3);

  return (
    <div className="space-y-3">
      <p className="text-zinc-600">
        Voice-over #{track.number} · {seconds(track.duration_ms)}
        {track.music_name ? ` · music: ${track.music_name}` : ""} · ₹{track.cost_inr.toFixed(2)} ·{" "}
        {track.created_by_name}, {formatWhen(track.created_at)}
      </p>
      <audio
        ref={player}
        controls
        preload="metadata"
        src={src}
        onTimeUpdate={(e) => setNow(e.currentTarget.currentTime * 1000)}
        className="w-full"
      >
        <track kind="captions" />
      </audio>
      <p aria-live="off" className="min-h-6 rounded bg-zinc-900 px-2 py-1 text-center text-white">
        {caption.map((w) => (
          <span key={`${w.s}-${w.w}`} className={track.words[current] === w ? "text-yellow-300" : ""}>
            {w.w}{" "}
          </span>
        ))}
      </p>
      {lengthProblem(track.duration_ms, data.target_seconds) ? (
        <p className="text-amber-700">{lengthProblem(track.duration_ms, data.target_seconds)}</p>
      ) : null}
      <p className={track.loudness_ok ? "text-zinc-600" : "text-amber-700"}>
        Loudness {lufs?.toFixed(1)} LUFS, peak {peak?.toFixed(1)} dBTP:{" "}
        {track.loudness_ok
          ? "within target"
          : `outside the target of ${data.target_lufs} ± ${data.tolerance} LUFS; try making it again`}
        .
      </p>
      <ol className="space-y-2">
        {track.scenes.map((s) => (
          <li key={s.index} className="rounded border border-zinc-200 p-2">
            <div className="flex items-start justify-between gap-2">
              <div>
                <span className="font-medium">Scene {s.index + 1}</span>{" "}
                <span className="text-xs text-zinc-500">
                  {seconds(s.start_ms)}–{seconds(s.end_ms)}
                  {s.new ? "" : " · reused"}
                </span>
                <p>{s.text}</p>
                {s.spoken && s.spoken !== s.text ? <p className="text-xs text-zinc-500">Said as: {s.spoken}</p> : null}
              </div>
              <div className="flex shrink-0 gap-1">
                <button
                  type="button"
                  onClick={() => playFrom(s.start_ms)}
                  className="rounded border border-zinc-300 px-2 py-0.5"
                  aria-label={`Play scene ${s.index + 1}`}
                >
                  Play
                </button>
                {edit && s.spoken ? (
                  <button
                    type="button"
                    onClick={() => onRedo(s.index)}
                    className="rounded border border-zinc-300 px-2 py-0.5"
                    aria-label={`Redo scene ${s.index + 1}`}
                  >
                    Redo
                  </button>
                ) : null}
              </div>
            </div>
          </li>
        ))}
      </ol>
      {track.provider === "kokoro" ? (
        <p className="text-xs text-zinc-500">
          The free voice reads the same words the same way each time: to change how a scene sounds, edit the
          pronunciation list in Settings → Channel or the script, then redo the scene.
        </p>
      ) : null}
    </div>
  );
}
