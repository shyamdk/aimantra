import { NextResponse, type NextRequest } from "next/server";

import { SESSION_COOKIE } from "@/lib/session";

/**
 * A quick check before any page renders: no session cookie means "go and sign in". It only looks for
 * the cookie; the API checks the session itself on every request, so this is convenience, not security.
 */
export function proxy(request: NextRequest) {
  if (request.cookies.has(SESSION_COOKIE)) return NextResponse.next();
  const next = request.nextUrl.pathname + request.nextUrl.search;
  const url = new URL("/signin", request.url);
  if (next !== "/") url.searchParams.set("next", next);
  return NextResponse.redirect(url);
}

export const config = {
  // pages only: not the API, the sign-in page, Next's own files or public files
  matcher: ["/((?!api/|signin|_next/|favicon.ico|robots.txt).*)"],
};
