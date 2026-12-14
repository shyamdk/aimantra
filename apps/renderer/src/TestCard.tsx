import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";

export type TestCardProps = { title: string; subtitle: string };

/** F0 test composition: proves bundling, fonts, animation and encoding work end to end. */
export const TestCard = ({ title, subtitle }: TestCardProps) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const pop = spring({ frame, fps, config: { damping: 12 } });
  const progress = interpolate(frame, [0, durationInFrames - 1], [0, 100]);
  return (
    <AbsoluteFill
      style={{
        background: "linear-gradient(160deg, #0f172a, #1e3a8a)",
        color: "white",
        fontFamily: "sans-serif",
        justifyContent: "center",
        alignItems: "center",
      }}
    >
      <div style={{ fontSize: 120, fontWeight: 800, transform: `scale(${pop})` }}>{title}</div>
      <div style={{ fontSize: 48, opacity: 0.8, marginTop: 24 }}>{subtitle}</div>
      <div style={{ position: "absolute", bottom: 160, left: 120, right: 120, height: 12, background: "#334155" }}>
        <div style={{ width: `${progress}%`, height: "100%", background: "#38bdf8" }} />
      </div>
    </AbsoluteFill>
  );
};
