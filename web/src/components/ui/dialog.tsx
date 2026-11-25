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

/**
 * Diálogo central curto (formulários e logs). Radix cuida de Esc, foco
 * preso no conteúdo e devolução do foco ao elemento que abriu.
 */
export function DialogCenter({
  className,
  title,
  description,
  children,
  ...props
}: ComponentProps<typeof DialogPrimitive.Content> & {
  title: string;
  description?: string;
}) {
  return (
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/35 sheet-overlay" />
      <DialogPrimitive.Content
        className={cn(
          "fixed top-1/2 left-1/2 z-50 flex max-h-[calc(100vh-2rem)] w-[calc(100%-2rem)] max-w-[460px] -translate-x-1/2 -translate-y-1/2 flex-col rounded-lg border border-line bg-surface shadow-2xl outline-none",
          className,
        )}
        {...props}
      >
        <header className="shrink-0 border-b border-line px-4 py-3 pr-10">
          <DialogPrimitive.Title className="text-[14px] font-semibold text-ink">
            {title}
          </DialogPrimitive.Title>
          {description && (
            <DialogPrimitive.Description className="mt-1 text-[12.5px] leading-relaxed text-ink-2">
              {description}
            </DialogPrimitive.Description>
          )}
        </header>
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
