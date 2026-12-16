import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import { Suspense } from "react";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import { Providers } from "@/components/providers";
import { RouteProgress } from "@/components/route-progress";
import { WakingBanner } from "@/components/waking-banner";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "ProjectPilot", template: "%s · ProjectPilot" },
  description:
    "An autonomous multi-agent mentor that helps student teams scope, plan, research and review their final-year projects.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#fcfcfd" },
    { media: "(prefers-color-scheme: dark)", color: "#141418" },
  ],
};

// Reading the request headers makes every page render per request, so each response carries its own CSP nonce
// (src/middleware.ts). next-themes needs it for its inline theme script.
export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    <html lang="en" suppressHydrationWarning className={`${GeistSans.variable} ${GeistMono.variable}`}>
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
