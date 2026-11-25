import type { MouseEvent } from "react";
import { Facebook, Globe, Instagram, Linkedin, Mail, MessageCircle } from "lucide-react";
import type { Place } from "@/api/types";
import { Tip } from "@/components/ui/tooltip";
import { toast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";

/**
 * Badges de contato da linha: e-mail (copiar), redes (abrir), WhatsApp e
 * status do site. Cada alvo tem 32px; o slot é fixo na lista para o nome não
 * "pular" quando os badges chegam. Cliques não selecionam a linha.
 */

const CLASSE_BADGE =
  "relative inline-flex size-8 -my-1.5 shrink-0 items-center justify-center rounded-md text-ink-3 transition-colors hover:bg-subtle hover:text-accent";

export type TipoRede = "instagram" | "facebook" | "linkedin";

const HOST_REDE: Record<TipoRede, RegExp> = {
  instagram: /^(?:https?:\/\/)?(?:www\.)?instagram\.com\//i,
  facebook: /^(?:https?:\/\/)?(?:www\.)?facebook\.com\//i,
  linkedin: /^(?:https?:\/\/)?(?:www\.)?linkedin\.com\//i,
};

/** URL canônica da rede: usa `redes[]` (url/handle) e cai no campo plano. */
export function urlDaRede(place: Place, tipo: TipoRede): string | null {
  const rede = place.redes?.find((r) => (r.tipo ?? "").toLowerCase() === tipo);
  const bruto = rede?.url ?? rede?.handle ?? place[tipo];
  if (!bruto) return null;
  const semHost = bruto.trim().replace(HOST_REDE[tipo], "");
  if (/^https?:\/\//i.test(semHost)) return semHost;
  const handle = semHost.replace(/^@/, "").replace(/^\/+/, "").trim();
  if (!handle) return null;
  if (tipo === "instagram") return `https://www.instagram.com/${handle}`;
  if (tipo === "facebook") return `https://www.facebook.com/${handle}`;
  const caminho = /^(in|company|school)\//.test(handle) ? handle : `in/${handle}`;
  return `https://www.linkedin.com/${caminho}`;
}

export function emailDeContato(place: Place): string | null {
  return place.emailPrincipal ?? place.emails?.[0] ?? null;
}

export function urlWhatsapp(place: Place): string | null {
  const digitos = (place.whatsapp ?? "").replace(/\D/g, "");
  return digitos.length >= 10 ? `https://wa.me/${digitos}` : null;
}

function valorRede(place: Place, tipo: TipoRede): string | null {
  const rede = place.redes?.find((r) => (r.tipo ?? "").toLowerCase() === tipo);
  return rede?.handle ?? rede?.url ?? place[tipo] ?? null;
}

function badgeSite(place: Place): { cor: string; rotulo: string; url: string | null } | null {
  const url = place.siteFinal ?? place.site;
  if (place.siteStatus !== null) {
    if (place.siteStatus >= 200 && place.siteStatus < 400) {
      return { cor: "bg-ok", rotulo: `Site ativo (HTTP ${place.siteStatus})`, url };
    }
    if (place.siteStatus >= 400) {
      return { cor: "bg-danger", rotulo: `Site parado (HTTP ${place.siteStatus})`, url };
    }
    return null;
  }
  if (place.erroContato) return { cor: "bg-warn", rotulo: "Site sem resposta", url };
  return null;
}

/** `ContactBadges` só mostra o Globe de site quando há status/erro para exibir. */
export function temBadgeDeSite(place: Place): boolean {
  return badgeSite(place) !== null;
}

export function ContactBadges({
  place,
  onCopiar,
}: {
  place: Place;
  onCopiar?: (texto: string, rotulo: string) => void;
}) {
  const email = emailDeContato(place);
  const whatsapp = urlWhatsapp(place);
  const site = badgeSite(place);
  const instagram = urlDaRede(place, "instagram");
  const facebook = urlDaRede(place, "facebook");
  const linkedin = urlDaRede(place, "linkedin");

  if (!email && !whatsapp && !site && !instagram && !facebook && !linkedin) return null;

  const copiarEmail = async (e: MouseEvent<HTMLButtonElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (!email) return;
    try {
      await navigator.clipboard.writeText(email);
      if (onCopiar) onCopiar(email, "E-mail");
      else toast(`E-mail copiado: ${email}`);
    } catch {
      toast("Não foi possível copiar o e-mail");
    }
  };

  const parar = (e: MouseEvent<HTMLAnchorElement>) => e.stopPropagation();

  return (
    <span className="flex shrink-0 items-center">
      {email && (
        <Tip label={email}>
          <button
            type="button"
            onClick={copiarEmail}
            aria-label={`Copiar e-mail ${email}`}
            className={CLASSE_BADGE}
          >
            <Mail className="size-4" />
          </button>
        </Tip>
      )}

      {instagram && (
        <Tip label={valorRede(place, "instagram") ?? instagram}>
          <a
            href={instagram}
            target="_blank"
            rel="noopener noreferrer"
            onClick={parar}
            aria-label={`Abrir Instagram — ${valorRede(place, "instagram") ?? instagram}`}
            className={CLASSE_BADGE}
          >
            <Instagram className="size-4" />
          </a>
        </Tip>
      )}

      {facebook && (
        <Tip label={valorRede(place, "facebook") ?? facebook}>
          <a
            href={facebook}
            target="_blank"
            rel="noopener noreferrer"
            onClick={parar}
            aria-label={`Abrir Facebook — ${valorRede(place, "facebook") ?? facebook}`}
            className={CLASSE_BADGE}
          >
            <Facebook className="size-4" />
          </a>
        </Tip>
      )}

      {linkedin && (
        <Tip label={valorRede(place, "linkedin") ?? linkedin}>
          <a
            href={linkedin}
            target="_blank"
            rel="noopener noreferrer"
            onClick={parar}
            aria-label={`Abrir LinkedIn — ${valorRede(place, "linkedin") ?? linkedin}`}
            className={CLASSE_BADGE}
          >
            <Linkedin className="size-4" />
          </a>
        </Tip>
      )}

      {whatsapp && (
        <Tip label={place.whatsapp ?? whatsapp}>
          <a
            href={whatsapp}
            target="_blank"
            rel="noopener noreferrer"
            onClick={parar}
            aria-label={`Abrir WhatsApp — ${place.whatsapp ?? ""}`}
            className={CLASSE_BADGE}
          >
            <MessageCircle className="size-4" />
          </a>
        </Tip>
      )}

      {site &&
        (site.url ? (
          <Tip label={site.rotulo}>
            <a
              href={site.url}
              target="_blank"
              rel="noopener noreferrer"
              onClick={parar}
              aria-label={`${site.rotulo} — abrir site`}
              className={CLASSE_BADGE}
            >
              <Globe className="size-4" />
              <span
                aria-hidden
                className={cn("absolute right-1 bottom-1 size-1.5 rounded-full ring-2 ring-surface", site.cor)}
              />
            </a>
          </Tip>
        ) : (
          <Tip label={site.rotulo}>
            <span role="img" aria-label={site.rotulo} className={cn(CLASSE_BADGE, "cursor-default")}>
              <Globe className="size-4" />
              <span
                aria-hidden
                className={cn("absolute right-1 bottom-1 size-1.5 rounded-full ring-2 ring-surface", site.cor)}
              />
            </span>
          </Tip>
        ))}
    </span>
  );
}
