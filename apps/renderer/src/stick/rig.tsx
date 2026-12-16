import { spring } from "remotion";

import type { Expression, Pose as PoseName } from "../catalog";

/** A stick figure drawn from joint angles (docs/03 §9.2). Angles are in degrees, 0 = pointing straight
 * down, positive = rotating towards the right-hand side of the screen. Lower limbs are relative to their
 * upper limb, so a pose reads like a body. `drop` lowers the hips (sitting, slumping), in rig pixels. */
export type Pose = {
  lean: number; // whole body, around the hips
  head: number; // tilt
  lArm: number; // the arm on the screen's right (the figure's left, facing us)
  lFore: number; // forearm, relative to the upper arm
  rArm: number;
  rFore: number;
  lLeg: number;
  lShin: number;
  rLeg: number;
  rShin: number;
  drop: number;
};

const P = (p: Partial<Pose>): Pose => ({
  lean: 0,
  head: 0,
  lArm: 12,
  lFore: 0,
  rArm: -12,
  rFore: 0,
  lLeg: 8,
  lShin: 0,
  rLeg: -8,
  rShin: 0,
  drop: 0,
  ...p,
});

/** The pose library: every name in catalog.json's `poses`, and nothing else (a test checks both ways). */
export const POSES: Record<PoseName, Pose> & Record<string, Pose | undefined> = {
  stand: P({}),
  walk: P({ lArm: -18, rArm: 18, lLeg: 22, lShin: -8, rLeg: -22, rShin: 14 }),
  run: P({ lean: 12, lArm: -50, lFore: 85, rArm: 55, rFore: 80, lLeg: 45, lShin: -60, rLeg: -30, rShin: 40 }),
  point: P({ lean: -3, head: -6, lArm: 14, lFore: 6, rArm: -95, rFore: -5, rLeg: -10 }),
  shrug: P({ head: 8, lArm: 62, lFore: 88, rArm: -62, rFore: -88, lLeg: 9, rLeg: -9 }),
  think: P({ head: 10, rArm: -22, rFore: 158, lArm: 30, lFore: 70 }),
  celebrate: P({ head: -4, lArm: 150, lFore: 12, rArm: -150, rFore: -12, lLeg: 16, rLeg: -16 }),
  facepalm: P({ lean: 4, head: 14, rArm: -12, rFore: 168, lArm: 8 }),
  sit: P({ lArm: 30, lFore: 50, rArm: -30, rFore: -50, lLeg: 84, lShin: -84, rLeg: 76, rShin: -76, drop: 104 }),
  look_up: P({ lean: -5, head: -22, lArm: 150, lFore: -75, rArm: -14 }),
  hold_object: P({ lArm: 25, lFore: -110, rArm: -25, rFore: 110 }),
  explain: P({ head: -5, lArm: 72, lFore: -28, rArm: -24, rFore: -42 }),
  surprised: P({ lean: -4, head: -6, lArm: 135, lFore: 45, rArm: -135, rFore: -45, lLeg: 14, rLeg: -14 }),
  slump: P({ lean: 10, head: 22, lArm: 4, rArm: -2, lShin: -12, rShin: -10, drop: 10 }),
  wave: P({ head: 6, lArm: 128, lFore: 34 }),
};

/** Poses that keep moving while held: a small repeating motion added on top of the pose. */
const CYCLES: Record<string, (t: number) => Partial<Pose>> = {
  walk: (t) => {
    const s = Math.sin(t * Math.PI * 2 * 1.6);
    return { lLeg: 22 * s - 22, rLeg: -22 * s + 22, lArm: -18 * s + 18, rArm: 18 * s - 18 };
  },
  run: (t) => {
    const s = Math.sin(t * Math.PI * 2 * 2.6);
    return { lLeg: 40 * s, rLeg: -40 * s, lArm: -35 * s, rArm: 35 * s };
  },
  wave: (t) => ({ lFore: 22 * Math.sin(t * Math.PI * 2 * 2.2) }),
  think: (t) => ({ head: 3 * Math.sin(t * Math.PI * 2 * 0.5) }),
};

