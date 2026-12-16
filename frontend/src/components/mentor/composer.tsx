"use client";

/** Mentor chat input: an auto-growing textarea that sends a message, or stops the reply while streaming. */

import * as React from "react";
import { ArrowUp, Square } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function Composer({
  onSend,
  onStop,
  streaming,
  disabled,
}: {
  onSend: (text: string) => void;
  onStop: () => void;
  streaming: boolean;
  disabled?: boolean;
}) {
  const [value, setValue] = React.useState("");
  const ref = React.useRef<HTMLTextAreaElement>(null);

  React.useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [value]);

  function send() {
    const text = value.trim();
    if (!text || streaming || disabled) return;
    onSend(text);
    setValue("");
  }

  return (
    <div className="rounded-xl border bg-card shadow-sm transition-[border-color,box-shadow] focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/20">
      <label htmlFor="mentor-input" className="sr-only">
        Message the mentor
      </label>
      <textarea
        id="mentor-input"
        ref={ref}
        rows={1}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            send();
          }
        }}
        placeholder="Ask the mentor anything about your project…"
        className="block max-h-[200px] w-full resize-none bg-transparent px-4 pt-3 pb-1 text-sm outline-none placeholder:text-muted-foreground/70"
      />
      <div className="flex items-center justify-between gap-2 px-3 pb-2.5">
        <p className="hidden text-[11px] text-muted-foreground sm:block">
          <kbd className="font-sans">Enter</kbd> to send · <kbd className="font-sans">Shift+Enter</kbd> for a new line
        </p>
        {streaming ? (
          <Button size="icon-sm" variant="outline" onClick={onStop} aria-label="Stop generating" className="ml-auto">
            <Square className="size-3 fill-current" />
          </Button>
        ) : (
          <Button size="icon-sm" onClick={send} disabled={!value.trim() || disabled} aria-label="Send message" className={cn("ml-auto rounded-lg")}>
            <ArrowUp />
          </Button>
        )}
      </div>
    </div>
  );
}
