"use client";

import { useState } from "react";

import { useSession } from "@/components/SessionProvider";
import { afterSignOutUrl, api, ROLE_LABEL } from "@/lib/session";

export function UserMenu() {
  const { me } = useSession();
  const [busy, setBusy] = useState(false);

  async function signOut() {
    setBusy(true);
    try {
      await api("/api/auth/signout", { method: "POST" });
    } finally {
      window.location.assign(afterSignOutUrl(window.location.hostname));
    }
  }

  if (!me) return null;
  return (
    <div className="flex items-center gap-3 text-sm">
      <span>
        <span className="font-medium">{me.user.name ?? me.user.email}</span>{" "}
        <span className="text-zinc-500">· {ROLE_LABEL[me.user.role]}</span>
      </span>
      <button
        type="button"
        onClick={signOut}
        disabled={busy}
        className="rounded border border-zinc-300 px-2 py-1 hover:bg-zinc-100 disabled:opacity-50"
      >
        Sign out
      </button>
    </div>
  );
}