const KEYS = Object.keys(POSES.stand) as (keyof Pose)[];

/** Blend two poses: t = 0 gives a, t = 1 gives b (a spring may overshoot slightly, which reads as life). */
export function blend(a: Pose, b: Pose, t: number): Pose {
  const out = { ...a };
  for (const k of KEYS) out[k] = a[k] + (b[k] - a[k]) * t;
  return out;
}

function withCycle(name: string, pose: Pose, seconds: number): Pose {
  const c = CYCLES[name];
  if (!c) return pose;
  const add = c(seconds);
  const out = { ...pose };
  for (const k of Object.keys(add) as (keyof Pose)[]) out[k] += add[k] ?? 0;
  return out;
}

/** How far a pose change has got at `frame` (0 → 1, springy), the pose index, and the frame it began. */
function phase(count: number, frame: number, fps: number, hold: number) {
  const i = Math.max(0, Math.min(Math.floor(frame / hold), count - 1));
  const t = i === 0 ? 1 : spring({ frame: frame - i * hold, fps, config: { damping: 14, stiffness: 120, mass: 0.8 } });
  return { i, t };
}

/** The pose at `frame` for a list of poses shown in turn, `hold` frames each, with a spring between them. */
export function poseAt(names: string[], frame: number, fps: number, hold: number): Pose {
  const list = names.length ? names : ["stand"];
  const { i, t } = phase(list.length, frame, fps, hold);
  const cur = withCycle(list[i], POSES[list[i]] ?? POSES.stand, frame / fps);
  if (i === 0) return cur;
  const prev = withCycle(list[i - 1], POSES[list[i - 1]] ?? POSES.stand, frame / fps);
  return blend(prev, cur, t);
}

/** How much of the expression shows (0 → 1). The face settles together with the body: it changes on the
 * first pose's arrival (S3 found a face that changed before the body moved looked wrong). */
export function faceAt(frame: number, fps: number): number {
  return spring({ frame, fps, config: { damping: 20, stiffness: 140 } });
}

const rad = (d: number) => (d * Math.PI) / 180;
/** End point of a limb of length `len` at angle `deg` from straight down. */
const end = (x: number, y: number, deg: number, len: number) => ({
  x: x + Math.sin(rad(deg)) * len,
  y: y + Math.cos(rad(deg)) * len,
});

/** Eyes shut for 4 frames every few seconds, at a rhythm set by `seed` (deterministic, no randomness). */
function blinking(frame: number, seed: number) {
  const period = 96 + (seed % 5) * 9;
  return (frame + seed * 17) % period < 4;
}

function Face({
  expression,
  amount,
  frame,
  seed,
  ink,
}: {
  expression: Expression;
  amount: number;
  frame: number;
  seed: number;
  ink: string;
}) {
  const e = amount < 0.5 ? "neutral" : expression;
  const big = e === "surprised" || e === "excited";
  const eyes = blinking(frame, seed) ? (
    <path d="M-22 -8 h14 M8 -8 h14" stroke={ink} strokeWidth={5} strokeLinecap="round" />
  ) : e === "tired" ? (
    <path d="M-22 -6 h14 M8 -6 h14" stroke={ink} strokeWidth={5} strokeLinecap="round" />
  ) : (
    <>
      <circle cx={-14} cy={-8} r={big ? 7 : 5} fill={ink} />
      <circle cx={14} cy={-8} r={big ? 7 : 5} fill={ink} />
    </>
  );
  const brows: Partial<Record<Expression, string>> = {
    worried: "M-24 -24 L-8 -20 M8 -20 L24 -24",
    confused: "M-24 -22 L-8 -22 M8 -30 L24 -24",
    surprised: "M-24 -28 Q-15 -34 -6 -28 M6 -28 Q15 -34 24 -28",
  };
  const mouth: Record<Expression, string> = {
    neutral: "M-14 18 h28",
    happy: "M-18 12 Q0 32 18 12",
    excited: "M-20 10 Q0 40 20 10 Z",
    surprised: "M0 14 m-8 0 a8 10 0 1 0 16 0 a8 10 0 1 0 -16 0",
    confused: "M-14 20 Q-7 14 0 20 T14 18",
    tired: "M-14 22 Q0 14 14 22",
    worried: "M-16 24 Q0 10 16 24",
  };
  return (
    <g>
      {eyes}
      {brows[e] && <path d={brows[e]} stroke={ink} strokeWidth={4} strokeLinecap="round" fill="none" />}
      <path d={mouth[e]} stroke={ink} strokeWidth={5} fill={e === "excited" ? ink : "none"} strokeLinecap="round" />
    </g>
  );
}

