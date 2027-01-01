import { type NextRequest, NextResponse } from "next/server";

/** Only scripts that carry this request's random code may run, so injected ones don't. */
export function proxy(request: NextRequest) {
  const nonce = btoa(crypto.randomUUID());
  // React's development build needs eval for its error messages. The production build doesn't.
  const debug = process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : "";
  const policy = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${debug}`,
    // Charts and animations set styles on their elements, which can't carry the code.
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' blob: data:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", policy);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  return response;
}

export const config = { matcher: ["/((?!api/|_next/|icon.svg).*)"] };
