import type { Metadata } from "next";
import Link from "next/link";

import { HealthIndicator } from "@/components/HealthIndicator";
import { NAV } from "@/lib/nav";
import "./globals.css";

const APP_NAME = process.env.NEXT_PUBLIC_APP_NAME ?? "AI Mantra";

export const metadata: Metadata = {
  title: { default: APP_NAME, template: `%s · ${APP_NAME}` },
  description: "Trending topics to researched, approved short videos.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="flex min-h-full bg-white text-zinc-900">
        <nav className="w-52 shrink-0 border-r border-zinc-200 p-4" aria-label="Main">
          <Link href="/" className="mb-6 block text-lg font-semibold">
            {APP_NAME}
          </Link>
          <ul className="space-y-1">
            {NAV.map((n) => (
              <li key={n.href}>
                <Link href={n.href} className="block rounded px-2 py-1.5 hover:bg-zinc-100">
                  {n.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <div className="flex flex-1 flex-col">
          <header className="flex justify-end border-b border-zinc-200 px-6 py-3">
            <HealthIndicator />
          </header>
          <main className="flex-1 p-6">{children}</main>
        </div>
      </body>
    </html>
  );
}
