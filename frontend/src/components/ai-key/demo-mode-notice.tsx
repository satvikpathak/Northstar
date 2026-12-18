"use client";

/** A slim bar on signed-in pages while no API key is saved: agent actions replay recorded runs. */

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { X } from "lucide-react";
import { keyUsable, useAiKey } from "@/lib/ai-key";
import { useAuth } from "@/lib/auth";
import { safeStorage } from "@/lib/safe-storage";

const DISMISSED = "northstar.demo-notice.dismissed";

export function DemoModeNotice() {
  const { status: auth, user } = useAuth();
  const pathname = usePathname();
  const key = useAiKey(auth === "authenticated" && !user?.demo);
  const [dismissed, setDismissed] = React.useState(true);
  React.useEffect(() => setDismissed(safeStorage.get("session", DISMISSED) === "1"), []);

  if (user?.demo) return null; // the read-only demo has its own bar
  if (dismissed || !key.data || keyUsable(key.data) || pathname.startsWith("/settings") || pathname.startsWith("/welcome")) return null;
  const unreadable = Boolean(key.data.key); // a key is saved but the server can no longer decrypt it
  return (
    <div className="border-b bg-muted/40">
      <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-2 text-xs text-muted-foreground sm:px-6">
        <p className="flex-1">
          <span className="font-medium text-foreground">{unreadable ? "Your AI key needs saving again." : "No AI key yet."}</span>{" "}
          {unreadable ? "Your saved API key can no longer be used, so agent actions replay recorded real runs." : "Agent actions replay recorded real runs."} The
          trained models, search and ranking run live.{" "}
          <Link href="/settings#ai-key" className="font-medium text-foreground underline underline-offset-2">
            {unreadable ? "Save your key again" : "Add your Claude, OpenAI or Gemini key"}
          </Link>{" "}
          to run the agents on your own project.
        </p>
        <button
          type="button"
          aria-label="Hide this notice"
          className="rounded p-1 hover:bg-accent"
          onClick={() => {
            safeStorage.set("session", DISMISSED, "1");
            setDismissed(true);
          }}
        >
          <X className="size-3.5" />
        </button>
      </div>
    </div>
  );
}
