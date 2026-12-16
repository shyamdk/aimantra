/** The layers over every scene (docs/03 §9.2): captions in the channel's caption style, the hook at the
 * start, a progress cue, the channel watermark and the end card. All text stays inside layout.json's
 * boxes, which sit inside the platforms' safe area. */
import { useMemo } from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";

import { groupAt, groupWords } from "./captions";
import { family } from "./fonts";
import layout from "./layout.json";
import type { Theme, Word } from "./types";

const box = (b: { x: number; y: number; w: number; h: number }) =>
  ({ position: "absolute", left: b.x, top: b.y, width: b.w, height: b.h }) as const;

export function Captions({ words, theme, hideAfterMs }: { words: Word[]; theme: Theme; hideAfterMs: number }) {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const ms = (f / fps) * 1000;
  const groups = useMemo(() => groupWords(words, theme.caption_style), [words, theme.caption_style]);
  const g = groupAt(groups, ms);
  if (!g || ms >= hideAfterMs) return null;
  const b = layout.boxes.captions;
  const style = theme.caption_style;
  if (style === "bold_pop") {
    const s = spring({ frame: f - Math.round((g.start / 1000) * fps), fps, config: { damping: 10, stiffness: 220 } });
    return (
      <div style={{ ...box(b), display: "flex", alignItems: "center", justifyContent: "center" }}>
        <div
          style={{
            fontFamily: family(theme.heading),
            fontWeight: 800,
            fontSize: 112,
            lineHeight: 1,
            textAlign: "center",
            textTransform: "uppercase",
            color: theme.primary,
            WebkitTextStroke: "10px #111",
            paintOrder: "stroke fill",
            transform: `scale(${0.7 + 0.3 * s})`,
            maxWidth: b.w,
          }}
        >
          {g.words.map((w) => w.w).join(" ")}
        </div>
      </div>
    );
  }
  if (style === "minimal") {
    return (
      <div style={{ ...box(b), display: "flex", alignItems: "flex-end", justifyContent: "center" }}>
        <div
          style={{
            fontFamily: family(theme.body),
            fontWeight: 800,
            fontSize: 54,
            lineHeight: 1.2,
            textAlign: "center",
            color: "#fff",
            textShadow: "0 2px 10px rgba(0,0,0,0.9), 0 0 3px rgba(0,0,0,0.9)",
            maxWidth: b.w,
          }}
        >
          {g.words.map((w) => w.w).join(" ")}
        </div>
      </div>
    );
  }
  // word_highlight: the group in a dark box, the word being said in the primary colour
  return (
    <div style={{ ...box(b), display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div
        style={{
          background: "rgba(10,10,15,0.72)",
          borderRadius: 26,
          padding: "18px 30px",
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          gap: "4px 20px",
          maxWidth: b.w,
          fontFamily: family(theme.heading),
          fontWeight: 800,
          fontSize: 76,
          lineHeight: 1.1,
          textTransform: "uppercase",
        }}
      >
        {g.words.map((w, k) => {
          const on = ms >= w.s && ms < w.e + 80;
          return (
            <span
              key={k}
              style={{
                color: on ? theme.primary : "#fff",
                transform: on ? "scale(1.08)" : undefined,
                display: "inline-block",
              }}
            >
              {w.w}
            </span>
          );
        })}
      </div>
    </div>
  );
}

export function Hook({ text, theme, frames }: { text: string; theme: Theme; frames: number }) {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  if (!text || f >= frames) return null;
  const s = spring({ frame: f, fps, config: { damping: 12, stiffness: 170 } });
  const out = interpolate(f, [frames - 8, frames], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <div
      style={{
        ...box(layout.boxes.hook),
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        opacity: out,
      }}
    >
      <div
        style={{
          background: theme.accent,
          color: "#fff",
          fontFamily: family(theme.heading),
          fontWeight: 800,
          fontSize: text.length > 50 ? 60 : text.length > 26 ? 76 : 96,
          lineHeight: 1.08,
          textAlign: "center",
          padding: "26px 36px",
          borderRadius: 26,
          transform: `scale(${s}) rotate(${(1 - s) * -4}deg)`,
          boxShadow: "0 12px 40px rgba(0,0,0,0.35)",
          maxWidth: layout.boxes.hook.w,
        }}
      >
        {text}
      </div>
    </div>
  );
}

export function ProgressCue({ color }: { color: string }) {
  const f = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  return (
    <div
      style={{
        position: "absolute",
        top: 0,
        left: 0,
        height: 10,
        width: `${((f + 1) / durationInFrames) * 100}%`,
        background: color,
      }}
    />
  );
}

export function Watermark({ theme }: { theme: Theme }) {
  if (!theme.watermark) return null;
  return (
    <div
      style={{
        ...box(layout.boxes.watermark),
        display: "flex",
        alignItems: "center",
        justifyContent: "flex-end",
        fontFamily: family(theme.heading),
        fontWeight: 800,
        fontSize: 36,
        color: "#fff",
        opacity: 0.75,
        textShadow: "0 1px 6px rgba(0,0,0,0.7)",
        whiteSpace: "nowrap",
      }}
    >
      {theme.watermark}
    </div>
  );
}

export function EndCard({
  title,
  subtitle,
  theme,
  from,
}: {
  title: string;
  subtitle: string;
  theme: Theme;
  from: number;
}) {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  if (f < from) return null;
  const s = spring({ frame: f - from, fps, config: { damping: 14 } });
  return (
    <AbsoluteFill
      style={{
        // a colour glow, never a plain dark card: a near-black end card fails the black-frame check
        background: `radial-gradient(circle at 50% 45%, ${theme.primary}55 0%, ${theme.background} 75%)`,
        backgroundColor: theme.background,
        opacity: Math.min(1, s * 1.1),
      }}
    >
      <div
        style={{
          ...box(layout.boxes.end_card),
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: 30,
          transform: `scale(${0.8 + 0.2 * s})`,
          opacity: s,
          textAlign: "center",
        }}
      >
        <div
          style={{
            fontFamily: family(theme.heading),
            fontWeight: 800,
            fontSize: 110,
            color: theme.primary,
            lineHeight: 1,
          }}
        >
          {title}
        </div>
        {subtitle && (
          <div style={{ fontFamily: family(theme.body), fontWeight: 800, fontSize: 54, color: "#fff" }}>{subtitle}</div>
        )}
      </div>
    </AbsoluteFill>
  );
}
