"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { api, ApiError, setCsrfToken, type Me } from "@/lib/session";

type SessionState = { me: Me | null; can: (permission: string) => boolean; reload: () => Promise<void> };

const SessionContext = createContext<SessionState | null>(null);

export function useSession(): SessionState {
  const s = useContext(SessionContext);
  if (!s) throw new Error("useSession outside SessionProvider");
  return s;
}

function toSignIn() {
  const next = window.location.pathname + window.location.search;
  window.location.assign(next === "/" ? "/signin" : `/signin?next=${encodeURIComponent(next)}`);
}

/**
 * Loads who is signed in; anyone without a valid session is sent to the sign-in page. Pages always
 * render (Next validates every segment); until the session arrives `me` is null and `can` is false.
 */
export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      const m = await api<Me>("/api/me");
      setCsrfToken(m.csrf_token);
      setMe(m);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) toSignIn();
      else setError(e instanceof Error ? e.message : "Couldn't load your account.");
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- loading the session once on mount
    void reload();
  }, [reload]);

  const can = (p: string) => me?.permissions.includes(p) ?? false;
  return (
    <SessionContext.Provider value={{ me, can, reload }}>
      {error ? (
        <p role="alert" className="p-6 text-red-700">
          {error}
        </p>
      ) : null}
      {children}
    </SessionContext.Provider>
  );
}
