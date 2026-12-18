"use client";

/** The bar on every signed-in page of a demo session: what this is, a switch between the student and faculty
 *  views, sign-up, and a way out. */

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Eye, LogOut } from "lucide-react";
import { Button } from "@/components/ui/button";
import { homeFor, useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { toast } from "sonner";

const VIEWS = [
  { role: "student", label: "Student view" },
  { role: "faculty", label: "Faculty view" },
] as const;

export function DemoBar() {
  const { user, startDemo, logout } = useAuth();
  const router = useRouter();
  const [switching, setSwitching] = React.useState<string | null>(null);
  if (!user?.demo) return null;
  return (
    <div role="region" aria-label="Read-only demo" className="border-b border-primary/20 bg-primary/10">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2 text-sm sm:px-6">
        <p className="min-w-0 basis-full sm:basis-auto sm:flex-1">
          <Eye className="mr-1.5 inline size-4 align-[-3px]" aria-hidden />
          <span className="font-medium">You&apos;re viewing a read-only demo</span>
          <span className="text-muted-foreground"> · </span>
          <span className="hidden text-muted-foreground md:inline">agent buttons replay real recorded runs · </span>
          <Link
            href="/register"
            className="font-medium underline underline-offset-4"
            onClick={(e) => {
              e.preventDefault();
              logout("/register");
            }}
          >
            Sign up free
          </Link>
        </p>
        <div role="group" aria-label="Demo view" className="flex rounded-full border border-foreground/15 p-0.5">
          {VIEWS.map((v) => {
            const current = user.role === v.role;
            return (
              <button
                key={v.role}
                type="button"
                aria-pressed={current}
                disabled={current || switching !== null}
                onClick={async () => {
                  setSwitching(v.role);
                  try {
                    const next = await startDemo(v.role);
                    router.push(homeFor(next.role));
                  } catch (err) {
                    toast.error(err instanceof Error ? err.message : "Could not switch the view. Try again.");
                  } finally {
                    setSwitching(null);
                  }
                }}
                className={cn(
                  "min-h-8 rounded-full px-3 text-xs font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  current ? "bg-foreground text-background" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {switching === v.role ? "Switching…" : v.label}
              </button>
            );
          })}
        </div>
        <Button size="xs" variant="ghost" onClick={() => logout("/")}>
          <LogOut /> Exit demo
        </Button>
      </div>
    </div>
  );
}
