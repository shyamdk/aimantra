export type NavItem = { href: string; label: string; feature: string; blurb: string };

/** Main navigation (docs/05 F0). Each section is filled in by the feature named. */
export const NAV: NavItem[] = [
  { href: "/topics", label: "Topics", feature: "F4", blurb: "Trending suggestions and your own prompts." },
  { href: "/videos", label: "Videos", feature: "F6", blurb: "The board: research, scripts, renders and approvals." },
  { href: "/assets", label: "Assets", feature: "F7", blurb: "Your images and music, with licences." },
  { href: "/results", label: "Results", feature: "F13", blurb: "Views, retention and cost per video (₹)." },
  { href: "/settings", label: "Settings", feature: "F2", blurb: "Channel profile, team and feature flags." },
];

export function navItem(href: string): NavItem {
  const item = NAV.find((n) => n.href === href);
  if (!item) throw new Error(`unknown nav item ${href}`);
  return item;
}
