"use client";

import { useCallback, useEffect, useState } from "react";

import { Thumb } from "@/components/Assets";
import { useSession } from "@/components/SessionProvider";
import {
  type Asset,
  type Crop,
  DEFAULT_CROP,
  frameStyle,
  type MakeInfo,
  PICTURE_STATUS,
  picturesBusy,
  SAFETY_LABEL,
  type SceneVisual,
  type Suggestion,
  type SuggestResult,
  type Visuals as VisualsData,
} from "@/lib/assets";
import { api } from "@/lib/session";

/** Pictures for the approved script's photo scenes (F7): pick, frame for 9:16, or ask the AI. */
export function Visuals({ id }: { id: string }) {
  const { can } = useSession();
  const [data, setData] = useState<VisualsData | null | undefined>(undefined);
  const [library, setLibrary] = useState<Asset[]>([]);
  const [suggestions, setSuggestions] = useState<Suggestion[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const edit = can("assets.edit") && (data?.editable ?? false);

  const load = useCallback(() => {
    api<VisualsData | null>(`/api/videos/${id}/visuals`)
      .then(setData)
      .catch((e: Error) => setMsg(e.message));
  }, [id]);

  useEffect(() => {
    load();
    api<Asset[]>("/api/assets?usable=true&kind=image")
      .then(setLibrary)
      .catch(() => undefined);
  }, [load]);

  // While a picture is being drawn or checked, look again every few seconds.
  const drawing = data ? picturesBusy(data) : false;
  useEffect(() => {
    if (!drawing) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [drawing, load]);

  if (data === undefined) return <p className="text-zinc-500">Loading…</p>;
  if (data === null) return <p className="text-zinc-500">Pictures are chosen once the script is approved.</p>;

  const pictureScenes = data.scenes.filter((s) => s.needs_picture);
  const attached = new Set(data.prompt_asset_ids);
  const ordered = [...library].sort((a, b) => Number(attached.has(b.id)) - Number(attached.has(a.id)));

  async function suggest() {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api<SuggestResult>(`/api/videos/${id}/suggest-pictures`, { method: "POST" });
      setSuggestions(r.suggestions);
      setMsg(
        `Looked at ${r.considered} picture${r.considered === 1 ? "" : "s"}; ${r.suggestions.length} suggestion${r.suggestions.length === 1 ? "" : "s"} (AI cost ₹${r.cost_inr.toFixed(2)}).`,
      );
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "The AI couldn't suggest pictures.");
    } finally {
      setBusy(false);
    }
  }

  const save = (scene: number, asset_id: string, crop: Crop) =>
    api<VisualsData>(`/api/videos/${id}/scenes/${scene}/picture`, { method: "PUT", body: { asset_id, crop } })
      .then((d) => {
        setData(d);
        setMsg(null);
      })
      .catch((e: Error) => setMsg(e.message));

  const makePicture = (scene: number) =>
    api<VisualsData>(`/api/videos/${id}/scenes/${scene}/make-picture`, { method: "POST" })
      .then((d) => {
        setData(d);
        setMsg(null);
      })
      .catch((e: Error) => setMsg(e.message));

  const clear = (scene: number) =>
    api<VisualsData>(`/api/videos/${id}/scenes/${scene}/picture`, { method: "DELETE" })
      .then(setData)
      .catch((e: Error) => setMsg(e.message));

  return (
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-zinc-600">
          Script v{data.version_number}: {pictureScenes.length} of {data.scenes.length} scenes use a picture.
          {data.why_not ? ` ${data.why_not}` : ""}
        </p>
        {edit && pictureScenes.length ? (
          <button
            type="button"
            onClick={suggest}
            disabled={busy}
            className="rounded border border-zinc-300 px-2 py-1 disabled:opacity-50"
          >
            {busy ? "Looking at the pictures…" : "Suggest pictures"}
          </button>
        ) : null}
      </div>
      {msg ? <p role="status">{msg}</p> : null}
      {data.make?.enabled && pictureScenes.some((s) => s.can_make) ? (
        <div className="rounded bg-zinc-50 p-2 text-xs text-zinc-600">
          {data.make.problem ? (
            <p className="text-amber-800">{data.make.problem}</p>
          ) : (
            <p>
              Illustrated scenes can be drawn by the free picture model on the studio Mac, in the channel&apos;s style:{" "}
              <span className="italic">{data.make.style}</span> (change it in Settings → Channel). Check each picture
              matches the scene before you use it: the model can draw the usual look of a thing instead of the one in
              the script.
            </p>
          )}
        </div>
      ) : null}
      {pictureScenes.length === 0 ? (
        <p className="text-zinc-500">This script is all drawn or animated text; it needs no pictures.</p>
      ) : (
        <ol className="space-y-4">
          {pictureScenes.map((s) => (
            <SceneRow
              key={`${s.scene_index}:${s.asset?.id ?? ""}:${JSON.stringify(s.crop)}`}
              scene={s}
              edit={edit}
              library={ordered}
              attached={attached}
              suggestions={(suggestions ?? []).filter((x) => x.scene_index === s.scene_index)}
              make={edit ? (data.make ?? null) : null}
              onMake={() => makePicture(s.scene_index)}
              onSave={(asset, crop) => save(s.scene_index, asset, crop)}
              onClear={() => clear(s.scene_index)}
            />
          ))}
        </ol>
      )}
    </div>
  );
}

