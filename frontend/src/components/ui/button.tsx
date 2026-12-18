import * as React from "react";
import { Slot } from "radix-ui";
import { cva, type VariantProps } from "class-variance-authority";
import { LoaderCircle } from "lucide-react";
import { READ_ONLY_HINT, useReadOnly } from "@/lib/read-only";
import { cn } from "@/lib/utils";

export const buttonVariants = cva(
  "touch-target inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-full text-sm font-medium transition-[color,background-color,border-color,box-shadow,opacity,transform] duration-200 ease-[cubic-bezier(0.16,1,0.3,1)] outline-none active:scale-[0.97] motion-reduce:active:scale-100 motion-reduce:transition-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground shadow-[inset_0_1px_0_rgb(255_255_255/0.12)] hover:bg-primary/85 disabled:bg-foreground/12 disabled:text-foreground/45 disabled:opacity-100 disabled:shadow-none",
        secondary: "bg-secondary text-secondary-foreground hover:bg-secondary/70",
        outline: "border border-foreground/25 bg-transparent hover:border-foreground hover:bg-foreground hover:text-background",
        ghost: "hover:bg-accent hover:text-accent-foreground",
        destructive: "bg-destructive text-destructive-foreground hover:bg-destructive/90",
        success: "bg-success text-white hover:bg-success/90 dark:text-black",
        link: "text-foreground underline decoration-foreground/30 underline-offset-4 hover:decoration-foreground",
      },
      size: {
        default: "h-9 px-4",
        sm: "h-8 px-3 text-[13px]",
        xs: "h-7 gap-1.5 px-2 text-xs",
        lg: "h-10 px-5",
        icon: "size-9",
        "icon-sm": "size-8",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

export interface ButtonProps
  extends React.ComponentProps<"button">,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
  loading?: boolean;
  /** A write the read-only demo refuses: in a demo session the button is disabled and says why. */
  write?: boolean;
}

export function Button({ className, variant, size, asChild, loading, disabled, write, children, ...props }: ButtonProps) {
  const readOnly = useReadOnly();
  if (write && readOnly && !asChild) {
    // A disabled button gets no pointer events, so the hint sits on a wrapper that does.
    return (
      <span title={READ_ONLY_HINT} className="inline-flex cursor-not-allowed">
        <Button className={className} variant={variant} size={size} disabled aria-disabled {...props} aria-description={READ_ONLY_HINT}>
          {children}
        </Button>
      </span>
    );
  }
  const Comp = asChild ? Slot.Root : "button";
  return (
    <Comp
      data-slot="button"
      className={cn(buttonVariants({ variant, size }), className)}
      disabled={asChild ? undefined : disabled || loading}
      {...props}
    >
      {asChild ? (
        children
      ) : (
        <>
          {loading && <LoaderCircle className="animate-spin" aria-hidden />}
          {children}
        </>
      )}
    </Comp>
  );
}