/** The figure, standing on (x, y) = its feet line, `scale` 1 ≈ 600 px tall. Returns its hands' positions
 * too (in the parent's coordinates), so a prop can be held. */
export function StickFigure({
  pose,
  expression = "neutral",
  face = 1,
  frame = 0,
  seed = 0,
  x,
  y,
  scale = 1,
  color = "#111",
  headFill = "#fff",
}: {
  pose: Pose;
  expression?: Expression;
  face?: number;
  frame?: number;
  seed?: number;
  x: number;
  y: number;
  scale?: number;
  color?: string;
  headFill?: string;
}) {
  const g = figureGeometry(pose);
  const seat = pose.drop > 60;
  return (
    <g transform={`translate(${x} ${y}) scale(${scale})`}>
      {seat && <rect x={-70} y={g.hip.y + 8} width={170} height={-g.hip.y - 8} rx={12} fill={color} opacity={0.18} />}
      <g stroke={color} strokeWidth={16} strokeLinecap="round" strokeLinejoin="round" fill="none">
        <path d={g.lLeg} />
        <path d={g.rLeg} />
        <path d={`M${g.hip.x} ${g.hip.y} L${g.neck.x} ${g.neck.y}`} />
        <path d={g.lArm} />
        <path d={g.rArm} />
      </g>
      <g transform={`translate(${g.head.x} ${g.head.y}) rotate(${-(pose.lean + pose.head)})`}>
        <circle r={52} fill={headFill} stroke={color} strokeWidth={14} />
        <Face expression={expression} amount={face} frame={frame} seed={seed} ink={color} />
      </g>
    </g>
  );
}

/** Joint positions for a pose, feet at (0, 0). */
export function figureGeometry(pose: Pose) {
  const thigh = 120,
    shin = 120,
    torso = 190,
    upper = 105,
    fore = 95,
    headR = 52;
  const hip = { x: 0, y: -(thigh + shin) + pose.drop };
  const neck = end(hip.x, hip.y, 180 + pose.lean, torso);
  const shoulder = end(hip.x, hip.y, 180 + pose.lean, torso - 18);
  const head = end(neck.x, neck.y, 180 + pose.lean + pose.head, headR + 6);
  const limb = (from: { x: number; y: number }, a: number, b: number, l1: number, l2: number) => {
    const j = end(from.x, from.y, a + pose.lean, l1);
    const e = end(j.x, j.y, a + b + pose.lean, l2);
    return { d: `M${from.x} ${from.y} L${j.x} ${j.y} L${e.x} ${e.y}`, end: e };
  };
  const lArm = limb(shoulder, pose.lArm, pose.lFore, upper, fore);
  const rArm = limb(shoulder, pose.rArm, pose.rFore, upper, fore);
  // legs hang from the hips; when the hips drop (sitting) the shins still reach the floor
  const lLeg = limb(hip, pose.lLeg, pose.lShin, thigh, shin);
  const rLeg = limb(hip, pose.rLeg, pose.rShin, thigh, shin);
  return {
    hip,
    neck,
    head,
    lArm: lArm.d,
    rArm: rArm.d,
    lLeg: lLeg.d,
    rLeg: rLeg.d,
    hands: { l: lArm.end, r: rArm.end },
  };
}
