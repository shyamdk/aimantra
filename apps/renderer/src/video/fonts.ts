/** The channel fonts (the Font enum in the API), bundled from @fontsource (SIL Open Font License), latin
 * subset, regular and extra-bold. Loaded with the FontFace API before the first frame (delayRender), so
 * no frame is ever drawn in a fallback font, which would make two renders of the same video differ. */
import { continueRender, delayRender } from "remotion";

import baloo400 from "@fontsource/baloo-2/files/baloo-2-latin-400-normal.woff2";
import baloo800 from "@fontsource/baloo-2/files/baloo-2-latin-800-normal.woff2";
import bebas400 from "@fontsource/bebas-neue/files/bebas-neue-latin-400-normal.woff2";
import inter400 from "@fontsource/inter/files/inter-latin-400-normal.woff2";
import inter800 from "@fontsource/inter/files/inter-latin-800-normal.woff2";
import montserrat400 from "@fontsource/montserrat/files/montserrat-latin-400-normal.woff2";
import montserrat800 from "@fontsource/montserrat/files/montserrat-latin-800-normal.woff2";
import nunito400 from "@fontsource/nunito/files/nunito-latin-400-normal.woff2";
import nunito800 from "@fontsource/nunito/files/nunito-latin-800-normal.woff2";
import poppins400 from "@fontsource/poppins/files/poppins-latin-400-normal.woff2";
import poppins800 from "@fontsource/poppins/files/poppins-latin-800-normal.woff2";
import slab400 from "@fontsource/roboto-slab/files/roboto-slab-latin-400-normal.woff2";
import slab800 from "@fontsource/roboto-slab/files/roboto-slab-latin-800-normal.woff2";

export const FONTS: Record<string, { 400: string; 800: string }> = {
  Inter: { 400: inter400, 800: inter800 },
  Poppins: { 400: poppins400, 800: poppins800 },
  Montserrat: { 400: montserrat400, 800: montserrat800 },
  "Bebas Neue": { 400: bebas400, 800: bebas400 }, // one weight only
  Nunito: { 400: nunito400, 800: nunito800 },
  "Roboto Slab": { 400: slab400, 800: slab800 },
  "Baloo 2": { 400: baloo400, 800: baloo800 },
};

export const family = (name: string) => `"${FONTS[name] ? name : "Inter"}", sans-serif`;

let loading: Promise<void> | null = null;

/** Load every bundled font once per page. */
export function loadFonts() {
  if (loading || typeof document === "undefined") return;
  const handle = delayRender("fonts");
  loading = Promise.all(
    Object.entries(FONTS).flatMap(([name, files]) =>
      ([400, 800] as const).map(async (weight) => {
        const face = new FontFace(name, `url(${files[weight]}) format("woff2")`, { weight: String(weight) });
        document.fonts.add(await face.load());
      }),
    ),
  ).then(() => continueRender(handle));
}
