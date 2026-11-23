import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export const Dialog = DialogPrimitive.Root;
export const DialogTrigger = DialogPrimitive.Trigger;
export const DialogClose = DialogPrimitive.Close;

/**
 * Painel deslizante lateral (detalhes do lugar; filtros em telas pequenas).
 * side="right" por padrão.
 */
export function DialogPanel({
  className,
  side = "right",
  title,
  children,
  ...props
}: ComponentProps<typeof DialogPrimitive.Content> & {
  side?: "left" | "right";
  title: string;
}) {
  return (
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/35 sheet-overlay" />
      <DialogPrimitive.Content
        className={cn(
          "fixed inset-y-0 z-50 flex w-full max-w-[430px] flex-col bg-surface shadow-2xl sheet-panel outline-none",
          side === "right" ? "right-0 border-l border-line" : "left-0 border-r border-line",
          "data-[side=left]:sheet-panel",
          className,
        )}
        aria-label={title}
        {...props}
      >
        {children}
        <DialogPrimitive.Close
          className="absolute top-3 right-3 rounded-md p-1 text-ink-3 hover:bg-subtle hover:text-ink"
          aria-label="Fechar"
        >
          <X className="size-4" />
        </DialogPrimitive.Close>
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  );
}
