/** A `stick_scene`: up to 3 figures, each going through its poses (1–4, evenly over the scene, sprung),
 * with a face, on one of the 10 backgrounds, and up to 4 props that pop in and float. A figure in the
 * `hold_object` pose holds the first prop. */
import { AbsoluteFill, spring, useCurrentFrame, useVideoConfig } from "remotion";

import { faceAt, figureGeometry, poseAt, StickFigure } from "../../stick/rig";
import { background } from "../backgrounds";
import { PropIcon } from "../props";
import type { SceneIn, Theme } from "../types";
import { OnScreenText } from "./OnScreenText";

const LAYOUT: Record<number, { x: number[]; scale: number }> = {
  1: { x: [400], scale: 1.3 },
  2: { x: [300, 780], scale: 1.1 },
  3: { x: [210, 540, 870], scale: 0.9 },
};
const FEET = 1150;

export function StickScene({
  scene,
  theme,
  frames,
  textDelay,
}: {
  scene: SceneIn;
  theme: Theme;
  frames: number;
  textDelay: number;
}) {
  const f = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const bg = background(scene.background);
  const chars = scene.characters.length
    ? scene.characters.slice(0, 3)
    : [{ id: "a", poses: ["stand"], expression: "neutral" as const }];
  const lay = LAYOUT[chars.length];
  const face = faceAt(f, fps);
  let held: { x: number; y: number } | null = null;
  const figures = chars.map((c, k) => {
    const hold = Math.max(1, Math.floor(frames / c.poses.length));
    const pose = poseAt(c.poses, f, fps, hold);
    const current = c.poses[Math.min(Math.floor(f / hold), c.poses.length - 1)];
    if (current === "hold_object" && held === null && scene.props.length) {
      const g = figureGeometry(pose);
      held = {
        x: lay.x[k] + ((g.hands.l.x + g.hands.r.x) / 2) * lay.scale,
        y: FEET + ((g.hands.l.y + g.hands.r.y) / 2) * lay.scale + 50 * lay.scale,
      };
    }
    return (
      <StickFigure
        key={c.id + k}
        pose={pose}
        expression={c.expression}
        face={face}
        frame={f}
        seed={k + scene.index * 3}
        x={lay.x[k]}
        y={FEET}
        scale={lay.scale}
        color={bg.ink}
        headFill={bg.head}
      />
    );
  });
  const heldAt = held as { x: number; y: number } | null;
  const props = scene.props.slice(0, 4).map((name, i) => {
    const pop = spring({ frame: f - 6 - i * 8, fps, config: { damping: 11, stiffness: 150 } });
    const bob = Math.sin((f / fps) * 2 + i) * 10;
    const size = 170;
    let x: number, y: number;
    if (i === 0 && heldAt) {
      ({ x, y } = heldAt);
    } else if (chars.length === 1) {
      x = 840;
      y = 520 + i * 200 + bob;
    } else {
      const n = scene.props.length;
      x = (width / (n + 1)) * (i + 1);
      y = 420 + bob;
    }
    return (
      <g key={name + i} transform={`translate(${x} ${y}) scale(${pop}) translate(${-x} ${-y})`}>
        {i === 0 && heldAt ? (
          <circle cx={x} cy={y} r={80 * lay.scale} fill={bg.head} stroke={bg.ink} strokeWidth={8} />
        ) : null}
        <PropIcon name={name} x={x} y={y} size={i === 0 && heldAt ? 115 * lay.scale : size} color={bg.ink} />
      </g>
    );
  });
  return (
    <AbsoluteFill>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
        {bg.draw(width, height, theme.accent)}
        {figures}
        {props}
      </svg>
      <OnScreenText text={scene.on_screen_text} theme={theme} delay={textDelay} />
    </AbsoluteFill>
  );
}
