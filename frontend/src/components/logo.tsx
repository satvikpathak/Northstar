/** The wordmark and the Logo link used in the top bar and on the auth pages. */

import Link from "next/link";
import { cn } from "@/lib/utils";

/** The stacked "north / star" wordmark in the wordmark face (--font-wordmark), as in the landing page's top-left logo. */
export function Wordmark({ className }: { className?: string }) {
  return (
    <span aria-hidden className={cn("block font-wordmark text-[15px] whitespace-nowrap", className)}>
      <span className="block">north</span>
      <span className="block">star</span>
    </span>
  );
}

export function Logo({ href = "/", className }: { href?: string; className?: string }) {
  return (
    <Link prefetch={false}
      href={href}
      aria-label="Northstar"
      className={cn("touch-target flex items-center rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background", className)}
    >
      <Wordmark />
    </Link>
  );
}
