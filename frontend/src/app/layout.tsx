/** Root layout: fonts, the CSP nonce from middleware, Providers, the route progress bar and the waking banner. */

import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import localFont from "next/font/local";
import { Suspense } from "react";
import { Providers } from "@/components/providers";
import { RouteProgress } from "@/components/route-progress";
import { WakingBanner } from "@/components/waking-banner";
import "./globals.css";

/**
 * Display face for the wordmark: Figtree Black (900), SIL Open Font License 1.1 (src/fonts/OFL.txt).
 * Self-hosted, latin subset only (11 kB), so no request leaves our origin.
 */
/**
 * UI and heading face: Funnel Display (variable 300-800), SIL Open Font License 1.1 (src/fonts/OFL-FunnelDisplay.txt).
 * Headlines use 400, small interface text 500.
 */
const funnel = localFont({
  src: "../fonts/FunnelDisplay-Variable.ttf",
  weight: "300 800",
  style: "normal",
  display: "swap",
  variable: "--font-funnel",
  preload: true,
});

// The Northstar wordmark face: Unbounded ExtraBold (OFL), a static 800 instance subset to Latin. Preloaded so the
// particle sampler (which waits for it) never samples a fallback face.
const unbounded = localFont({
  src: "../fonts/unbounded-800-latin.woff2",
  weight: "800",
  style: "normal",
  display: "swap",
  variable: "--font-unbounded",
  preload: true,
});

// Monospace face for ids, model names and numbers: Geist Mono (variable 100-900), SIL Open Font License 1.1
// (src/fonts/OFL-GeistMono.txt), the same file and settings as the geist package's GeistMono export. NOT preloaded:
// it is mostly used on signed-in pages (the landing has it only for the small code text on the cube's back face,
// where a late swap is fine), and a preload made every page fetch its 71 kB at high priority during first load.
const geistMono = localFont({
  src: "../fonts/GeistMono-Variable.woff2",
  weight: "100 900",
  variable: "--font-geist-mono",
  adjustFontFallback: false,
  fallback: ["ui-monospace", "SFMono-Regular", "Roboto Mono", "Menlo", "Monaco", "Liberation Mono", "DejaVu Sans Mono", "Courier New", "monospace"],
  preload: false,
});

export const metadata: Metadata = {
  title: { default: "Northstar - autonomous academic project mentor", template: "%s · Northstar" },
  description: "Refines your scope, finds datasets, plans milestones and reviews your progress against a checklist.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#efefef" },
    { media: "(prefers-color-scheme: dark)", color: "#000000" },
  ],
};

// Reading the request headers makes every page render per request, so each response carries its own CSP nonce
// (src/middleware.ts). next-themes needs it for its inline theme script.
export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    <html lang="en" suppressHydrationWarning className={`${funnel.variable} ${geistMono.variable} ${unbounded.variable}`}>
      <body className="min-h-dvh font-sans">
        <Suspense fallback={null}>
          <RouteProgress />
        </Suspense>
        <Providers nonce={nonce}>{children}</Providers>
        <WakingBanner />
      </body>
    </html>
  );
}
