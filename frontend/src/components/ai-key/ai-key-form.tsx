"use client";

/**
 * Bring your own key: pick Anthropic, OpenAI or Gemini, follow the steps to get a key, pick a model and save.
 * The server checks the key with a one-token call, stores it encrypted and never sends it back: after saving only
 * the provider, the model and the last 4 characters are shown. Used on /welcome (skippable) and in Settings.
 */

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, KeyRound, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { aiKeyQk, keyFormActions, priceText, useAiKey, useAiProviders } from "@/lib/ai-key";
import { api } from "@/lib/api";
import { useReadOnly } from "@/lib/read-only";
import { cn } from "@/lib/utils";
import type { AiKeyStatus, AiProvider } from "@/lib/types";

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : "Something went wrong. Please try again.";
}

function ModelSelect({ provider, value, onChange, id }: { provider: AiProvider; value: string; onChange: (v: string) => void; id: string }) {
  return (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger id={id} aria-label="Model">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {provider.models.map((m) => (
          <SelectItem key={m.id} value={m.id}>
            {m.label}
            {m.note ? ` (${m.note.toLowerCase()})` : ""} · {priceText(m.input_per_mtok, m.output_per_mtok)}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function SavedKey({ status, providers, onReplace }: { status: AiKeyStatus; providers: AiProvider[]; onReplace: () => void }) {
  const qc = useQueryClient();
  const key = status.key!;
  const provider = providers.find((p) => p.id === key.provider);
  const setModel = useMutation({
    mutationFn: (model: string) => api.account.setAiModel(model),
    onSuccess: (s) => {
      qc.setQueryData(aiKeyQk, s);
      toast.success("Model changed");
    },
    onError: (err) => toast.error(errorText(err)),
  });
  const remove = useMutation({
    mutationFn: () => api.account.deleteAiKey(),
    onSuccess: () => {
      qc.setQueryData<AiKeyStatus>(aiKeyQk, { ...status, key: null });
      toast.success("Key deleted. Agent actions now show recorded runs.");
    },
    onError: (err) => toast.error(errorText(err)),
  });
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <KeyRound className="size-4 text-success" aria-hidden />
        <span>
          <span className="font-medium">{provider?.name ?? key.provider}</span> key ending in{" "}
          <span className="font-mono">{key.last4 || "····"}</span>. The agents run live on your key.
        </span>
      </div>
      {provider && (
        <Field label="Model" htmlFor="ai-model-saved" hint="Every agent uses this model. You pay your provider directly.">
          <ModelSelect id="ai-model-saved" provider={provider} value={key.model} onChange={(m) => setModel.mutate(m)} />
        </Field>
      )}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" onClick={onReplace}>
          Use another key
        </Button>
        <Button size="sm" variant="ghost" loading={remove.isPending} onClick={() => remove.mutate()}>
          <Trash2 /> Delete key
        </Button>
      </div>
    </div>
  );
}

export function AiKeyForm({ onSaved }: { onSaved?: () => void }) {
  const readOnly = useReadOnly();
  const qc = useQueryClient();
  const status = useAiKey();
  const providers = useAiProviders();
  const [replacing, setReplacing] = React.useState(false);
  const [providerId, setProviderId] = React.useState<AiProvider["id"]>("anthropic");
  const [model, setModel] = React.useState<string>("");
  const [apiKey, setApiKey] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);

  const list = providers.data ?? [];
  const provider = list.find((p) => p.id === providerId) ?? list[0];
  const chosenModel = provider && provider.models.some((m) => m.id === model) ? model : (provider?.default_model ?? "");

  const save = useMutation({
    mutationFn: () => api.account.saveAiKey({ provider: provider!.id, api_key: apiKey.trim(), model: chosenModel }),
    onSuccess: (s) => {
      setApiKey(""); // never kept in the page after saving
      setError(null);
      setReplacing(false);
      qc.setQueryData(aiKeyQk, s);
      toast.success("Key checked and saved");
      onSaved?.();
    },
    onError: (err) => setError(errorText(err)),
  });
  const removeUnreadable = useMutation({
    mutationFn: () => api.account.deleteAiKey(),
    onSuccess: () => {
      qc.setQueryData<AiKeyStatus>(aiKeyQk, (s) => (s ? { ...s, key: null } : s));
      toast.success("Key deleted. Agent actions show recorded runs until you save a new one.");
    },
    onError: (err) => toast.error(errorText(err)),
  });

  if (readOnly)
    return (
      <p className="text-sm text-muted-foreground">
        In the demo the agents replay real recorded runs, so there is no key to add. Sign up free to run them live on your own Claude, OpenAI or
        Gemini key.
      </p>
    );
  if (status.isLoading || providers.isLoading) return <Skeleton className="h-40 w-full" />;
  if (status.isError || providers.isError || !provider) return <p className="text-sm text-destructive">Could not load the key settings. Please reload the page.</p>;
  if (status.data?.key?.usable && !replacing) return <SavedKey status={status.data} providers={list} onReplace={() => setReplacing(true)} />;

  const storageOff = status.data?.storage_configured === false;
  const unreadable = status.data?.key && !status.data.key.usable ? status.data.key : null;
  const actions = keyFormActions(status.data, replacing);
  return (
    <form
      className="grid gap-5"
      onSubmit={(e) => {
        e.preventDefault();
        if (save.isPending || removeUnreadable.isPending) return; // never a save and a delete at once
        if (!apiKey.trim()) return setError("Paste your API key first.");
        save.mutate();
      }}
    >
      {unreadable && !storageOff && (
        <p role="alert" className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
          Your saved {list.find((p) => p.id === unreadable.provider)?.name ?? unreadable.provider} key ending in{" "}
          <span className="font-mono">{unreadable.last4 || "····"}</span> can no longer be read by the server, so agent actions replay recorded
          runs. Paste the key again to keep using it.
        </p>
      )}
      <div role="radiogroup" aria-label="Provider" className="grid gap-1 rounded-xl border bg-muted/50 p-1 sm:grid-cols-3">
        {list.map((p) => (
          <button
            key={p.id}
            type="button"
            role="radio"
            aria-checked={p.id === provider.id}
            onClick={() => {
              setProviderId(p.id);
              setModel("");
              setError(null);
            }}
            className={cn(
              "flex items-center gap-2.5 rounded-lg px-3 py-2 text-left text-sm transition-[background-color,box-shadow,color] duration-200 outline-none focus-visible:ring-2 focus-visible:ring-ring",
              p.id === provider.id ? "bg-card font-medium text-foreground shadow-sm ring-1 ring-foreground/10" : "text-muted-foreground hover:bg-card/60 hover:text-foreground",
            )}
          >
            {/* A radio dot: the choice reads as a choice, not as a text field. */}
            <span
              aria-hidden
              className={cn("grid size-3.5 shrink-0 place-items-center rounded-full border transition-colors", p.id === provider.id ? "border-foreground" : "border-foreground/30")}
            >
              <span className={cn("size-1.5 rounded-full bg-foreground transition-transform duration-200", p.id === provider.id ? "scale-100" : "scale-0")} />
            </span>
            {p.name}
          </button>
        ))}
      </div>

      <div className="rounded-lg border bg-muted/30 p-4">
        <p className="text-sm font-medium">Get a {provider.name} key</p>
        <ol className="mt-2 list-decimal space-y-1 pl-5 text-[13px] text-muted-foreground">
          {provider.steps.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ol>
        <a href={provider.key_url} target="_blank" rel="noreferrer" className="mt-3 inline-flex items-center gap-1 text-[13px] underline underline-offset-4">
          Open the {provider.name} key page <ExternalLink className="size-3" />
        </a>
      </div>

      <Field label="Model" htmlFor="ai-model">
        <ModelSelect id="ai-model" provider={provider} value={chosenModel} onChange={setModel} />
      </Field>

      <Field
        label="API key"
        htmlFor="ai-key-input"
        error={error}
        hint={`Checked with a one-token call to ${provider.name} (a few tokens on your key), then stored encrypted. It is never shown again: only its last 4 characters.`}
      >
        <Input
          id="ai-key-input"
          type="password"
          autoComplete="off"
          spellCheck={false}
          placeholder={provider.key_hint}
          value={apiKey}
          onChange={(e) => setApiKey(e.target.value)}
          disabled={storageOff}
        />
      </Field>
      {provider.degraded.length > 0 && <p className="text-xs text-muted-foreground">{provider.degraded.join(" ")}</p>}
      {storageOff && <p className="text-xs text-warning">Saving keys is turned off on this server, so the agents show recorded runs.</p>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={save.isPending} disabled={storageOff || removeUnreadable.isPending}>
          Check and save key
        </Button>
        {actions.cancel && (
          <Button type="button" variant="ghost" onClick={() => setReplacing(false)}>
            Cancel
          </Button>
        )}
        {actions.remove && (
          <Button type="button" variant="ghost" loading={removeUnreadable.isPending} disabled={save.isPending} onClick={() => removeUnreadable.mutate()}>
            <Trash2 /> Delete saved key
          </Button>
        )}
      </div>
    </form>
  );
}
