/** The 10 stick-scene backgrounds (catalog.json `backgrounds`), drawn in code. Each says which ink the
 * figure and props use on it. Dark ones stay above the black-frame threshold (docs/03 §9.4 blackdetect). */
import type { ReactNode } from "react";

import type { Background } from "../catalog";

type Bg = { ink: string; head: string; draw: (w: number, h: number, accent: string) => ReactNode };

const DARK_INK = "#1f2937";
const LIGHT_INK = "#f8fafc";

/** A fixed pseudo-random sequence (deterministic: the same video every time). */
function seq(n: number, seed: number) {
  let s = seed;
  return Array.from({ length: n }, () => {
    s = (s * 1103515245 + 12345) % 2147483648;
    return s / 2147483648;
  });
}

const fill = (w: number, h: number, c: string) => <rect width={w} height={h} fill={c} />;
const floor = (w: number, y: number, c: string) => <rect y={y} width={w} height={2000} fill={c} />;

export const BACKGROUNDS: Record<Background, Bg> = {
  plain: { ink: DARK_INK, head: "#fffdf7", draw: (w, h) => fill(w, h, "#f6f1e4") },
  grid: {
    ink: DARK_INK,
    head: "#ffffff",
    draw: (w, h) => (
      <>
        {fill(w, h, "#f8fafc")}
        {Array.from({ length: Math.ceil(w / 60) + 1 }, (_, i) => (
          <line key={`v${i}`} x1={i * 60} y1={0} x2={i * 60} y2={h} stroke="#cbd5e1" strokeWidth={2} />
        ))}
        {Array.from({ length: Math.ceil(h / 60) + 1 }, (_, i) => (
          <line key={`h${i}`} x1={0} y1={i * 60} x2={w} y2={i * 60} stroke="#cbd5e1" strokeWidth={2} />
        ))}
      </>
    ),
  },
  space: {
    ink: LIGHT_INK,
    head: "#1e2756",
    draw: (w, h) => {
      const r = seq(240, 7);
      return (
        <>
          <defs>
            <radialGradient id="neb" cx="0.6" cy="0.35" r="0.8">
              <stop offset="0" stopColor="#3b3f8f" />
              <stop offset="1" stopColor="#171e44" />
            </radialGradient>
          </defs>
          <rect width={w} height={h} fill="url(#neb)" />
          {Array.from({ length: 80 }, (_, i) => (
            <circle key={i} cx={r[i * 3] * w} cy={r[i * 3 + 1] * h} r={1.5 + r[i * 3 + 2] * 3} fill="#e0e7ff" />
          ))}
        </>
      );
    },
  },
  sky: {
    ink: DARK_INK,
    head: "#ffffff",
    draw: (w, h) => (
      <>
        <defs>
          <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#7cc4f0" />
            <stop offset="1" stopColor="#e3f3fc" />
          </linearGradient>
        </defs>
        <rect width={w} height={h} fill="url(#sky)" />
        {[
          [220, 380, 1],
          [800, 560, 0.8],
          [480, 800, 0.6],
        ].map(([x, y, s], i) => (
          <g key={i} transform={`translate(${x} ${y}) scale(${s})`} fill="#ffffff" opacity={0.92}>
            <ellipse cx={0} cy={0} rx={130} ry={50} />
            <ellipse cx={-60} cy={-30} rx={70} ry={55} />
            <ellipse cx={50} cy={-40} rx={80} ry={65} />
          </g>
        ))}
      </>
    ),
  },
  lab: {
    ink: DARK_INK,
    head: "#ffffff",
    draw: (w, h) => (
      <>
        {fill(w, h, "#e8eef5")}
        {[480, 700].map((y) => (
          <rect key={y} x={60} y={y} width={w - 120} height={14} rx={4} fill="#94a3b8" />
        ))}
        {[120, 260, 420, 640, 820].map((x, i) => (
          <g key={x} transform={`translate(${x} ${i % 2 ? 700 : 480})`} fill="none" stroke="#64748b" strokeWidth={6}>
            <path d={i % 2 ? "M-20 0 v-60 h40 v60" : "M-12 0 l-30 -10 l20 -60 h24 l20 60 z"} />
          </g>
        ))}
        {floor(w, 1500, "#cbd5e1")}
      </>
    ),
  },
  classroom: {
    ink: DARK_INK,
    head: "#ffffff",
    draw: (w, h) => (
      <>
        {fill(w, h, "#fbf6e3")}
        <rect x={90} y={330} width={w - 180} height={420} rx={10} fill="#2f4f3a" stroke="#a16207" strokeWidth={16} />
        <path d="M160 460 h300 M160 540 h420 M160 620 h220" stroke="#e7f0e9" strokeWidth={8} opacity={0.6} />
        {floor(w, 1500, "#d6c7a1")}
      </>
    ),
  },
  city: {
    ink: DARK_INK,
    head: "#ffffff",
    draw: (w, h) => {
      const r = seq(40, 3);
      return (
        <>
          <defs>
            <linearGradient id="dusk" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#fde4b0" />
              <stop offset="1" stopColor="#f9c2b8" />
            </linearGradient>
          </defs>
          <rect width={w} height={h} fill="url(#dusk)" />
          {Array.from({ length: 9 }, (_, i) => {
            const bw = 100 + r[i] * 60;
            const bh = 300 + r[i + 10] * 450;
            return <rect key={i} x={i * 125 - 20} y={1500 - bh} width={bw} height={bh} fill="#c7cede" />;
          })}
          {floor(w, 1500, "#9aa5b8")}
        </>
      );
    },
  },
  nature: {
    ink: DARK_INK,
    head: "#ffffff",
    draw: (w, h) => (
      <>
        {fill(w, h, "#dff1fb")}
        <circle cx={w - 200} cy={380} r={90} fill="#fde68a" />
        <path d={`M0 1250 Q ${w * 0.3} 1050 ${w * 0.6} 1220 T ${w} 1180 V ${h} H 0 Z`} fill="#a7d99b" />
        <path d={`M0 1420 Q ${w * 0.5} 1300 ${w} 1430 V ${h} H 0 Z`} fill="#7cc576" />
      </>
    ),
  },
  ocean: {
    ink: DARK_INK,
    head: "#ffffff",
    draw: (w, h) => (
      <>
        <defs>
          <linearGradient id="sea" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#e0f2fe" />
            <stop offset="0.55" stopColor="#a5dcf6" />
            <stop offset="1" stopColor="#5bb8e6" />
          </linearGradient>
        </defs>
        <rect width={w} height={h} fill="url(#sea)" />
        {[1100, 1250, 1400].map((y) => (
          <path
            key={y}
            d={`M0 ${y} q 90 -40 180 0 t 180 0 t 180 0 t 180 0 t 180 0 t 180 0`}
            stroke="#ffffff"
            strokeWidth={8}
            fill="none"
            opacity={0.7}
          />
        ))}
        {floor(w, 1500, "#f2dfb0")}
      </>
    ),
  },
  dark: {
    ink: LIGHT_INK,
    head: "#26334a",
    draw: (w, h, accent) => (
      <>
        {fill(w, h, "#1e2a3d")}
        <circle cx={w / 2} cy={h * 0.42} r={520} fill={accent} opacity={0.12} />
      </>
    ),
  },
};

export const background = (name: string | null | undefined) =>
  (BACKGROUNDS as Record<string, Bg | undefined>)[name ?? "plain"] ?? BACKGROUNDS.plain;
