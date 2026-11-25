import { useSyncExternalStore } from "react";

/**
 * Toast mínimo local (sem dependência): fila em módulo, auto-dismiss e
 * região `aria-live="polite"`. Montar `<Toaster />` uma única vez na árvore.
 */

interface Aviso {
  id: number;
  msg: string;
}

let avisos: Aviso[] = [];
let seq = 0;
const ouvintes = new Set<() => void>();

function notificar() {
  for (const f of ouvintes) f();
}

function inscrever(f: () => void) {
  ouvintes.add(f);
  return () => {
    ouvintes.delete(f);
  };
}

export function toast(msg: string) {
  const id = ++seq;
  avisos = [...avisos, { id, msg }];
  notificar();
  window.setTimeout(() => {
    avisos = avisos.filter((a) => a.id !== id);
    notificar();
  }, 3200);
}

export function Toaster() {
  const itens = useSyncExternalStore(inscrever, () => avisos, () => avisos);
  return (
    <div
      aria-live="polite"
      aria-atomic="false"
      className="pointer-events-none fixed bottom-14 left-1/2 z-60 flex w-full max-w-sm -translate-x-1/2 flex-col items-center gap-1.5 px-3"
    >
      {itens.map((a) => (
        <div
          key={a.id}
          className="rounded-md border border-chrome-3 bg-chrome px-3 py-1.5 text-xs text-chrome-ink shadow-lg"
        >
          {a.msg}
        </div>
      ))}
    </div>
  );
}
