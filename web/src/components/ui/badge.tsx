import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-md font-medium whitespace-nowrap",
  {
    variants: {
      tone: {
        subtle: "bg-subtle text-ink-2",
        outline: "border border-line text-ink-2 bg-surface",
        accent: "bg-accent-soft text-accent",
        warn: "bg-warn-soft text-warn border border-warn-line",
        danger: "bg-danger-soft text-danger",
        dark: "bg-chrome-2 text-chrome-muted",
      },
      size: {
        sm: "h-5 px-1.5 text-xs",
        md: "h-6 px-2 text-[12px]",
      },
    },
    defaultVariants: { tone: "subtle", size: "sm" },
  },
);

export interface BadgeProps
  extends ComponentProps<"span">,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, tone, size, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone, size }), className)} {...props} />;
}
