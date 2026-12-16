/** The scene's on-screen text as a label at the top of the safe area (stick and picture scenes). */
import { spring, useCurrentFrame, useVideoConfig } from "remotion";

import { family } from "../fonts";
import layout from "../layout.json";
import type { Theme } from "../types";

export function OnScreenText({ text, theme, delay }: { text: string | null; theme: Theme; delay: number }) {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  if (!text) return null;
  const s = spring({ frame: f - delay, fps, config: { damping: 13, stiffness: 160 } });
  const box = layout.boxes.hook;
  return (
    <div
      style={{
        position: "absolute",
        left: box.x,
        top: box.y,
        width: box.w,
        display: "flex",
        justifyContent: "center",
        transform: `scale(${s})`,
        opacity: Math.min(1, s * 1.5),
      }}
    >
      <div
        style={{
          background: theme.primary,
          color: "#111",
          fontFamily: family(theme.heading),
          fontWeight: 800,
          fontSize: text.length > 24 ? 64 : 84,
          lineHeight: 1.05,
          textAlign: "center",
          padding: "16px 34px",
          borderRadius: 20,
          boxShadow: "0 10px 30px rgba(0,0,0,0.25)",
          maxWidth: box.w,
        }}
      >
        {text}
      </div>
    </div>
  );
}
