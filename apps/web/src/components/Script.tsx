"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { useSession } from "@/components/SessionProvider";
import { formatWhen } from "@/lib/format";
import { CLAIM_STATUS, type ClaimStatus } from "@/lib/research";
import {
  type Catalog,
  type Change,
  type ClaimRef,
  describePath,
  estimateSeconds,
  type Flag,
  type SaveResult,
  type Scene,
  type ScriptComment,
  type ScriptState,
  showValue,
  splitList,
  type Storyboard,
  STYLE_LABEL,
  type Version,
  visualFor,
} from "@/lib/script";
import { api } from "@/lib/session";
import { formatInr, ITEM_STATUS_LABEL, SAFETY_LABEL } from "@/lib/topics";

const POLL_MS = 5000;
const input = "mt-1 w-full rounded border border-zinc-300 p-1";

/** The script and storyboard of one video (F6): the latest version to edit, older ones to compare, the
 * checks, rewriting one scene with AI, comments, and the approval gate for Reviewers and the Owner. */
export function Script({ id, pollMs = POLL_MS }: { id: string; pollMs?: number }) {
  const { can, me } = useSession();
  const edit = can("scripts.edit");
  const approve = can("scripts.approve");
  const [state, setState] = useState<ScriptState | null>(null);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [draft, setDraft] = useState<Storyboard | null>(null);
  const [baseId, setBaseId] = useState<string | null>(null);
  const [viewing, setViewing] = useState<Version | null>(null);
  const [changes, setChanges] = useState<Change[] | null>(null);
  const [stale, setStale] = useState<Change[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");

  const apply = useCallback((s: ScriptState, reset: boolean) => {
    setState(s);
    if (reset && s.latest) {
      setDraft(structuredClone(s.latest.payload));
      setBaseId(s.latest.id);
    }
  }, []);

  const load = useCallback(
    (reset = false) =>
      api<ScriptState>(`/api/videos/${id}/script`)
        .then((s) => apply(s, reset))
        .catch((e: Error) => setError(e.message)),
    [id, apply],
  );

  useEffect(() => {
    void load(true);
    api<Catalog>("/api/catalog")
      .then(setCatalog)
      .catch(() => undefined);
  }, [load]);

  useEffect(() => {
    if (!state?.drafting) return;
    const t = setInterval(() => void load(true), pollMs);
    return () => clearInterval(t);
  }, [state?.drafting, load, pollMs]);

  const latest = state?.latest ?? null;
  const dirty = useMemo(
    () => !!draft && !!latest && JSON.stringify(draft) !== JSON.stringify(latest.payload),
    [draft, latest],
  );

  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
    setBusy(true);
    setError(null);
    try {
      return await fn();
    } catch (e) {
      setError((e as Error).message);
      return undefined;
    } finally {
      setBusy(false);
    }
  }

  async function saved(r: SaveResult | undefined) {
    if (!r) return;
    setStale(r.stale ? r.others_changes : null);
    setNote("");
    await load(true);
  }

  if (!state)
    return error ? (
      <p role="alert" className="text-sm text-red-700">
        {error}
      </p>
    ) : (
      <p className="text-zinc-500">Loading…</p>
    );

  const shown = viewing ?? latest;
  const editable = edit && !viewing && !!latest && ["script", "script_review", "production"].includes(state.status);
  const sb = viewing ? viewing.payload : draft;
  const writer = latest ? (latest.author_id ?? latest.requested_by) : null;
  const ownVersion = !!me && writer === me.user.id;
  const reviewable = approve && !viewing && state.status === "script_review" && !!latest && !dirty;

  const setScene = (i: number, change: Partial<Scene>) =>
    setDraft((d) => (d ? { ...d, scenes: d.scenes.map((s, n) => (n === i ? { ...s, ...change } : s)) } : d));

  return (
    <section className="space-y-4" aria-labelledby="script-heading">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="script-heading" className="text-lg font-semibold">
          Script{shown ? ` v${shown.number}` : ""}
        </h2>
        {state.versions.length > 1 ? (
          <label className="text-sm">
            Version{" "}
            <select
              value={viewing?.id ?? ""}
              onChange={async (e) => {
                const vid = e.target.value;
                setChanges(null);
                if (!vid) return setViewing(null);
                const v = await run(() => api<Version>(`/api/versions/${vid}`));
                if (v) setViewing(v);
                const d = await run(() => api<Change[]>(`/api/versions/${vid}/diff`));
                if (d) setChanges(d);
              }}
              className="rounded border p-1"
            >
              <option value="">Latest (v{latest?.number})</option>
              {state.versions.slice(1).map((v) => (
                <option key={v.id} value={v.id}>
                  v{v.number} · {v.change} · {v.author_name}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>

      {error ? (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      ) : null}

      {state.drafting ? (
        <p role="status" className="text-sm">
          The AI is writing the draft from the research… this page updates by itself.
        </p>
      ) : null}
      {state.draft_error ? <p className="text-sm text-red-700">The draft failed: {state.draft_error}</p> : null}
      {edit && state.can_draft && (!latest || state.draft_error) ? (
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            run(() => api<ScriptState>(`/api/videos/${id}/script/draft`, { method: "POST" })).then(
              (s) => s && apply(s, true),
            )
          }
          className="rounded bg-zinc-900 px-3 py-1 text-sm text-white"
        >
          {latest ? "Write a new draft" : "Write the draft"}
        </button>
      ) : null}
      {!latest && !state.drafting && !state.can_draft ? (
        <p className="text-sm text-zinc-500">The script is written once research is ready.</p>
      ) : null}

      {shown && sb ? (
        <>
          <VersionInfo v={shown} status={state.status} />
          {stale ? (
            <div role="alert" className="rounded border border-amber-300 bg-amber-50 p-2 text-sm">
              <p className="font-medium">
                Saved, but someone else saved a version while you were editing. Both are kept; this is what they
                changed:
              </p>
              <ChangeList changes={stale} />
            </div>
          ) : null}
          {viewing && changes ? (
            <div className="rounded border border-zinc-200 p-2 text-sm">
              <p className="font-medium">Changes from the version before</p>
              <ChangeList changes={changes} />
            </div>
          ) : null}

          {reviewable && latest ? (
            <Review
              version={latest}
              blocked={ownVersion && state.approval_rule}
              busy={busy}
              onDecide={(decision, notes) =>
                run(() =>
                  api<ScriptState>(`/api/versions/${latest.id}/${decision}`, {
                    method: "POST",
                    body: { payload_hash: latest.payload_hash, notes },
                  }),
                ).then((s) => s && apply(s, true))
              }
            />
          ) : null}

          <Flags flags={shown.flags.filter((f) => f.scene === null)} />

          <div className="space-y-2">
            <Field
              label="Title"
              value={sb.title}
              disabled={!editable}
              onChange={(title) => setDraft({ ...sb, title })}
            />
            <Field label="Hook" value={sb.hook} disabled={!editable} onChange={(hook) => setDraft({ ...sb, hook })} />
            <p className="text-xs text-zinc-500">
              Target {sb.target_seconds} s · narration about {estimateSeconds(sb)} s
            </p>
          </div>

          <ol className="space-y-3">
            {sb.scenes.map((s, i) => (
              <li key={i} className="rounded border border-zinc-200 p-3">
                <SceneEditor
                  scene={s}
                  catalog={catalog}
                  claims={state.claims}
                  disabled={!editable}
                  flags={shown.flags.filter((f) => f.scene === i)}
                  onChange={(change) => setScene(i, change)}
                />
                <SceneTools
                  index={i}
                  canRewrite={editable && !dirty}
                  canComment={edit}
                  busy={busy}
                  comments={state.comments.filter((c) => c.scene_index === i && c.subject_id === shown.id)}
                  onRewrite={(request) =>
                    run(() =>
                      api<SaveResult>(`/api/videos/${id}/rewrite-scene`, {
                        method: "POST",
                        body: { based_on_version_id: baseId, scene_index: i, request },
                      }),
                    ).then(saved)
                  }
                  onComment={(body) =>
                    run(() =>
                      api<ScriptState>(`/api/versions/${shown.id}/comments`, {
                        method: "POST",
                        body: { body, scene_index: i },
                      }),
                    ).then((st) => st && setState(st))
                  }
                  onResolve={(cid) =>
                    run(() => api<ScriptState>(`/api/comments/${cid}/resolve`, { method: "POST" })).then(
                      (st) => st && setState(st),
                    )
                  }
                />
              </li>
            ))}
          </ol>

          <PlatformCopy sb={sb} disabled={!editable} onChange={setDraft} />

          {editable && dirty ? (
            <div className="sticky bottom-0 flex flex-wrap items-center gap-2 border-t border-zinc-200 bg-white py-2">
              <input
                aria-label="What you changed"
                placeholder="What you changed (optional)"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                className="flex-1 rounded border border-zinc-300 p-1 text-sm"
              />
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  run(() =>
                    api<SaveResult>(`/api/videos/${id}/versions`, {
                      method: "POST",
                      body: { payload: draft, based_on_version_id: baseId, change: note },
                    }),
                  ).then(saved)
                }
                className="rounded bg-zinc-900 px-3 py-1 text-sm text-white"
              >
                Save as v{(latest?.number ?? 0) + 1}
              </button>
              <button
                type="button"
                onClick={() => latest && setDraft(structuredClone(latest.payload))}
                className="rounded border border-zinc-300 px-3 py-1 text-sm"
              >
                Undo my changes
              </button>
            </div>
          ) : null}

          <Comments
            comments={state.comments.filter((c) => c.scene_index === null)}
            canComment={edit}
            busy={busy}
            onComment={(body) =>
              run(() =>
                api<ScriptState>(`/api/versions/${shown.id}/comments`, { method: "POST", body: { body } }),
              ).then((st) => st && setState(st))
            }
            onResolve={(cid) =>
              run(() => api<ScriptState>(`/api/comments/${cid}/resolve`, { method: "POST" })).then(
                (st) => st && setState(st),
              )
            }
          />
        </>
      ) : null}
    </section>
  );
}

function VersionInfo({ v, status }: { v: Version; status: string }) {
  return (
    <div className="space-y-1 text-sm">
      <p>
        <span className="font-medium">{ITEM_STATUS_LABEL[status] ?? status}</span> · v{v.number} {v.change} by{" "}
        {v.author_name}, {formatWhen(v.created_at)}
        {Number(v.cost_inr) > 0 ? ` · AI cost ${formatInr(v.cost_inr)}` : ""}
      </p>
      {v.approval ? (
        <p className={v.approval.decision === "approved" ? "text-emerald-800" : "text-red-700"}>
          {v.approval.decision === "approved" ? "Approved" : "Rejected"} by {v.approval.decided_by_name}{" "}
          {formatWhen(v.approval.decided_at)}
          {v.approval.self_approval ? " (self-approved: the approval rule was off)" : ""}
          {v.approval.notes ? `: ${v.approval.notes}` : ""}
        </p>
      ) : null}
      {v.safety_status && v.safety_status !== "pass" ? (
        <p className={v.safety_status === "block" ? "text-red-700" : "text-amber-800"}>
          {SAFETY_LABEL[v.safety_status]}: {v.safety_reason}
        </p>
      ) : null}
    </div>
  );
}

function Review({
  version,
  blocked,
  busy,
  onDecide,
}: {
  version: Version;
  blocked: boolean;
  busy: boolean;
  onDecide: (decision: "approve" | "reject", notes: string) => void;
}) {
  const [notes, setNotes] = useState("");
  return (
    <div className="space-y-2 rounded border border-sky-300 bg-sky-50 p-3 text-sm" aria-label="Review">
      <p className="font-medium">Review v{version.number}</p>
      {blocked ? (
        <p>You wrote or asked for this version, so someone else on the team must approve it.</p>
      ) : (
        <>
          <textarea
            aria-label="Review notes"
            placeholder="Notes for the writer (needed when rejecting)"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            rows={2}
            className={input}
          />
          <div className="flex gap-2">
            <button
              type="button"
              disabled={busy || version.safety_status === "block"}
              onClick={() => onDecide("approve", notes)}
              className="rounded bg-emerald-700 px-3 py-1 text-white"
            >
              Approve v{version.number}
            </button>
            <button
              type="button"
              disabled={busy || !notes.trim()}
              onClick={() => onDecide("reject", notes)}
              className="rounded border border-red-300 px-3 py-1 text-red-800"
            >
              Send back
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function Flags({ flags }: { flags: Flag[] }) {
  if (!flags.length) return null;
  return (
    <ul className="space-y-1 text-sm" aria-label="Checks">
      {flags.map((f, i) => (
        <li key={i} className="rounded bg-amber-50 px-2 py-1 text-amber-900">
          ⚠ {f.message}
        </li>
      ))}
    </ul>
  );
}

function Field({
  label,
  value,
  disabled,
  onChange,
  rows,
}: {
  label: string;
  value: string;
  disabled: boolean;
  onChange: (v: string) => void;
  rows?: number;
}) {
  return (
    <label className="block text-sm">
      {label}
      {rows ? (
        <textarea
          value={value}
          disabled={disabled}
          rows={rows}
          onChange={(e) => onChange(e.target.value)}
          className={input}
        />
      ) : (
        <input value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)} className={input} />
      )}
    </label>
  );
}

function SceneEditor({
  scene,
  catalog,
  claims,
  disabled,
  flags,
  onChange,
}: {
  scene: Scene;
  catalog: Catalog | null;
  claims: Record<string, ClaimRef>;
  disabled: boolean;
  flags: Flag[];
  onChange: (c: Partial<Scene>) => void;
}) {
  const v = scene.visual;
  const setVisual = (c: Partial<Scene["visual"]>) => onChange({ visual: { ...v, ...c } });
  const usable = Object.entries(claims).filter(([, c]) => c.status !== "removed" || scene.claim_ids.length);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-medium">Scene {scene.index + 1}</h3>
        <label className="text-sm">
          Style{" "}
          <select
            value={scene.style}
            disabled={disabled || !catalog}
            onChange={(e) =>
              catalog && onChange({ style: e.target.value, visual: visualFor(e.target.value, v, catalog) })
            }
            className="rounded border p-1"
          >
            {(catalog?.styles ?? [scene.style]).map((s) => (
              <option key={s} value={s}>
                {STYLE_LABEL[s] ?? s}
              </option>
            ))}
          </select>
        </label>
      </div>
      <Flags flags={flags} />
      <Field
        label="Narration"
        rows={3}
        value={scene.narration}
        disabled={disabled}
        onChange={(narration) => onChange({ narration })}
      />
      <Field
        label="On-screen text"
        value={scene.on_screen_text ?? ""}
        disabled={disabled}
        onChange={(t) => onChange({ on_screen_text: t || null })}
      />
      <fieldset className="text-sm">
        <legend>Claims this scene rests on</legend>
        <ul className="mt-1 space-y-1">
          {usable.map(([cid, c]) => (
            <li key={cid}>
              <label className="flex items-start gap-1">
                <input
                  type="checkbox"
                  disabled={disabled}
                  checked={scene.claim_ids.includes(cid)}
                  onChange={(e) =>
                    onChange({
                      claim_ids: e.target.checked
                        ? [...scene.claim_ids, cid]
                        : scene.claim_ids.filter((x) => x !== cid),
                    })
                  }
                />
                <span>
                  <span className={`rounded px-1 text-xs ${CLAIM_STATUS[c.status as ClaimStatus]?.tone ?? ""}`}>
                    {c.ref} {CLAIM_STATUS[c.status as ClaimStatus]?.label ?? c.status}
                  </span>{" "}
                  {c.text}
                </span>
              </label>
            </li>
          ))}
        </ul>
      </fieldset>
      <div className="grid gap-2 text-sm sm:grid-cols-2">
        {v.kind === "stick_scene" ? (
          <>
            <Field
              label="Poses, in order (first character)"
              value={(v.characters[0]?.poses ?? []).join(", ")}
              disabled={disabled}
              onChange={(t) =>
                setVisual({
                  characters: [
                    { ...(v.characters[0] ?? { id: "a", expression: "neutral" }), poses: splitList(t) },
                    ...v.characters.slice(1),
                  ],
                })
              }
            />
            <Choice
              label="Expression"
              value={v.characters[0]?.expression ?? "neutral"}
              options={catalog?.expressions}
              disabled={disabled}
              onChange={(expression) =>
                setVisual({
                  characters: [
                    { ...(v.characters[0] ?? { id: "a", poses: ["stand"] }), expression },
                    ...v.characters.slice(1),
                  ],
                })
              }
            />
            <Field
              label="Props"
              value={v.props.join(", ")}
              disabled={disabled}
              onChange={(t) => setVisual({ props: splitList(t) })}
            />
            <Choice
              label="Background"
              value={v.background ?? "plain"}
              options={catalog?.backgrounds}
              disabled={disabled}
              onChange={(background) => setVisual({ background })}
            />
            {catalog ? (
              <p className="text-xs text-zinc-500 sm:col-span-2">
                Poses: {catalog.poses.join(", ")}. Props: {catalog.props.join(", ")}.
              </p>
            ) : null}
          </>
        ) : v.kind === "photo" || v.kind === "illustration" ? (
          <>
            <Field
              label={v.kind === "photo" ? "Photo to find" : "Illustration to make"}
              value={v.asset_hint}
              disabled={disabled}
              onChange={(asset_hint) => setVisual({ asset_hint })}
            />
            <Choice
              label="Motion"
              value={v.motion}
              options={catalog?.motions}
              disabled={disabled}
              onChange={(motion) => setVisual({ motion })}
            />
          </>
        ) : (
          <>
            <Choice
              label="Text effect"
              value={v.kind}
              options={catalog?.text_visuals}
              disabled={disabled}
              onChange={(kind) => setVisual({ kind })}
            />
            <Field
              label="Words to emphasise"
              value={v.emphasis.join(", ")}
              disabled={disabled}
              onChange={(t) => setVisual({ emphasis: splitList(t) })}
            />
          </>
        )}
      </div>
    </div>
  );
}

function Choice({
  label,
  value,
  options,
  disabled,
  onChange,
}: {
  label: string;
  value: string;
  options: string[] | undefined;
  disabled: boolean;
  onChange: (v: string) => void;
}) {
  return (
    <label className="block text-sm">
      {label}
      <select
        value={value}
        disabled={disabled || !options}
        onChange={(e) => onChange(e.target.value)}
        className={input}
      >
        {(options ?? [value]).map((o) => (
          <option key={o} value={o}>
            {o.replaceAll("_", " ")}
          </option>
        ))}
      </select>
    </label>
  );
}

function SceneTools({
  index,
  canRewrite,
  canComment,
  busy,
  comments,
  onRewrite,
  onComment,
  onResolve,
}: {
  index: number;
  canRewrite: boolean;
  canComment: boolean;
  busy: boolean;
  comments: ScriptComment[];
  onRewrite: (request: string) => void;
  onComment: (body: string) => void;
  onResolve: (id: string) => void;
}) {
  const [request, setRequest] = useState("");
  return (
    <div className="mt-2 space-y-2 border-t border-zinc-100 pt-2 text-sm">
      {canRewrite ? (
        <div className="flex gap-2">
          <input
            aria-label={`What to change in scene ${index + 1}`}
            placeholder="Ask the AI to rewrite this scene (optional: what to change)"
            value={request}
            onChange={(e) => setRequest(e.target.value)}
            className="flex-1 rounded border border-zinc-300 p-1"
          />
          <button type="button" disabled={busy} onClick={() => onRewrite(request)} className="rounded border px-2">
            Rewrite scene {index + 1}
          </button>
        </div>
      ) : null}
      <Comments
        comments={comments}
        canComment={canComment}
        busy={busy}
        onComment={onComment}
        onResolve={onResolve}
        compact
      />
    </div>
  );
}

function Comments({
  comments,
  canComment,
  busy,
  onComment,
  onResolve,
  compact,
}: {
  comments: ScriptComment[];
  canComment: boolean;
  busy: boolean;
  onComment: (body: string) => void;
  onResolve: (id: string) => void;
  compact?: boolean;
}) {
  const [body, setBody] = useState("");
  return (
    <div className="space-y-1 text-sm">
      {compact ? null : <h3 className="font-medium">Comments on the script</h3>}
      <ul className="space-y-1">
        {comments.map((c) => (
          <li key={c.id} className={c.resolved_at ? "text-zinc-400" : ""}>
            <span className="font-medium">{c.author_name}</span>
            {c.version_number ? ` (v${c.version_number})` : ""}: {c.body}{" "}
            {c.resolved_at ? (
              <span className="text-xs">· resolved by {c.resolved_by_name}</span>
            ) : canComment ? (
              <button type="button" onClick={() => onResolve(c.id)} className="text-xs underline">
                Resolve
              </button>
            ) : null}
          </li>
        ))}
      </ul>
      {canComment ? (
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (body.trim()) onComment(body.trim());
            setBody("");
          }}
        >
          <input
            aria-label={compact ? "Comment on this scene" : "Comment on the script"}
            placeholder={compact ? "Comment on this scene" : "Comment on the script"}
            value={body}
            onChange={(e) => setBody(e.target.value)}
            className="flex-1 rounded border border-zinc-300 p-1"
          />
          <button type="submit" disabled={busy || !body.trim()} className="rounded border px-2">
            Comment
          </button>
        </form>
      ) : null}
    </div>
  );
}

function PlatformCopy({
  sb,
  disabled,
  onChange,
}: {
  sb: Storyboard;
  disabled: boolean;
  onChange: (s: Storyboard) => void;
}) {
  const pc = sb.platform_copy;
  const set = (p: Partial<Storyboard["platform_copy"]>) => onChange({ ...sb, platform_copy: { ...pc, ...p } });
  return (
    <details className="rounded border border-zinc-200 p-3">
      <summary className="cursor-pointer font-medium">Titles, captions and disclosures per platform</summary>
      <div className="mt-2 space-y-2">
        <Field
          label="YouTube title"
          value={pc.youtube.title}
          disabled={disabled}
          onChange={(title) => set({ youtube: { ...pc.youtube, title } })}
        />
        <Field
          label="YouTube description"
          rows={3}
          value={pc.youtube.description}
          disabled={disabled}
          onChange={(description) => set({ youtube: { ...pc.youtube, description } })}
        />
        <Field
          label="YouTube tags"
          value={pc.youtube.tags.join(", ")}
          disabled={disabled}
          onChange={(t) => set({ youtube: { ...pc.youtube, tags: splitList(t) } })}
        />
        <Field
          label="Instagram caption"
          rows={3}
          value={pc.instagram.caption}
          disabled={disabled}
          onChange={(caption) => set({ instagram: { ...pc.instagram, caption } })}
        />
        <Field
          label="Instagram hashtags"
          value={pc.instagram.hashtags.join(", ")}
          disabled={disabled}
          onChange={(t) => set({ instagram: { ...pc.instagram, hashtags: splitList(t) } })}
        />
        <Field
          label="Facebook caption"
          rows={3}
          value={pc.facebook.caption}
          disabled={disabled}
          onChange={(caption) => set({ facebook: { caption } })}
        />
        <label className="flex items-center gap-1 text-sm">
          <input
            type="checkbox"
            disabled={disabled}
            checked={sb.disclosures.realistic_ai_imagery}
            onChange={(e) => onChange({ ...sb, disclosures: { realistic_ai_imagery: e.target.checked } })}
          />
          Shows realistic AI-made imagery (platforms require a label)
        </label>
      </div>
    </details>
  );
}

function ChangeList({ changes }: { changes: Change[] }) {
  if (!changes.length) return <p className="text-zinc-500">No changes.</p>;
  return (
    <ul className="mt-1 space-y-1">
      {changes.map((c) => (
        <li key={c.path}>
          <span className="font-medium">{describePath(c.path)}</span>:{" "}
          <del className="text-red-700">{showValue(c.before)}</del> →{" "}
          <ins className="text-emerald-800">{showValue(c.after)}</ins>
        </li>
      ))}
    </ul>
  );
}
