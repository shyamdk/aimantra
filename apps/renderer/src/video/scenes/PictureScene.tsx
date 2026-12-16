/** A `photo` or `illustration` scene: the picture chosen for it, cropped to 9:16 around its focus point
 * and zoom (F7), moved by one of the 8 motions over the scene, with an optional credit line. */
import { AbsoluteFill, Easing, Img, interpolate, useCurrentFrame } from "remotion";

import { family } from "../fonts";
import layout from "../layout.json";
import { type SceneIn, type Theme, mediaUrl } from "../types";
import { OnScreenText } from "./OnScreenText";

/** Scale and shift (in % of the frame) at progress p (0 → 1) for each motion. */
export function motionAt(motion: string, p: number): { s: number; x: number; y: number } {
  switch (motion) {
    case "slow_zoom_in":
      return { s: 1 + 0.12 * p, x: 0, y: 0 };
    case "slow_zoom_out":
      return { s: 1.12 - 0.12 * p, x: 0, y: 0 };
    case "pan_left":
      return { s: 1.1, x: 3.5 - 7 * p, y: 0 };
    case "pan_right":
      return { s: 1.1, x: -3.5 + 7 * p, y: 0 };
    case "pan_up":
      return { s: 1.1, x: 0, y: 3.5 - 7 * p };
    case "pan_down":
      return { s: 1.1, x: 0, y: -3.5 + 7 * p };
    case "ken_burns":
      return { s: 1.04 + 0.1 * p, x: -2 + 4 * p, y: 1 - 2 * p };
    default:
      return { s: 1, x: 0, y: 0 };
  }
}

export function PictureScene({
  scene,
  theme,
  frames,
  mediaBase,
  textDelay,
}: {
  scene: SceneIn;
  theme: Theme;
  frames: number;
  mediaBase?: string;
  textDelay: number;
}) {
  const f = useCurrentFrame();
  const pic = scene.picture;
  const p = interpolate(f, [0, Math.max(1, frames)], [0, 1], {
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.quad),
  });
  const m = motionAt(scene.motion, p);
  const crop = pic?.crop ?? { x: 0.5, y: 0.5, zoom: 1 };
  const credit = layout.boxes.credit;
  return (
    <AbsoluteFill style={{ background: "#202020", overflow: "hidden" }}>
      {pic ? (
        <Img
          src={mediaUrl(mediaBase, pic.src)}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "cover",
            objectPosition: `${crop.x * 100}% ${crop.y * 100}%`,
            transformOrigin: `${crop.x * 100}% ${crop.y * 100}%`,
            transform: `translate(${m.x}%, ${m.y}%) scale(${crop.zoom * m.s})`,
          }}
        />
      ) : null}
      <AbsoluteFill style={{ background: "linear-gradient(to bottom, rgba(0,0,0,0) 50%, rgba(0,0,0,0.45) 100%)" }} />
      {pic?.credit ? (
        <div
          style={{
            position: "absolute",
            left: credit.x,
            top: credit.y,
            width: credit.w,
            height: credit.h,
            fontFamily: family(theme.body),
            fontSize: 26,
            color: "rgba(255,255,255,0.85)",
            textShadow: "0 1px 4px rgba(0,0,0,0.8)",
            overflow: "hidden",
            whiteSpace: "nowrap",
            textOverflow: "ellipsis",
          }}
        >
          {pic.credit}
        </div>
      ) : null}
      <OnScreenText text={scene.on_screen_text} theme={theme} delay={textDelay} />
    </AbsoluteFill>
  );
}
