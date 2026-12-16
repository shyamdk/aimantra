/** The 5 text visuals (catalog.json `text_visuals`) in the channel's fonts and colours: text_burst,
 * big_number, list, quote and versus. The words come from the scene's on-screen text (or, without one,
 * its narration); `emphasis` words are drawn in the accent colour. */
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";

import { family } from "../fonts";
import type { SceneIn, Theme } from "../types";

const norm = (w: string) => w.toLowerCase().replace(/[^\p{L}\p{N}%]/gu, "");

function sizeFor(text: string) {
  const n = text.length;
  return n <= 12 ? 170 : n <= 24 ? 132 : n <= 44 ? 104 : 80;
}

function Burst({ text, emphasis, theme }: { text: string; emphasis: string[]; theme: Theme }) {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const hot = new Set(emphasis.flatMap((e) => e.split(/\s+/)).map(norm));
  const words = text.split(/\s+/).filter(Boolean);
  const size = sizeFor(text);
  return (
    <div
      style={{
        display: "flex",
        flexWrap: "wrap",
        justifyContent: "center",
        alignContent: "center",
        gap: "8px 26px",
        width: 880,
      }}
    >
      {words.map((w, i) => {
        const s = spring({ frame: f - i * 4, fps, config: { damping: 12, stiffness: 170 } });
        const isHot = hot.has(norm(w));
        return (
          <span
            key={i}
            style={{
              fontFamily: family(theme.heading),
              fontWeight: 800,
              fontSize: isHot ? size * 1.15 : size,
              lineHeight: 1.05,
              textTransform: "uppercase",
              color: isHot ? theme.accent : theme.text,
              transform: `translateY(${(1 - s) * 70}px) scale(${0.6 + 0.4 * s})`,
              opacity: Math.min(1, s * 1.4),
              display: "inline-block",
            }}
          >
            {w}
          </span>
        );
      })}
    </div>
  );
}

const NUMBER = /[-+]?\d[\d,]*(?:\.\d+)?/;

function BigNumber({ text, emphasis, theme }: { text: string; emphasis: string[]; theme: Theme }) {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const source = emphasis.find((e) => NUMBER.test(e)) ?? text;
  const m = source.match(NUMBER);
  if (!m) return <Burst text={text} emphasis={emphasis} theme={theme} />;
  const raw = m[0];
  const value = Number(raw.replace(/,/g, ""));
  const decimals = raw.includes(".") ? raw.split(".")[1].length : 0;
  const t = interpolate(f, [0, 24], [0, 1], { extrapolateRight: "clamp" });
  const shown = (value * (1 - Math.pow(1 - t, 3))).toFixed(decimals);
  const pretty = raw.includes(",") ? Number(shown).toLocaleString("en-US", { minimumFractionDigits: decimals }) : shown;
  const before = source.slice(0, m.index).trim();
  const after = source.slice((m.index ?? 0) + raw.length).trim();
  const rest = source === text ? "" : text;
  const pop = spring({ frame: f, fps, config: { damping: 10, stiffness: 140 } });
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", width: 880, textAlign: "center" }}>
      <div
        style={{
          fontFamily: family(theme.heading),
          fontWeight: 800,
          fontSize: (before + raw + after).length > 8 ? 210 : 300,
          lineHeight: 1,
          color: theme.primary,
          transform: `scale(${pop})`,
        }}
      >
        {before && <span style={{ fontSize: "0.5em" }}>{before} </span>}
        {pretty}
        {after && <span style={{ fontSize: "0.45em" }}> {after}</span>}
      </div>
      {rest && (
        <div
          style={{
            fontFamily: family(theme.body),
            fontWeight: 800,
            fontSize: 64,
            color: theme.text,
            marginTop: 30,
            opacity: t,
          }}
        >
          {rest}
        </div>
      )}
    </div>
  );
}

function items(text: string, emphasis: string[]) {
  const split = text.split(/\s*(?:\||•|;|\n)\s*|,\s+/).filter(Boolean);
  if (split.length >= 2) return split.slice(0, 5);
  if (emphasis.length >= 2) return emphasis.slice(0, 5);
  const sentences = text.split(/(?<=[.!?])\s+/).filter(Boolean);
  return sentences.length >= 2 ? sentences.slice(0, 4) : [text];
}

