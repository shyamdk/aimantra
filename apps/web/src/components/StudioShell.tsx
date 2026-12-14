"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { HealthIndicator } from "@/components/HealthIndicator";
import { Notifications } from "@/components/Notifications";
import { SessionProvider, useSession } from "@/components/SessionProvider";
import { UserMenu } from "@/components/UserMenu";
import { visibleNav } from "@/lib/nav";

function Shell({ appName, children }: { appName: string; children: ReactNode }) {
  const { can } = useSession();
  return (
    <>
      <nav className="w-52 shrink-0 border-r border-zinc-200 p-4" aria-label="Main">
        <Link href="/" className="mb-6 block text-lg font-semibold">
          {appName}
        </Link>
        <ul className="space-y-1">
          {visibleNav(can).map((n) => (
            <li key={n.href}>
              <Link href={n.href} className="block rounded px-2 py-1.5 hover:bg-zinc-100">
                {n.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <div className="flex flex-1 flex-col">
        <header className="flex items-center justify-end gap-6 border-b border-zinc-200 px-6 py-3">
          <HealthIndicator />
          <Notifications />
          <UserMenu />
        </header>
        <main className="flex-1 p-6">{children}</main>
      </div>
    </>
  );
}

export function StudioShell({ appName, children }: { appName: string; children: ReactNode }) {
  return (
    <SessionProvider>
      <Shell appName={appName}>{children}</Shell>
    </SessionProvider>
  );
}
