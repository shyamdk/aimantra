"use client";

import { useSearchParams } from "next/navigation";

import { SIGNIN_ERRORS } from "@/lib/session";

/** Sign in with Google (invite-only). The API runs the whole flow; this page only starts it. */
export function SignIn({ appName }: { appName: string }) {
  const params = useSearchParams();
  const error = params.get("error");
  const next = params.get("next");
  const start = `/api/auth/google/start${next ? `?next=${encodeURIComponent(next)}` : ""}`;
  return (
    <section className="w-full max-w-sm space-y-6 rounded-lg border border-zinc-200 p-8">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold">{appName}</h1>
        <p className="text-zinc-600">Sign in with the Google account you were invited with.</p>
      </div>
      {error ? (
        <p role="alert" className="rounded bg-red-50 p-3 text-sm text-red-800">
          {SIGNIN_ERRORS[error] ?? "Sign-in failed. Please try again."}
        </p>
      ) : null}
      <a
        href={start}
        className="block rounded bg-zinc-900 px-4 py-2.5 text-center font-medium text-white hover:bg-zinc-700"
      >
        Continue with Google
      </a>
    </section>
  );
}
