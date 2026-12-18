/** Next middleware: origin lock and a per-request CSP nonce for every page (details below). */

import { NextResponse, type NextRequest } from "next/server";
import { API_URL } from "@/lib/config";
import { apiOriginFor, isFrameablePath, newNonce, pageCsp } from "@/lib/csp";
import { EDGE_HEADER, edgeGate } from "@/lib/edge-gate";

/**
 * Runs before every request to the web service (the matcher below excludes nothing).
 *
 * 1. Origin lock (src/lib/edge-gate.ts): without the Cloudflare Worker's edge secret the request is refused (403),
 *    sent to PUBLIC_URL (308), or, on a misconfigured production deploy, answered 503. This is the first step, so a
 *    refused request never renders anything.
 * 2. HTML pages only: a Content-Security-Policy with a fresh nonce (src/lib/csp.ts). The nonce goes on the REQUEST
 *    headers too (`x-nonce`, `Content-Security-Policy`): Next reads it there to stamp its own scripts, and the root
 *    layout passes it to next-themes. Build assets and public files pass through untouched.
 */
export function middleware(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const gate = edgeGate({
    method: request.method,
    host: request.headers.get("host"),
    pathname,
    search,
    provided: request.headers.get(EDGE_HEADER),
    env: {
      EDGE_SECRET: process.env.EDGE_SECRET,
      DEPLOY_ENV: process.env.DEPLOY_ENV,
      PUBLIC_URL: process.env.PUBLIC_URL,
    },
  });
  if (!gate.pass) {
    const headers = { "Cache-Control": "no-store", "Content-Type": "text/plain; charset=utf-8" };
    if (gate.status === 308) {
      return new NextResponse(null, { status: 308, headers: { ...headers, Location: gate.location } });
    }
    const body = gate.status === 503 ? "Service misconfigured" : "Forbidden";
    return new NextResponse(body, { status: gate.status, headers });
  }

  if (!PAGE_PATH.test(pathname)) return NextResponse.next();

  const nonce = newNonce();
  const csp = pageCsp({
    nonce,
    dev: process.env.NODE_ENV === "development",
    apiOrigin: apiOriginFor(API_URL),
    frameable: isFrameablePath(pathname),
  });
  const requestHeaders = new Headers(request.headers);
  // The secret has done its job; page code never needs to see it.
  requestHeaders.delete(EDGE_HEADER);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", csp);
  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

/** Who gets the page CSP: everything except build assets and files with an extension (public/). */
const PAGE_PATH = /^\/(?!_next\/static\/|_next\/image|api\/)(?!.*\.[A-Za-z0-9]{1,8}$).*$/;

export const config = {
  // Every path, including /_next/static and public files: the origin answers nothing without the edge secret.
  matcher: "/:path*",
};
