/** The 50 props (catalog.json `props`). 46 are outline icons from Tabler Icons (MIT; src/video/icons.json,
 * made by scripts/gen-icons.mjs; licence in icons.LICENSE); 4 Tabler doesn't have are drawn here. All are
 * 24 x 24 line drawings, drawn in the scene's ink colour. */
import type { ReactNode } from "react";

import icons from "./icons.json";

type Node = [string, Record<string, string>];

const OWN: Record<string, ReactNode> = {
  spine_diagram: (
    <>
      {[3, 7, 11, 15, 19].map((y) => (
        <rect key={y} x={8} y={y - 1.4} width={8} height={2.8} rx={1.2} />
      ))}
      <path d="M12 1v22" strokeDasharray="1 3" />
    </>
  ),
  cell: (
    <>
      <ellipse cx={12} cy={12} rx={10} ry={8} />
      <circle cx={13} cy={11} r={3} />
      <circle cx={7} cy={14} r={0.8} />
      <circle cx={17} cy={16} r={0.8} />
      <circle cx={8} cy={8} r={0.8} />
    </>
  ),
  bacteria: (
    <>
      <rect x={5} y={8} width={14} height={8} rx={4} />
      <path d="M5 12c-2 0 -2 -3 -4 -3M19 12c2 0 2 3 4 3M9 8c0 -2 -2 -3 -2 -5M15 16c0 2 2 3 2 5" />
      <circle cx={10} cy={12} r={0.8} />
      <circle cx={14} cy={12} r={0.8} />
    </>
  ),
  bird: (
    <>
      <path d="M3 12c3 -4 7 -4 9 -1c2 -3 6 -4 9 -2c-3 1 -4 3 -5 5c-1 3 -4 5 -8 4c-2 -1 -4 -3 -5 -6z" />
      <path d="M12 11l-3 5" />
      <circle cx={17.5} cy={10} r={0.6} />
    </>
  ),
};

/** A prop at (x, y) = its centre, `size` px square. */
export function PropIcon({
  name,
  x,
  y,
  size,
  color,
}: {
  name: string;
  x: number;
  y: number;
  size: number;
  color: string;
}) {
  const tabler = (icons.icons as unknown as Record<string, Node[]>)[name];
  const body = tabler
    ? tabler.map(([tag, attrs], i) => (tag === "path" ? <path key={i} d={attrs.d} /> : null))
    : (OWN[name] ?? null);
  return (
    <g
      transform={`translate(${x - size / 2} ${y - size / 2}) scale(${size / 24})`}
      fill="none"
      stroke={color}
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {body}
    </g>
  );
}

export const PROP_NAMES = [...Object.keys(icons.icons), ...Object.keys(OWN)];
