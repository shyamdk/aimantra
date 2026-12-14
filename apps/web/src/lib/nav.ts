export type NavItem = { href: string; label: string; feature: string; blurb: string; permission?: string };

/** Main navigation (docs/05 F0, F1). Each section is filled in by the feature named. */
export const NAV: NavItem[] = [
  { href: "/topics", label: "Topics", feature: "F4", blurb: "Trending suggestions and your own prompts." },
  { href: "/videos", label: "Videos", feature: "F6", blurb: "The board: research, scripts, renders and approvals." },
  { href: "/assets", label: "Assets", feature: "F7", blurb: "Your images and music, with licences." },
  { href: "/results", label: "Results", feature: "F13", blurb: "Views, retention and cost per video (₹)." },
  {
    href: "/activity",
    label: "Activity",
    feature: "F1",
    blurb: "Who did what, newest first.",
    permission: "activity.view",
  },
  {
    href: "/people",
    label: "People",
    feature: "F1",
    blurb: "Invite teammates and set their roles.",
    permission: "team.manage",
  },
  {
    href: "/settings",
    label: "Settings",
    feature: "F2",
    blurb: "Channel profile, trend sources, team rules and feature flags.",
  },
];

export function navItem(href: string): NavItem {
  const item = NAV.find((n) => n.href === href);
  if (!item) throw new Error(`unknown nav item ${href}`);
  return item;
}

/** The sections this person may open. The API enforces the same rules; this only hides links. */
export function visibleNav(can: (permission: string) => boolean): NavItem[] {
  return NAV.filter((n) => !n.permission || can(n.permission));
}
