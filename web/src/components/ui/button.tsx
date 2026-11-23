import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

/** Botões: denso (h-7/8), um acento, ghost para controles secundários. */
const buttonVariants = cva(
  "inline-flex items-center justify-center gap-1.5 rounded-md text-[13px] font-medium whitespace-nowrap transition-colors select-none disabled:pointer-events-none disabled:opacity-45 [&_svg]:size-3.5 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "bg-accent text-white hover:bg-accent-hover",
        secondary: "bg-accent-soft text-accent hover:bg-accent-line/50",
        outline: "border border-line bg-surface text-ink-2 hover:bg-subtle hover:text-ink",
        ghost: "text-ink-2 hover:bg-subtle hover:text-ink",
        danger: "bg-danger text-white hover:bg-danger/85",
        chrome: "bg-chrome-2 text-chrome-ink hover:bg-chrome-3 border border-chrome-3/60",
      },
      size: {
        xs: "h-6 px-2 text-xs [&_svg]:size-3",
        sm: "h-7 px-2.5",
        md: "h-8 px-3",
        icon: "h-8 w-8 p-0",
        iconSm: "h-7 w-7 p-0",
      },
    },
    defaultVariants: { variant: "default", size: "sm" },
  },
);

export interface ButtonProps
  extends ComponentProps<"button">,
    VariantProps<typeof buttonVariants> {}

export function Button({ className, variant, size, type = "button", ...props }: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  );
}

export { buttonVariants };
