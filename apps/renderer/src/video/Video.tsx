/** The video (docs/03 §9.2): every scene in turn, timed by the voice-over (each scene starts when its
 * narration starts), with a short cross-fade between scenes and the shared layers on top. */
import { AbsoluteFill, Audio, type CalculateMetadataFunction, interpolate, Sequence, useCurrentFrame } from "remotion";

import { loadFonts } from "./fonts";
import { Captions, EndCard, Hook, ProgressCue, Watermark } from "./layers";
import { KineticScene } from "./scenes/KineticScene";
import { PictureScene } from "./scenes/PictureScene";
import { StickScene } from "./scenes/StickScene";
import { mediaUrl, type SceneIn, type Theme, type VideoProps } from "./types";

loadFonts();

export const FPS = 30;
const FADE = 8; // frames of cross-fade into each scene after the first
const HOOK_MS = 2800;
const END_CARD_MS = 1300; // the API ends the video 1.3 s after the last word (silence check: 1.5 s)

export const calculateMetadata: CalculateMetadataFunction<VideoProps> = ({ props }) => ({
  durationInFrames: Math.max(1, Math.ceil((props.duration_ms / 1000) * FPS)),
  fps: FPS,
});

const toFrame = (ms: number) => Math.round((ms / 1000) * FPS);

function Fade({ children, enabled }: { children: React.ReactNode; enabled: boolean }) {
  const f = useCurrentFrame();
  const o = enabled ? interpolate(f, [0, FADE], [0, 1], { extrapolateRight: "clamp" }) : 1;
  return <AbsoluteFill style={{ opacity: o }}>{children}</AbsoluteFill>;
}

function Scene({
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
  if (scene.kind === "stick_scene")
    return <StickScene scene={scene} theme={theme} frames={frames} textDelay={textDelay} />;
  if (scene.kind === "photo" || scene.kind === "illustration")
    return <PictureScene scene={scene} theme={theme} frames={frames} mediaBase={mediaBase} textDelay={textDelay} />;
  return <KineticScene scene={scene} theme={theme} frames={frames} />;
}

export const Video = (props: VideoProps) => {
  const total = Math.max(1, toFrame(props.duration_ms));
  const starts = props.scenes.map((s, i) => (i === 0 ? 0 : toFrame(s.start_ms)));
  const textKinds = new Set(["stick_scene", "photo", "illustration"]);
  const hookFrames = props.hook && props.scenes[0] && textKinds.has(props.scenes[0].kind) ? toFrame(HOOK_MS) : 0;
  const endFrom = Math.max(0, total - toFrame(END_CARD_MS));
  return (
    <AbsoluteFill style={{ background: props.theme.background }}>
      {props.scenes.map((s, i) => {
        const from = starts[i];
        const until = i + 1 < starts.length ? starts[i + 1] + FADE : total;
        const frames = Math.max(1, until - from);
        return (
          <Sequence key={s.index} from={from} durationInFrames={frames}>
            <Fade enabled={i > 0}>
              <Scene
                scene={s}
                theme={props.theme}
                frames={frames}
                mediaBase={props.media_base}
                textDelay={i === 0 ? hookFrames : 4}
              />
            </Fade>
          </Sequence>
        );
      })}
      <Hook text={props.hook} theme={props.theme} frames={hookFrames} />
      <Captions words={props.words} theme={props.theme} hideAfterMs={((endFrom + 6) / FPS) * 1000} />
      <ProgressCue color={props.theme.primary} />
      <Watermark theme={props.theme} />
      <EndCard title={props.end_card.title} subtitle={props.end_card.subtitle} theme={props.theme} from={endFrom} />
      {props.audio ? <Audio src={mediaUrl(props.media_base, props.audio)} /> : null}
    </AbsoluteFill>
  );
};
