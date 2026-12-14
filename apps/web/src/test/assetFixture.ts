import type { Asset } from "@/lib/assets";

/** A library picture for tests; override what the test is about. */
export function asset(p: Partial<Asset>): Asset {
  return {
    id: "a1",
    kind: "image",
    mime: "image/jpeg",
    width: 1200,
    height: 900,
    bytes: 200_000,
    filename: "moon.jpg",
    origin: "own",
    licence: "Own work",
    source_url: null,
    credit: "",
    tags: ["moon"],
    description: "A cratered Moon",
    safety_status: "pass",
    safety_reason: "An ordinary science photo.",
    provenance_ok: true,
    provenance_problem: null,
    usable: true,
    uploaded_by: "u1",
    uploaded_by_name: "Ed",
    created_at: "2026-12-15T00:00:00Z",
    removed: false,
    used_in: 0,
    ...p,
  };
}