function List({ text, emphasis, theme, frames }: { text: string; emphasis: string[]; theme: Theme; frames: number }) {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const list = items(text, emphasis);
  const gap = Math.min(36, Math.floor(frames / (list.length + 1)));
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 34, width: 860 }}>
      {list.map((it, i) => {
        const s = spring({ frame: f - i * gap, fps, config: { damping: 14, stiffness: 150 } });
        return (
          <div
            key={i}
            style={{
              display: "flex",
              alignItems: "center",
              gap: 28,
              transform: `translateX(${(1 - s) * -120}px)`,
              opacity: s,
            }}
          >
            <div
              style={{
                minWidth: 96,
                height: 96,
                borderRadius: 48,
                background: theme.accent,
                color: "#fff",
                fontFamily: family(theme.heading),
                fontWeight: 800,
                fontSize: 60,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              {i + 1}
            </div>
            <div
              style={{
                fontFamily: family(theme.body),
                fontWeight: 800,
                fontSize: it.length > 28 ? 56 : 72,
                color: theme.text,
                lineHeight: 1.1,
              }}
            >
              {it}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function Quote({ text, theme, frames }: { text: string; theme: Theme; frames: number }) {
  const f = useCurrentFrame();
  const words = text.split(/\s+/).filter(Boolean);
  const shown = Math.ceil(
    interpolate(f, [0, Math.max(10, frames * 0.6)], [0, words.length], { extrapolateRight: "clamp" }),
  );
  return (
    <div style={{ width: 860, position: "relative" }}>
      <div
        style={{ fontFamily: family(theme.heading), fontSize: 300, lineHeight: 0.6, color: theme.accent, height: 120 }}
      >
        “
      </div>
      <div
        style={{
          fontFamily: family(theme.heading),
          fontWeight: 800,
          fontSize: text.length > 60 ? 74 : 96,
          lineHeight: 1.12,
          color: theme.text,
        }}
      >
        {words.map((w, i) => (
          <span key={i} style={{ opacity: i < shown ? 1 : 0.12 }}>
            {w}{" "}
          </span>
        ))}
      </div>
    </div>
  );
}

const VS = /\s+(?:vs\.?|versus|v\.)\s+/i;

function Versus({ text, emphasis, theme }: { text: string; emphasis: string[]; theme: Theme }) {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  let sides = text.split(VS);
  if (sides.length !== 2) sides = emphasis.length >= 2 ? emphasis.slice(0, 2) : [];
  if (sides.length !== 2) return <Burst text={text} emphasis={emphasis} theme={theme} />;
  const l = spring({ frame: f, fps, config: { damping: 15 } });
  const r = spring({ frame: f - 6, fps, config: { damping: 15 } });
  const badge = spring({ frame: f - 14, fps, config: { damping: 9, stiffness: 180 } });
  const side = (t: string, bg: string, from: number, s: number) => (
    <div
      style={{
        width: 880,
        padding: "70px 40px",
        borderRadius: 32,
        background: bg,
        color: "#111",
        fontFamily: family(theme.heading),
        fontWeight: 800,
        fontSize: t.length > 18 ? 76 : 110,
        textAlign: "center",
        lineHeight: 1.05,
        transform: `translateX(${(1 - s) * from}px)`,
      }}
    >
      {t}
    </div>
  );
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 40 }}>
      {side(sides[0], theme.primary, -1100, l)}
      <div
        style={{
          fontFamily: family(theme.heading),
          fontWeight: 800,
          fontSize: 120,
          color: theme.text,
          transform: `scale(${badge}) rotate(${(1 - badge) * -30}deg)`,
        }}
      >
        VS
      </div>
      {side(sides[1], theme.accent, 1100, r)}
    </div>
  );
}

export function KineticScene({ scene, theme, frames }: { scene: SceneIn; theme: Theme; frames: number }) {
  const text = (scene.on_screen_text || scene.narration).trim();
  const body =
    scene.kind === "big_number" ? (
      <BigNumber text={text} emphasis={scene.emphasis} theme={theme} />
    ) : scene.kind === "list" ? (
      <List text={text} emphasis={scene.emphasis} theme={theme} frames={frames} />
    ) : scene.kind === "quote" ? (
      <Quote text={text} theme={theme} frames={frames} />
    ) : scene.kind === "versus" ? (
      <Versus text={text} emphasis={scene.emphasis} theme={theme} />
    ) : (
      <Burst text={text} emphasis={scene.emphasis} theme={theme} />
    );
  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 50% 40%, ${theme.primary}33 0%, ${theme.background} 65%)`,
        backgroundColor: theme.background,
        alignItems: "center",
        // the text sits in the upper middle of the safe area, clear of the captions
        justifyContent: "flex-start",
        paddingTop: 300,
      }}
    >
      <div style={{ height: 820, display: "flex", alignItems: "center", justifyContent: "center" }}>{body}</div>
    </AbsoluteFill>
  );
}
