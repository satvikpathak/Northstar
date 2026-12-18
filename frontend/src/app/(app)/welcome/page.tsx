"use client";

/** After sign-up: an optional step to bring your own API key. Skipping it is fine: agent actions then replay recorded runs. */

import { useRouter } from "next/navigation";
import { AiKeyForm } from "@/components/ai-key/ai-key-form";
import { PageHeader } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { WELCOME_SKIPPED } from "@/lib/ai-key";
import { homeFor, useAuth } from "@/lib/auth";

export default function WelcomePage() {
  const { user } = useAuth();
  const router = useRouter();
  if (!user) return null;
  const next = () => router.replace(homeFor(user.role));
  return (
    <div className="mx-auto w-full max-w-2xl px-4 py-6 sm:px-6 lg:py-10">
      <PageHeader
        title="Connect your AI model (optional)"
        description="Northstar's agents run on your own Claude, OpenAI or Gemini key, so you pay your provider directly and nobody else's key is used."
      />
      <Card className="mt-6">
        <CardContent className="pt-6">
          <AiKeyForm onSaved={next} />
        </CardContent>
      </Card>
      <div className="mt-6 flex flex-col items-start gap-2 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm text-muted-foreground">
          No key? Explore everything anyway: agent actions show recorded real runs, and the trained models, search and ranking run live. You can add a
          key later in Settings.
        </p>
        <Button
          variant="outline"
          onClick={() => {
            localStorage.setItem(WELCOME_SKIPPED, "1");
            next();
          }}
          className="shrink-0"
        >
          Skip for now
        </Button>
      </div>
    </div>
  );
}
