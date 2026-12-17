/** The signed-in person, and a small client for the studio API (F1). */

export const SESSION_COOKIE = "am_session";

export type Role = "owner" | "editor" | "reviewer";

export type User = {
  id: string;
  email: string;
  name: string | null;
  avatar_url: string | null;
  role: Role;
  status: "invited" | "active" | "disabled";
  last_seen_at: string | null;
  created_at: string;
};

export type Me = { user: User; permissions: string[]; csrf_token: string };

export const ROLE_LABEL: Record<Role, string> = { owner: "Owner", editor: "Editor", reviewer: "Reviewer" };

export type FieldError = { field: string; message: string };

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public errors: FieldError[] = [],
  ) {
    super(message);
  }
}

let csrfToken = "";

export function setCsrfToken(token: string) {
  csrfToken = token;
}

/** Call the API from the browser. Changes carry the CSRF token; errors carry the API's message. */
/** Sent on `window` after any change the API accepted, so views that summarise (the video page's progress
 * line) can refresh without each tab having to tell them. */
export const CHANGED_EVENT = "aimantra:changed";

function changed(method: string): void {
  if (method !== "GET" && typeof window !== "undefined") window.dispatchEvent(new Event(CHANGED_EVENT));
}

export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const method = init.method ?? "GET";
  const headers: Record<string, string> = {};
  if (method !== "GET") headers["x-csrf-token"] = csrfToken;
  if (init.body !== undefined) headers["content-type"] = "application/json";
  const r = await fetch(path, {
    method,
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
    cache: "no-store",
  });
  if (!r.ok) {
    let detail = r.statusText || `HTTP ${r.status}`;
    let errors: FieldError[] = [];
    try {
      const b = (await r.json()) as { detail?: unknown; errors?: FieldError[] };
      if (typeof b.detail === "string") detail = b.detail;
      if (Array.isArray(b.errors)) errors = b.errors;
    } catch {
      /* not JSON */
    }
    throw new ApiError(r.status, detail, errors);
  }
  const out = (r.status === 204 ? undefined : await r.json()) as T;
  changed(method);
  return out;
}

/** Upload a file (multipart) with the CSRF token; errors carry the API's message, like `api`. */
export async function apiUpload<T>(path: string, form: FormData): Promise<T> {
  const r = await fetch(path, {
    method: "POST",
    headers: { "x-csrf-token": csrfToken },
    body: form,
    cache: "no-store",
  });
  if (!r.ok) {
    let detail = r.statusText || `HTTP ${r.status}`;
    try {
      const b = (await r.json()) as { detail?: unknown };
      if (typeof b.detail === "string") detail = b.detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(r.status, detail);
  }
  const out = (await r.json()) as T;
  changed("POST");
  return out;
}

/** Sign-in refusals, keyed by the code the API puts in /signin?error=… */
export const SIGNIN_ERRORS: Record<string, string> = {
  not_invited: "This Google account hasn't been invited. Ask the Owner to invite the email address you signed in with.",
  unverified: "Google hasn't verified this email address, so it can't be used to sign in.",
  account_mismatch: "This email is linked to a different Google account than the one used before. Ask the Owner.",
  disabled: "This account has been disabled. Ask the Owner.",
  cancelled: "Sign-in was cancelled.",
  expired: "The sign-in attempt expired or came from another tab. Please try again.",
  google: "Google sign-in failed. Please try again.",
  bad_origin: "Open studio at its usual address and sign in from there.",
  link_invalid: "This sign-in link has expired or was already used.",
};

/** Cloudflare Access also keeps a session on the tunnel address; signing out ends both there. */
export function afterSignOutUrl(hostname: string): string {
  const local = hostname === "localhost" || hostname === "127.0.0.1";
  return local ? "/signin" : "/cdn-cgi/access/logout";
}
