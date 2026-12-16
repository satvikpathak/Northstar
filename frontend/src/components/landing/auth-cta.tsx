"use client";

/** Landing buttons: log in / get started when anonymous, open dashboard when signed in. */

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { homeFor, useAuth } from "@/lib/auth";

/** Header buttons: "Log in / Get started" when anonymous, "Open dashboard" when signed in. */
export function HeaderCta() {
  const { status, user } = useAuth();
  if (status === "authenticated" && user) {
    return (
      <Button size="sm" asChild>
        <Link prefetch={false} href={homeFor(user.role)}>
          Open dashboard <ArrowRight />
        </Link>
      </Button>
    );
  }
  return (
    <div className="flex items-center gap-1.5">
      <Button size="sm" variant="ghost" asChild>
        <Link prefetch={false} href="/login">Log in</Link>
      </Button>
      <Button size="sm" asChild className="hidden sm:inline-flex">
        <Link prefetch={false} href="/register">Get started</Link>
      </Button>
    </div>
  );
}

export function HeroCta() {
  const { status, user } = useAuth();
  const authed = status === "authenticated" && user;
  return (
    <div className="flex flex-col items-center gap-3 sm:flex-row sm:justify-center">
      <Button size="lg" asChild className="w-full sm:w-auto">
        <Link prefetch={false} href={authed ? homeFor(user.role) : "/login"}>
          {authed ? "Open dashboard" : "Log in to the demo"} <ArrowRight />
        </Link>
      </Button>
      {!authed && (
        <Button size="lg" variant="outline" asChild className="w-full sm:w-auto">
          <Link prefetch={false} href="/register">Create an account</Link>
        </Button>
      )}
    </div>
  );
}
