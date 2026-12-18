import path from "node:path";
import type { NextConfig } from "next";

const isProd = process.env.NODE_ENV === "production";

/**
 * Security headers on every response from the web service. The Cloudflare Worker (edge/) sets the same set on the
 * way out; these are the fallback, so the app is safe even when reached another way (local runs, a misrouted
 * request). The page Content-Security-Policy is NOT here: it carries a per-request nonce, so src/middleware.ts sets it.
 */
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  // No X-Frame-Options: framing is decided by the page CSP's frame-ancestors (src/lib/csp.ts), which can allow the
  // owner's portfolio site; X-Frame-Options can only say DENY or SAMEORIGIN.
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  {
    key: "Permissions-Policy",
    value:
      "camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), hid=(), midi=(), display-capture=(), browsing-topics=(), accelerometer=(), gyroscope=(), magnetometer=(), xr-spatial-tracking=(), idle-detection=()",
  },
  // The app opens no popups that need to talk back (external links use rel="noopener").
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Cross-Origin-Resource-Policy", value: "same-origin" },
  { key: "X-Permitted-Cross-Domain-Policies", value: "none" },
  { key: "X-DNS-Prefetch-Control", value: "off" },
  // Two years, subdomains, preload: the form hstspreload.org accepts. Browsers ignore it over plain http (local runs).
  ...(isProd ? [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains; preload" }] : []),
];

const nextConfig: NextConfig = {
  outputFileTracingRoot: path.join(__dirname),
  output: "standalone",
  reactStrictMode: true,
  // No "X-Powered-By: Next.js" banner.
  poweredByHeader: false,
  // The app renders no next/image. Turning the optimizer off removes /_next/image, an endpoint that resizes on
  // demand (CPU and egress amplifier) and is not covered by the page CSP.
  images: { unoptimized: true },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
