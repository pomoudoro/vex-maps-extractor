import * as SelectPrimitive from "@radix-ui/react-select";
import { ChevronDown, Check, ChevronsUpDown } from "lucide-react";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export const Select = SelectPrimitive.Root;
export const SelectValue = SelectPrimitive.Value;

export function SelectTrigger({
  className,
  compact = false,
  children,
  ...props
}: ComponentProps<typeof SelectPrimitive.Trigger> & { compact?: boolean }) {
  return (
    <SelectPrimitive.Trigger
      className={cn(
        "flex items-center justify-between gap-1.5 rounded-md border bg-surface text-[13px] font-medium text-ink transition-colors",
        "border-line hover:bg-subtle",
        "focus:outline-none focus:border-accent focus:ring-1 focus:ring-accent/40",
        "disabled:opacity-50 disabled:cursor-not-allowed",
        compact ? "h-7 px-2" : "h-8 px-2.5",
        "data-[placeholder]:text-ink-2",
        className,
      )}
      {...props}
    >
      {children}
      <ChevronsUpDown className="size-3.5 shrink-0 text-ink-3" />
    </SelectPrimitive.Trigger>
  );
}

export function SelectContent({
  className,
  children,
  ...props
}: ComponentProps<typeof SelectPrimitive.Content>) {
  return (
    <SelectPrimitive.Portal>
      <SelectPrimitive.Content
        position="popper"
        sideOffset={4}
        className={cn(
          "z-50 max-h-(--radix-select-content-available-height) min-w-36 overflow-y-auto rounded-lg border border-line bg-surface p-1 shadow-lg shadow-black/8",
          "outline-none",
          className,
        )}
        {...props}
      >
        <SelectPrimitive.Viewport>{children}</SelectPrimitive.Viewport>
      </SelectPrimitive.Content>
    </SelectPrimitive.Portal>
  );
}

export function SelectItem({
  className,
  children,
  ...props
}: ComponentProps<typeof SelectPrimitive.Item>) {
  return (
    <SelectPrimitive.Item
      className={cn(
        "relative flex cursor-pointer items-center rounded-md py-1.5 pr-7 pl-2.5 text-[13px] text-ink outline-none select-none",
        "data-[highlighted]:bg-accent-soft data-[highlighted]:text-accent",
        "data-[state=checked]:font-semibold",
        className,
      )}
      {...props}
    >
      <SelectPrimitive.ItemText>{children}</SelectPrimitive.ItemText>
      <SelectPrimitive.ItemIndicator className="absolute right-2 flex items-center">
        <Check className="size-3.5 text-accent" />
      </SelectPrimitive.ItemIndicator>
    </SelectPrimitive.Item>
  );
}

export function SelectSeparatorArrow() {
  return <ChevronDown className="size-3.5" />;
}
