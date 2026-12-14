import { navItem } from "@/lib/nav";

export function Placeholder({ href }: { href: string }) {
  const item = navItem(href);
  return (
    <section className="space-y-2">
      <h1 className="text-2xl font-semibold">{item.label}</h1>
      <p className="text-zinc-600">{item.blurb}</p>
      <p className="text-sm text-zinc-400">Arrives in {item.feature}.</p>
    </section>
  );
}
