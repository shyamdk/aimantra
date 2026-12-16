// Copy the outline drawings of the props that come from Tabler Icons (MIT, licence in src/video/icons.LICENSE)
// into src/video/icons.json, so the bundle carries 46 icons rather than 5,000.
// Run: node scripts/gen-icons.mjs   (again only when TABLER changes or @tabler/icons is updated)
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const pkg = path.dirname(require.resolve("@tabler/icons/package.json"));
const nodes = JSON.parse(readFileSync(path.join(pkg, "tabler-nodes-outline.json"), "utf8"));
const version = JSON.parse(readFileSync(path.join(pkg, "package.json"), "utf8")).version;

/** Catalog prop name → Tabler icon name. Props not listed here are drawn by hand (src/video/props.tsx). */
export const TABLER = {
  question_mark: "question-mark",
  exclamation: "exclamation-mark",
  lightbulb: "bulb",
  magnifier: "search",
  clock: "clock",
  calendar: "calendar",
  globe: "world",
  planet: "planet",
  moon: "moon",
  sun: "sun",
  rocket: "rocket",
  satellite: "satellite",
  telescope: "telescope",
  microscope: "microscope",
  flask: "flask",
  atom: "atom",
  dna: "dna",
  brain: "brain",
  heart: "heart",
  virus: "virus",
  tree: "tree",
  leaf: "leaf",
  water_drop: "droplet",
  flame: "flame",
  snowflake: "snowflake",
  cloud: "cloud",
  lightning: "bolt",
  mountain: "mountain",
  ocean_wave: "ripple",
  fish: "fish",
  insect: "bug",
  robot: "robot",
  computer: "device-desktop",
  phone: "device-mobile",
  chip: "cpu",
  battery: "battery-2",
  magnet: "magnet",
  gear: "settings",
  ruler: "ruler-2",
  scale: "scale",
  thermometer: "temperature",
  chart_up: "trending-up",
  chart_down: "trending-down",
  money: "cash",
  book: "book",
  map_pin: "map-pin",
};

const out = { source: `@tabler/icons ${version} (MIT)`, icons: {} };
for (const [prop, name] of Object.entries(TABLER)) {
  if (!nodes[name]) throw new Error(`Tabler has no icon "${name}" (for ${prop})`);
  // keep only path-like elements; drop the invisible bounding box
  out.icons[prop] = nodes[name].filter(([, a]) => !(a.stroke === "none" && a.fill === "none"));
}
writeFileSync(path.join(here, "../src/video/icons.json"), JSON.stringify(out, null, 1) + "\n");
writeFileSync(path.join(here, "../src/video/icons.LICENSE"), readFileSync(path.join(pkg, "LICENSE")));
console.log(`wrote ${Object.keys(out.icons).length} icons from @tabler/icons ${version}`);
