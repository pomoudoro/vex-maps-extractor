import { cn } from "@/lib/utils";

export function Label({ className, children }: { className?: string; children: React.ReactNode }) {
  return <span className={cn("text-[12.5px] font-medium text-ink-2 block mb-1", className)}>{children}</span>;
}
