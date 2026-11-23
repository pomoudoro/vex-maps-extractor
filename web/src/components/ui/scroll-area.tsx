import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export function ScrollArea({
  className,
  viewportClassName,
  children,
  ...props
}: ComponentProps<"div"> & { viewportClassName?: string }) {
  // Scroll nativo estilizado globalmente — evita wrapper Radix extra em painéis 100%dh.
  return (
    <div className={cn("overflow-y-auto", className)} {...props}>
      <div className={cn("min-h-full", viewportClassName)}>{children}</div>
    </div>
  );
}
