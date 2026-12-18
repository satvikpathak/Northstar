"use client";

/** After sign-up: an optional step to bring your own API key. Skipping it is fine: agent actions then replay recorded runs. */

import type * as React from "react";
import { useRouter } from "next/navigation";
import { KeyRound, ShieldCheck, Sparkles } from "lucide-react";
import { AiKeyForm } from "@/components/ai-key/ai-key-form";
import { PageHeader } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { WELCOME_SKIPPED } from "@/lib/ai-key";
import { homeFor, useAuth } from "@/lib/auth";
import { safeStorage } from "@/lib/safe-storage";

export default function WelcomePage() {
  const { user } = useAuth();
  const router = useRouter();
  if (!user) return null;
  const next = () => router.replace(homeFor(user.role));
  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-6 sm:px-6 lg:py-10">
      <PageHeader
        title="Add your AI key (optional)"
        description="You can skip this. Northstar works without a key; a key only lets the agents write new answers for your own project."
      />
      {/* Three short answers in a hairline row (stacked on phones), numbered like the landing's sections. */}
      <ul className="mt-8 grid border-t sm:grid-cols-3 sm:divide-x max-sm:divide-y">
        {[
          {
            Icon: Sparkles,
            title: "What it is for",
            body: "The agents (scope refiner, dataset scout, planner, reviewer and mentor) use an AI model to write their answers. Without a key they replay real recorded runs.",
          },
          {
            Icon: KeyRound,
            title: "Which providers",
            body: "Anthropic (Claude), OpenAI or Google Gemini. The steps and a link to get a key are below.",
          },
          {
            Icon: ShieldCheck,
            title: "Safe",
            body: "We check it with one tiny call, store it encrypted and only ever show its last 4 characters. Your runs use only your key, and you pay your provider directly. Delete it any time in Settings.",
          },
        ].map(({ Icon, title, body }, i) => (
          <li key={title} className="motion-enter py-5 sm:px-5 sm:first:pl-0 sm:last:pr-0" style={{ "--i": i } as React.CSSProperties}>
            <p className="flex items-center justify-between font-mono text-[11px] text-muted-foreground tabular-nums">
              0{i + 1}
              <Icon className="size-3.5" aria-hidden />
            </p>
            <p className="mt-3 text-[15px] font-semibold tracking-tight">{title}</p>
            <p className="mt-1.5 text-[13px] leading-relaxed text-pretty text-muted-foreground">{body}</p>
          </li>
        ))}
      </ul>
      <Card className="mt-6">
        <CardContent className="pt-6">
          <AiKeyForm onSaved={next} />
        </CardContent>
      </Card>
      <div className="mt-6 flex flex-col items-start gap-2 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm text-muted-foreground">
          No key? Skip and create your first project: agent buttons show real recorded runs, and the trained models, search and ranking run live. You
          can add a key later in Settings.
        </p>
        <Button
          variant="outline"
          onClick={() => {
            safeStorage.set("local", WELCOME_SKIPPED, "1");
            next();
          }}
          className="shrink-0"
        >
          Skip, create my first project
        </Button>
      </div>
    </div>
  );
}
