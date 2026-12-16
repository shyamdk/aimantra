/** Caption groups from word timings: a few words shown together, never across scenes or a sentence end.
 * Pure, so it is easy to test and the same words always give the same groups. */
import type { CaptionStyle, Word } from "./types";

export type Group = { words: Word[]; start: number; end: number; first: number };

const MAX: Record<CaptionStyle, number> = { word_highlight: 4, bold_pop: 2, minimal: 7 };
const HOLD_MS = 500; // a group stays up this long after its last word, unless the next one starts first

export function groupWords(words: Word[], style: CaptionStyle): Group[] {
  const max = MAX[style] ?? 4;
  const groups: Group[] = [];
  let cur: Word[] = [];
  let first = 0;
  const flush = () => {
    if (cur.length) groups.push({ words: cur, start: cur[0].s, end: cur[cur.length - 1].e, first });
    cur = [];
  };
  words.forEach((w, i) => {
    if (cur.length && (cur.length >= max || cur[cur.length - 1].scene !== w.scene)) flush();
    if (!cur.length) first = i;
    cur.push(w);
    if (/[.!?…]["”’)]*$/.test(w.w) || (style !== "minimal" && /[,;:]$/.test(w.w) && cur.length >= 2)) flush();
  });
  flush();
  for (let i = 0; i < groups.length; i++) {
    const next = groups[i + 1];
    groups[i].end = next ? Math.min(groups[i].end + HOLD_MS, next.start) : groups[i].end + HOLD_MS;
  }
  return groups;
}

/** The group showing at `ms`, if any. */
export function groupAt(groups: Group[], ms: number): Group | null {
  let lo = 0,
    hi = groups.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (groups[mid].end <= ms) lo = mid + 1;
    else if (groups[mid].start > ms) hi = mid - 1;
    else return groups[mid];
  }
  return null;
}