function SceneRow({
  scene,
  edit,
  library,
  attached,
  suggestions,
  make,
  onMake,
  onSave,
  onClear,
}: {
  scene: SceneVisual;
  edit: boolean;
  library: Asset[];
  attached: Set<string>;
  suggestions: Suggestion[];
  make: MakeInfo | null;
  onMake: () => void;
  onSave: (assetId: string, crop: Crop) => void;
  onClear: () => void;
}) {
  const [picking, setPicking] = useState(false);
  const [crop, setCrop] = useState<Crop>(scene.crop ?? DEFAULT_CROP);

  return (
    <li className="rounded border border-zinc-200 p-3">
      <p className="font-medium">Scene {scene.scene_index + 1}</p>
      <p className="text-zinc-700">{scene.narration}</p>
      {scene.hint ? <p className="text-xs text-zinc-500">Should show: {scene.hint}</p> : null}
      <div className="mt-2 flex flex-wrap gap-4">
        {scene.asset ? (
          <>
            <FocusPicker asset={scene.asset} crop={crop} onChange={edit ? setCrop : undefined} />
            <Frame asset={scene.asset} crop={crop} />
            <div className="space-y-2 text-xs">
              <p className="max-w-56">{scene.asset.description || scene.asset.filename}</p>
              {scene.asset.credit ? <p className="text-zinc-500">Credit: {scene.asset.credit}</p> : null}
              {edit ? (
                <>
                  <label className="block">
                    Zoom {crop.zoom.toFixed(1)}×
                    <input
                      type="range"
                      min={1}
                      max={3}
                      step={0.1}
                      value={crop.zoom}
                      onChange={(e) => setCrop({ ...crop, zoom: Number(e.target.value) })}
                      className="block"
                    />
                  </label>
                  <button
                    type="button"
                    onClick={() => scene.asset && onSave(scene.asset.id, crop)}
                    className="rounded bg-zinc-900 px-2 py-1 text-white"
                  >
                    Save framing
                  </button>{" "}
                  <button type="button" onClick={onClear} className="rounded border px-2 py-1">
                    Remove picture
                  </button>
                </>
              ) : null}
            </div>
          </>
        ) : (
          <p className="text-amber-700">No picture yet.</p>
        )}
      </div>
      {suggestions.length ? (
        <div className="mt-3">
          <p className="text-xs font-medium text-zinc-600">AI suggestions</p>
          <ul className="mt-1 grid grid-cols-2 gap-2 sm:grid-cols-4">
            {suggestions.map((s) => (
              <li key={s.asset.id} className="text-xs">
                <Thumb asset={s.asset} />
                <p>
                  Fit {s.fit}/5: {s.reason}
                </p>
                {edit ? (
                  <button
                    type="button"
                    onClick={() => onSave(s.asset.id, DEFAULT_CROP)}
                    className="mt-1 rounded border px-2 py-0.5"
                  >
                    Use this
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {scene.can_make && (make?.enabled || (scene.made ?? []).length) ? (
        <MadePictures scene={scene} make={make} edit={edit} onMake={onMake} onUse={(id) => onSave(id, DEFAULT_CROP)} />
      ) : null}
      {edit ? (
        <div className="mt-3">
          <button type="button" onClick={() => setPicking(!picking)} className="text-xs underline">
            {picking ? "Close the library" : "Choose from the library"}
          </button>
          {picking ? (
            library.length === 0 ? (
              <p className="text-xs text-zinc-500">No usable pictures yet. Upload some on the Assets page.</p>
            ) : (
              <ul className="mt-2 grid grid-cols-3 gap-2 sm:grid-cols-6">
                {library.map((a) => (
                  <li key={a.id}>
                    <button
                      type="button"
                      aria-label={`Use ${a.description || a.filename}`}
                      onClick={() => {
                        onSave(a.id, DEFAULT_CROP);
                        setPicking(false);
                      }}
                      className="block w-full"
                    >
                      <Thumb asset={a} />
                      {attached.has(a.id) ? <span className="text-xs text-zinc-500">From the prompt</span> : null}
                    </button>
                  </li>
                ))}
              </ul>
            )
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

/** Click the picture to set the point that must stay in the 9:16 frame. */
function FocusPicker({ asset, crop, onChange }: { asset: Asset; crop: Crop; onChange?: (c: Crop) => void }) {
  return (
    <div className="relative w-56">
      {/* eslint-disable-next-line @next/next/no-img-element -- served by the API behind sign-in */}
      <img
        src={`/api/assets/${asset.id}/thumb`}
        alt={onChange ? "Click to set the focus point" : asset.description || "Scene picture"}
        className={`w-full rounded ${onChange ? "cursor-crosshair" : ""}`}
        onClick={(e) => {
          if (!onChange) return;
          const r = e.currentTarget.getBoundingClientRect();
          const x = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
          const y = Math.min(1, Math.max(0, (e.clientY - r.top) / r.height));
          onChange({ ...crop, x: Math.round(x * 100) / 100, y: Math.round(y * 100) / 100 });
        }}
      />
      <span
        aria-hidden
        className="pointer-events-none absolute h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-red-500"
        style={{ left: `${crop.x * 100}%`, top: `${crop.y * 100}%` }}
      />
    </div>
  );
}

/** What the viewer will see: the picture through a 9:16 window. */
function Frame({ asset, crop }: { asset: Asset; crop: Crop }) {
  return (
    <div className="aspect-[9/16] w-28 overflow-hidden rounded border border-zinc-900 bg-black" title="9:16 preview">
      {/* eslint-disable-next-line @next/next/no-img-element -- served by the API behind sign-in */}
      <img
        src={`/api/assets/${asset.id}/thumb`}
        alt="9:16 preview"
        className="h-full w-full object-cover"
        style={frameStyle(crop)}
      />
    </div>
  );
}

/** "Make picture" for an illustrated scene, and the pictures made so far (newest first). */
function MadePictures({
  scene,
  make,
  edit,
  onMake,
  onUse,
}: {
  scene: SceneVisual;
  make: MakeInfo | null;
  edit: boolean;
  onMake: () => void;
  onUse: (assetId: string) => void;
}) {
  const made = scene.made ?? [];
  const running = made.some((m) => m.status === "queued" || m.status === "working");
  const canMake = edit && make?.enabled && !make.problem;
  return (
    <div className="mt-3 space-y-2">
      {canMake ? (
        <button
          type="button"
          onClick={onMake}
          disabled={running}
          className="rounded border border-zinc-300 px-2 py-1 text-xs disabled:opacity-50"
        >
          {running ? "Drawing…" : made.length ? "Make another" : "Make picture"}
        </button>
      ) : null}
      {made.length ? (
        <ul
          className="grid grid-cols-2 gap-2 sm:grid-cols-4"
          aria-label={`Pictures made for scene ${scene.scene_index + 1}`}
        >
          {made.map((m) => (
            <li key={m.id} className="text-xs">
              {m.asset ? <Thumb asset={m.asset} /> : null}
              <p className={m.status === "failed" ? "text-red-700" : "text-zinc-600"}>
                {m.status === "ready" && m.asset ? SAFETY_LABEL[m.asset.safety_status] : PICTURE_STATUS[m.status]}
                {m.status === "failed" && m.error ? `: ${m.error}` : ""}
              </p>
              {m.asset?.description ? <p className="text-zinc-500">Shows: {m.asset.description}</p> : null}
              {edit && m.asset?.usable && scene.asset?.id !== m.asset.id ? (
                <button
                  type="button"
                  onClick={() => m.asset && onUse(m.asset.id)}
                  className="mt-1 rounded border px-2 py-0.5"
                >
                  Use this
                </button>
              ) : null}
              {scene.asset?.id === m.asset?.id && m.asset ? <p className="font-medium">In use</p> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
