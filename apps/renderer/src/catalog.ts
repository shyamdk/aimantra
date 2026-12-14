/** What the renderer can draw, typed. The JSON is the single list; the API reads a copy of it. */
import catalog from "./catalog.json";

export const CATALOG = catalog;
export type Pose = (typeof catalog.poses)[number];
export type Prop = (typeof catalog.props)[number];
export type Background = (typeof catalog.backgrounds)[number];
export type Motion = (typeof catalog.motions)[number];
export type Expression = (typeof catalog.expressions)[number];
