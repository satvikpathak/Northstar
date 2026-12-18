"use client";

/** After sign-up: an optional step to bring your own API key. Skipping it is fine: agent actions then replay recorded runs. */

import { useRouter } from "next/navigation";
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
    <div className="mx-auto w-full max-w-2xl px-4 py-6 sm:px-6 lg:py-10">
      <PageHeader
        title="Add your AI key (optional)"
        description="You can skip this. Northstar works without a key; a key only lets the agents write new answers for your own project."
      />
      <ul className="mt-4 grid gap-1.5 text-sm text-muted-foreground">
        <li>
          <span className="font-medium text-foreground">What it is for:</span> the agents (scope refiner, dataset scout, planner, reviewer and
          mentor) use an AI model to write their answers. Without a key they replay real recorded runs.
        </li>
        <li>
          <span className="font-medium text-foreground">Which providers:</span> Anthropic (Claude), OpenAI or Google Gemini. The steps and a link
          to get a key are below.
        </li>
        <li>
          <span className="font-medium text-foreground">Safe:</span> we check it with one tiny call, store it encrypted and only ever show its
          last 4 characters. Your runs use only your key, and you pay your provider directly. Delete it any time in Settings.
        </li>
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
