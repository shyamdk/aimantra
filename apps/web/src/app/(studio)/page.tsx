import Link from "next/link";

import { NAV } from "@/lib/nav";

export default function Home() {
  return (
    <section className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Studio</h1>
        <p className="text-zinc-600">From trending topics and your own prompts to researched, approved short videos.</p>
      </div>
      <ul className="grid gap-3 sm:grid-cols-2">
        {NAV.filter((n) => !n.permission).map((n) => (
          <li key={n.href}>
            <Link href={n.href} className="block rounded-lg border border-zinc-200 p-4 hover:border-zinc-400">
              <div className="font-medium">{n.label}</div>
              <div className="text-sm text-zinc-600">{n.blurb}</div>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
