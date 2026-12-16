import { Composition } from "remotion";

import { TestCard } from "./TestCard";
import { calculateMetadata, Video } from "./video/Video";
import { SAMPLE } from "./video/sample";

/** 1080 × 1920, 30 fps: the output format for every video (docs/03 §9.4). */
export const FORMAT = { width: 1080, height: 1920, fps: 30 } as const;

export const Root = () => (
  <>
    <Composition
      id="Test"
      component={TestCard}
      durationInFrames={3 * FORMAT.fps}
      {...FORMAT}
      defaultProps={{ title: "AI Mantra", subtitle: "renderer test · 3 s" }}
    />
    <Composition
      id="Video"
      component={Video}
      durationInFrames={1}
      {...FORMAT}
      defaultProps={SAMPLE}
      calculateMetadata={calculateMetadata}
    />
  </>
);
