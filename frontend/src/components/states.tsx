/** Shared page states and headings: EmptyState, ErrorState, PageHeader and SectionTitle. */

import * as React from "react";
import { AlertTriangle, RotateCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  className,
}: {
  icon?: React.ComponentType<{ className?: string }>;
  title: string;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "relative isolate flex flex-col items-center justify-center overflow-hidden rounded-xl border border-dashed px-6 py-12 text-center",
        // A faint grid that fades out from the middle: the landing's paper texture, quieter.
        "before:absolute before:inset-0 before:-z-10 before:bg-grid before:[mask-image:radial-gradient(ellipse_at_center,#000_10%,transparent_70%)]",
        className,
      )}
    >
      {Icon && (
        <div className="motion-enter mb-4 grid size-11 place-items-center rounded-xl border bg-card shadow-[0_1px_0_rgb(0_0_0/0.04),0_8px_20px_-12px_rgb(0_0_0/0.25)]">
          <Icon className="size-5 text-muted-foreground" />
        </div>
      )}
      <p className="motion-enter text-sm font-medium" style={{ "--i": 1 } as React.CSSProperties}>
        {title}
      </p>
      {description && (
        <p className="motion-enter mt-1.5 max-w-sm text-[13px] leading-relaxed text-pretty text-muted-foreground" style={{ "--i": 2 } as React.CSSProperties}>
          {description}
        </p>
      )}
      {action && (
        <div className="motion-enter mt-5" style={{ "--i": 3 } as React.CSSProperties}>
          {action}
        </div>
      )}
    </div>
  );
}

export function ErrorState({
  error,
  onRetry,
  className,
  title = "Something went wrong",
}: {
  error?: unknown;
  onRetry?: () => void;
  className?: string;
  title?: string;
}) {
  const message = error instanceof Error ? error.message : typeof error === "string" ? error : undefined;
  return (
    <div
      role="alert"
      className={cn(
        "flex flex-col items-center justify-center rounded-xl border border-destructive/30 bg-destructive/5 px-6 py-10 text-center",
        className,
      )}
    >
      <span className="mb-3 grid size-10 place-items-center rounded-full bg-destructive/10">
        <AlertTriangle className="size-5 text-destructive" />
      </span>
      <p className="text-sm font-medium">{title}</p>
      {message && <p className="mt-1 max-w-md text-[13px] text-muted-foreground">{message}</p>}
      {onRetry && (
        <Button variant="outline" size="sm" className="mt-4" onClick={onRetry}>
          <RotateCw /> Try again
        </Button>
      )}
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
  className,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between", className)}>
      <div className="min-w-0">
        <h1 className="motion-enter font-display-tight text-[clamp(2.1rem,4.4vw,3.4rem)] text-balance [line-height:0.9]">{title}</h1>
        {description && (
          <p className="motion-enter mt-3 max-w-2xl text-sm text-pretty text-muted-foreground" style={{ "--i": 1 } as React.CSSProperties}>
            {description}
          </p>
        )}
      </div>
      {actions && (
        <div className="motion-enter flex flex-wrap items-center gap-2" style={{ "--i": 2 } as React.CSSProperties}>
          {actions}
        </div>
      )}
    </div>
  );
}

export function SectionTitle({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="mb-3 flex items-center justify-between gap-2">
      <h2 className="text-[11px] font-medium tracking-[0.02em] text-muted-foreground">{children}</h2>
      {action}
    </div>
  );
}
