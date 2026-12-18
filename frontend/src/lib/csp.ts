/**
 * Content-Security-Policy for every HTML page. src/middleware.ts builds it per request with a fresh nonce; this
 * module is pure so it is unit-tested (src/lib/__tests__/csp.test.ts).
 *
 * - script-src: a fresh 128-bit nonce plus 'strict-dynamic'. Next reads the nonce from the request's CSP header and
 *   stamps it on its own bootstrap and chunk scripts; next-themes gets it from the root layout. Chunks those scripts
 *   load are trusted through 'strict-dynamic'. No 'unsafe-inline', so an injected <script> or on* handler never runs.
 *   'unsafe-eval' only under `next dev` (React's dev overlay and Fast Refresh need it).
 * - style-src keeps 'unsafe-inline': Radix (popover/tooltip positioning), Recharts and Sonner set style="" attributes
 *   and inject <style> at runtime. A style nonce would make browsers ignore 'unsafe-inline' and break them. Styles
 *   cannot run script; the script policy above is what stops XSS.
 * - connect-src 'self': in production the API is same-origin (/api through the Cloudflare Worker). A build with an
 *   absolute NEXT_PUBLIC_API_URL (local development) adds exactly that origin.
 * - Only the app itself and the owner's portfolio site may frame it (frame-ancestors); the app frames nothing
 *   (frame-src 'none'). X-Frame-Options is not sent: it cannot name an allowed site, and frame-ancestors wins.
 */

/** The one outside site allowed to show the app in a frame (the owner's portfolio). */
export const FRAME_ANCESTORS = "'self' https://portfolio-n-lilac.vercel.app";

export type CspOptions = { nonce: string; dev: boolean; apiOrigin?: string | null; frameable?: boolean };

/** Pages that change a key, the account or admin settings: only the app itself may frame them (no clickjacking from
 *  the portfolio site). In-app navigation to them inside a frame is client-side and unaffected. */
const NOT_FRAMEABLE = /^\/(?:settings|admin|welcome)(?:\/|$)/;

export function isFrameablePath(pathname: string): boolean {
  return !NOT_FRAMEABLE.test(pathname);
}

export function pageCsp({ nonce, dev, apiOrigin = null, frameable = true }: CspOptions): string {
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    `connect-src 'self'${apiOrigin ? ` ${apiOrigin}` : ""}`,
    "worker-src 'self' blob:",
    "manifest-src 'self'",
    "media-src 'self'",
    "frame-src 'none'",
    `frame-ancestors ${frameable ? FRAME_ANCESTORS : "'self'"}`,
    "form-action 'self'",
    "base-uri 'none'",
    "object-src 'none'",
    ...(dev ? [] : ["upgrade-insecure-requests"]),
  ].join("; ");
}

/** The origin of an absolute http(s) API URL, or null for a same-origin ("" or relative) API base. */
export function apiOriginFor(apiUrl: string): string | null {
  if (!/^https?:\/\//i.test(apiUrl) || /[\s;,'"]/.test(apiUrl)) return null;
  try {
    const origin = new URL(apiUrl).origin;
    // Only a clean origin goes into the policy; anything else could add sources.
    return /^https?:\/\/[A-Za-z0-9.-]+(?::\d+)?$/.test(origin) ? origin : null;
  } catch {
    return null;
  }
}

/** 128 random bits, base64 (Web Crypto: works in the Edge and Node runtimes). */
export function newNonce(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  let s = "";
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s);
}
