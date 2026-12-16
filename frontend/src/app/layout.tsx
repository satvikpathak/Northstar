import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { GeistMono } from "geist/font/mono";
import { Providers } from "@/components/providers";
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

const figtree = localFont({
  src: "../fonts/figtree-900-latin.woff2",
  weight: "900",
  style: "normal",
  display: "swap",
  variable: "--font-figtree",
  preload: true,
});

export const metadata: Metadata = {
  title: { default: "Northstar - autonomous project mentor", template: "%s · Northstar" },
  description:
    "An autonomous multi-agent mentor that helps student teams scope, plan, research and review their final-year projects.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#efefef" },
    { media: "(prefers-color-scheme: dark)", color: "#000000" },
  ],
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning className={`${funnel.variable} ${GeistMono.variable} ${figtree.variable}`}>
      <body className="min-h-dvh font-sans">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
