"use client";

import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";

import { useSession } from "@/components/SessionProvider";
import { type Voice, voiceLabel } from "@/lib/audio";
import { COLOUR_KEYS, linesToList, toUpdate, type Channel, type ChannelOptions, type Option } from "@/lib/channel";
import { formatWhen } from "@/lib/format";
import { api, ApiError } from "@/lib/session";

type Errors = Record<string, string>;

const input = "mt-1 w-full rounded border border-zinc-300 px-2 py-1.5 disabled:bg-zinc-50 disabled:text-zinc-600";

function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: string;
  error?: string;
  children: ReactNode;
}) {
  return (
    <label className="block text-sm">
      <span className="font-medium">{label}</span>
      {hint ? <span className="block text-zinc-500">{hint}</span> : null}
      {children}
      {error ? (
        <span role="alert" className="mt-1 block text-red-700">
          {error}
        </span>
      ) : null}
    </label>
  );
}

function Select({
  value,
  options,
  onChange,
  label,
}: {
  value: string;
  options: Option[];
  onChange: (v: string) => void;
  label: string;
}) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={input}>
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

/** Settings → Channel: the profile every later step reads its rules and look from. Owner edits; others read. */
export function ChannelForm() {
  const { can } = useSession();
  const editable = can("channel.manage");
  const [channel, setChannel] = useState<Channel | null>(null);
  const [options, setOptions] = useState<ChannelOptions | null>(null);
  const [voices, setVoices] = useState<Voice[]>([]);
  const [pillars, setPillars] = useState("");
  const [banned, setBanned] = useState("");
  const [errors, setErrors] = useState<Errors>({});
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string; stale?: boolean } | null>(null);
  const [saving, setSaving] = useState(false);

  const show = useCallback((c: Channel) => {
    setChannel(c);
    setPillars(c.pillars.join("\n"));
    setBanned(c.banned_topics.join("\n"));
    setErrors({});
  }, []);

  const load = useCallback(async () => {
    const [c, o] = await Promise.all([api<Channel>("/api/channel"), api<ChannelOptions>("/api/channel/options")]);
    setOptions(o);
    show(c);
  }, [show]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- loading the profile once on mount
    load().catch((e: Error) => setMessage({ kind: "error", text: e.message }));
    api<Voice[]>("/api/voices")
      .then(setVoices)
      .catch(() => undefined); // without the list the voice is typed in
  }, [load]);

  if (!channel || !options) {
    return message ? (
      <p role="alert" className="text-red-700">
        {message.text}
      </p>
    ) : (
      <p className="text-zinc-400">Loading…</p>
    );
  }

  const c = channel;
  const sd = c.style_defaults;
  const set = (patch: Partial<Channel>) => setChannel({ ...c, ...patch });
  const setStyle = (patch: Partial<Channel["style_defaults"]>) => set({ style_defaults: { ...sd, ...patch } });
  const err = (field: string) => errors[field];

  async function save(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      const body = { ...toUpdate(c), pillars: linesToList(pillars), banned_topics: linesToList(banned) };
      show(await api<Channel>("/api/channel", { method: "PUT", body }));
      setMessage({ kind: "ok", text: "Saved." });
    } catch (ex) {
      if (ex instanceof ApiError && ex.errors.length) {
        setErrors(Object.fromEntries(ex.errors.map((x) => [x.field, x.message])));
        setMessage({ kind: "error", text: "Some fields need fixing; see the messages below." });
      } else {
        setMessage({
          kind: "error",
          text: ex instanceof Error ? ex.message : "Couldn't save.",
          stale: ex instanceof ApiError && ex.status === 409,
        });
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={save} className="max-w-3xl space-y-8" aria-label="Channel profile">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold">Channel profile</h2>
          <p className="text-sm text-zinc-600">
            Every research step, script and video reads its rules and look from here.
            {editable ? null : " Only the Owner can change it."}
          </p>
        </div>
        <span className="text-xs text-zinc-400">
          version {c.version} · saved {formatWhen(c.updated_at)}
        </span>
      </div>

      {message ? (
        <div
          role={message.kind === "error" ? "alert" : "status"}
          className={`rounded p-3 text-sm ${message.kind === "error" ? "bg-red-50 text-red-800" : "bg-emerald-50 text-emerald-800"}`}
        >
          {message.text}{" "}
          {message.stale ? (
            <button type="button" className="underline" onClick={() => load().then(() => setMessage(null))}>
              Reload
            </button>
          ) : null}
        </div>
      ) : null}

      <fieldset disabled={!editable} className="space-y-8">
        <section className="grid gap-4 sm:grid-cols-2">
          <Field label="Channel name" error={err("name")}>
            <input className={input} value={c.name} onChange={(e) => set({ name: e.target.value })} />
          </Field>
          <Field label="Status" hint="Draft until you're happy with the profile." error={err("status")}>
            <Select label="Status" value={c.status} options={options.status} onChange={(v) => set({ status: v })} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="Niche" hint="What the channel covers, in a sentence." error={err("niche")}>
              <input className={input} value={c.niche} onChange={(e) => set({ niche: e.target.value })} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Audience" error={err("audience")}>
              <textarea
                rows={2}
                className={input}
                value={c.audience}
                onChange={(e) => set({ audience: e.target.value })}
              />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Tone" hint="How scripts should sound." error={err("tone")}>
              <textarea rows={3} className={input} value={c.tone} onChange={(e) => set({ tone: e.target.value })} />
            </Field>
          </div>
          <Field label="Content pillars" hint="One per line (up to 12)." error={err("pillars")}>
            <textarea rows={6} className={input} value={pillars} onChange={(e) => setPillars(e.target.value)} />
          </Field>
          <Field
            label="Banned topics"
            hint="One per line. Topics on this list are never picked."
            error={err("banned_topics")}
          >
            <textarea rows={6} className={input} value={banned} onChange={(e) => setBanned(e.target.value)} />
          </Field>
          <Field
            label="Target length (seconds)"
            hint="15–180; each video can override it."
            error={err("target_seconds")}
          >
            <input
              type="number"
              min={15}
              max={180}
              className={input}
              value={c.target_seconds}
              onChange={(e) => set({ target_seconds: Number(e.target.value) })}
            />
          </Field>
          <Field
            label="Voice"
            hint="Used for new voice-overs; earlier ones keep their voice. Kokoro voices are free; ElevenLabs is paid per character."
            error={err("voice_id")}
          >
            {voices.length ? (
              <select className={input} value={c.voice_id} onChange={(e) => set({ voice_id: e.target.value })}>
                <option value="">Default (Kokoro af_heart, free)</option>
                {c.voice_id && !voices.some((v) => v.id === c.voice_id) ? (
                  <option value={c.voice_id}>{c.voice_id}</option>
                ) : null}
                {voices.map((v) => (
                  <option key={v.id} value={v.id}>
                    {voiceLabel(v)}
                  </option>
                ))}
              </select>
            ) : (
              <input
                className={input}
                value={c.voice_id}
                placeholder="kokoro:af_heart"
                onChange={(e) => set({ voice_id: e.target.value })}
              />
            )}
          </Field>
        </section>

        <section className="space-y-4">
          <h3 className="font-semibold">Look and sound</h3>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Default visual style" error={err("style_defaults.visual_style")}>
              <Select
                label="Default visual style"
                value={sd.visual_style}
                options={options.visual_style}
                onChange={(v) => setStyle({ visual_style: v })}
              />
            </Field>
            <Field label="Caption style" error={err("style_defaults.caption_style")}>
              <Select
                label="Caption style"
                value={sd.caption_style}
                options={options.caption_style}
                onChange={(v) => setStyle({ caption_style: v })}
              />
            </Field>
            <Field label="Music mood" error={err("style_defaults.music_mood")}>
              <Select
                label="Music mood"
                value={sd.music_mood}
                options={options.music_mood}
                onChange={(v) => setStyle({ music_mood: v })}
              />
            </Field>
            <Field label="Heading font" error={err("style_defaults.fonts.heading")}>
              <Select
                label="Heading font"
                value={sd.fonts.heading}
                options={options.font}
                onChange={(v) => setStyle({ fonts: { ...sd.fonts, heading: v } })}
              />
            </Field>
            <Field label="Body font" error={err("style_defaults.fonts.body")}>
              <Select
                label="Body font"
                value={sd.fonts.body}
                options={options.font}
                onChange={(v) => setStyle({ fonts: { ...sd.fonts, body: v } })}
              />
            </Field>
            <Field
              label="Watermark"
              hint="Short text in a corner of every video."
              error={err("style_defaults.watermark")}
            >
              <input className={input} value={sd.watermark} onChange={(e) => setStyle({ watermark: e.target.value })} />
            </Field>
          </div>

          <div className="grid gap-4 sm:grid-cols-4">
            {COLOUR_KEYS.map((k) => (
              <Field
                key={k}
                label={`${k[0].toUpperCase()}${k.slice(1)} colour`}
                error={err(`style_defaults.colours.${k}`)}
              >
                <span className="mt-1 flex items-center gap-2">
                  <input
                    type="color"
                    aria-label={`${k} colour picker`}
                    value={/^#[0-9a-f]{6}$/i.test(sd.colours[k]) ? sd.colours[k] : "#000000"}
                    onChange={(e) => setStyle({ colours: { ...sd.colours, [k]: e.target.value } })}
                    className="h-8 w-10 rounded border border-zinc-300"
                  />
                  <input
                    aria-label={`${k} colour`}
                    className="w-full rounded border border-zinc-300 px-2 py-1.5 font-mono text-sm"
                    value={sd.colours[k]}
                    onChange={(e) => setStyle({ colours: { ...sd.colours, [k]: e.target.value } })}
                  />
                </span>
              </Field>
            ))}
          </div>

          <div
            aria-label="Preview"
            className="flex aspect-[9/16] w-40 flex-col justify-between rounded-lg p-3 shadow"
            style={{ background: sd.colours.background, color: sd.colours.text }}
          >
            <span className="text-xs opacity-70" style={{ fontFamily: sd.fonts.body }}>
              {sd.watermark}
            </span>
            <span className="text-2xl leading-none" style={{ fontFamily: sd.fonts.heading, color: sd.colours.primary }}>
              {c.name}
            </span>
            <span className="text-xs" style={{ fontFamily: sd.fonts.body }}>
              Captions look <span style={{ background: sd.colours.accent, padding: "0 2px" }}>like</span> this
            </span>
          </div>

          <Field
            label="Illustrated style prompt"
            hint="Only for the illustrated style: describes the locked look of generated images."
            error={err("style_defaults.illustrated_style_prompt")}
          >
            <textarea
              rows={2}
              className={input}
              value={sd.illustrated_style_prompt}
              onChange={(e) => setStyle({ illustrated_style_prompt: e.target.value })}
            />
          </Field>
        </section>

        <section className="space-y-3">
          <h3 className="font-semibold">Pronunciations</h3>
          <p className="text-sm text-zinc-600">How the voice should say tricky words, names and acronyms.</p>
          {err("pronunciations") ? (
            <p role="alert" className="text-sm text-red-700">
              {err("pronunciations")}
            </p>
          ) : null}
          <table className="w-full text-sm">
            <thead className="text-left text-zinc-500">
              <tr>
                <th className="py-1">Word</th>
                <th>Say it as</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {c.pronunciations.map((p, i) => (
                <tr key={i}>
                  <td className="py-1 pr-2">
                    <input
                      aria-label={`Word ${i + 1}`}
                      className={input}
                      value={p.word}
                      onChange={(e) =>
                        set({
                          pronunciations: c.pronunciations.map((q, j) =>
                            j === i ? { ...q, word: e.target.value } : q,
                          ),
                        })
                      }
                    />
                  </td>
                  <td className="pr-2">
                    <input
                      aria-label={`Say ${i + 1} as`}
                      className={input}
                      value={p.say}
                      onChange={(e) =>
                        set({
                          pronunciations: c.pronunciations.map((q, j) => (j === i ? { ...q, say: e.target.value } : q)),
                        })
                      }
                    />
                  </td>
                  <td>
                    <button
                      type="button"
                      className="text-zinc-600 underline"
                      onClick={() => set({ pronunciations: c.pronunciations.filter((_, j) => j !== i) })}
                    >
                      Remove
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <button
            type="button"
            className="rounded border border-zinc-300 px-3 py-1 text-sm hover:bg-zinc-100"
            onClick={() => set({ pronunciations: [...c.pronunciations, { word: "", say: "" }] })}
          >
            Add a word
          </button>
        </section>
      </fieldset>

      {editable ? (
        <div className="flex gap-3">
          <button
            type="submit"
            disabled={saving}
            className="rounded bg-zinc-900 px-4 py-2 text-white hover:bg-zinc-700 disabled:opacity-50"
          >
            {saving ? "Saving…" : "Save"}
          </button>
          <button
            type="button"
            className="rounded border border-zinc-300 px-4 py-2 hover:bg-zinc-100"
            onClick={() => load().then(() => setMessage(null))}
          >
            Discard changes
          </button>
        </div>
      ) : null}
    </form>
  );
}
