import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/** Concatena classes condicionais mesclando utilitários Tailwind conflitantes. */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
