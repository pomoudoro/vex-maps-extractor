import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return (
    <input
      className={cn(
        "h-8 w-full rounded-md border border-line bg-surface px-2.5 text-[13px] text-ink",
        "placeholder:text-ink-3",
        "focus:outline-none focus:border-accent focus:ring-1 focus:ring-accent/40",
        "disabled:cursor-not-allowed disabled:opacity-50",
        className,
      )}
      {...props}
    />
  );
}

/** Input sobre o chrome escuro (barra superior). */
export function InputChrome({ className, ...props }: ComponentProps<"input">) {
  return (
    <input
      className={cn(
        "h-7.5 w-full rounded-md border border-chrome-3/70 bg-chrome-2 px-2.5 text-[13px] text-chrome-ink",
        "placeholder:text-chrome-muted",
        "focus:outline-none focus:border-accent focus:ring-1 focus:ring-accent/60",
        className,
      )}
      {...props}
    />
  );
}
