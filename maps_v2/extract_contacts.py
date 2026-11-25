"""Extração determinística de contatos de HTML público.

Não faz requisições, não executa JavaScript e não tenta contornar login,
formulário ou PDF: lê apenas o HTML entregue e registra a fonte de cada
campo encontrado. Nenhum e-mail é inventado — todo candidato passa por
:func:`email_valido` antes de entrar no resultado.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlsplit

from maps_v2.parse import extract_whatsapp, normalize_phone

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

DOMINIOS_LIXO = frozenset(
    {
        "example.com",
        "sentry.io",
        "wixpress.com",
        "domain.com",
        "email.com",
    }
)
SUFIXOS_LIXO = ("example.com", "sentry.io", "wixpress.com")
EXTENSOES_IMAGEM = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")

PROVEDORES_GRATUITOS = frozenset(
    {
        "gmail.com",
        "gmail.com.br",
        "hotmail.com",
        "hotmail.com.br",
        "outlook.com",
        "outlook.com.br",
        "yahoo.com",
        "yahoo.com.br",
        "icloud.com",
        "live.com",
        "aol.com",
        "protonmail.com",
    }
)

_SUFIXOS_DUPLOS = frozenset(
    {
        "com.br",
        "net.br",
        "org.br",
        "gov.br",
        "edu.br",
        "art.br",
        "blog.br",
        "co.uk",
        "com.ar",
        "com.mx",
        "co.pt",
    }
)

_REDES_POR_DOMINIO = {
    "instagram.com": "instagram",
    "facebook.com": "facebook",
    "fb.com": "facebook",
    "linkedin.com": "linkedin",
    "tiktok.com": "tiktok",
    "youtube.com": "youtube",
    "youtu.be": "youtube",
    "twitter.com": "twitter",
    "x.com": "twitter",
    "pinterest.com": "pinterest",
    "threads.net": "threads",
    "threads.com": "threads",
    "linktr.ee": "linktree",
}

_REDES_COMO_SITE = frozenset({"instagram", "facebook", "linkedin", "linktree"})

_SEGMENTOS_BLOQUEADOS = frozenset(
    {
        "sharer",
        "sharer.php",
        "share",
        "share.php",
        "sharearticle",
        "intent",
        "plugins",
        "dialog",
        "login",
        "signin",
        "signup",
        "register",
        "explore",
        "hashtag",
        "search",
        "tr",
    }
)

_PREFIXOS_BLOQUEADOS = (
    "sharer",
    "share",
    "intent",
    "plugins",
    "dialog",
    "login",
    "signin",
    "signup",
    "explore",
    "hashtag",
    "search",
)

_INSTAGRAM_RESERVADOS = frozenset(
    {
        "p",
        "reel",
        "reels",
        "stories",
        "tv",
        "accounts",
        "directory",
        "about",
        "legal",
        "developer",
        "challenge",
        "emails",
        "web",
    }
)

_FACEBOOK_RESERVADOS = frozenset(
    {
        "groups",
        "events",
        "watch",
        "marketplace",
        "gaming",
        "reel",
        "reels",
        "stories",
        "photo",
        "photos",
        "video",
        "videos",
        "permalink.php",
        "story.php",
        "p",
        "help",
        "policies",
        "privacy",
    }
)

_TWITTER_RESERVADOS = frozenset(
    {
        "i",
        "home",
        "intent",
        "share",
        "hashtag",
        "search",
        "login",
        "signup",
        "settings",
        "explore",
        "tos",
        "privacy",
        "messages",
        "notifications",
    }
)

_PINTEREST_RESERVADOS = frozenset({"pin", "search", "ideas", "today", "business", "explore"})

_TAGS_BLOCO = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "figcaption",
        "figure",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    }
)

_SLUG_RE = re.compile(r"[A-Za-z0-9._\-]{1,100}")


@dataclass
class Contato:
    """Contatos extraídos de uma página, com a fonte de cada campo."""

    emails: list[str] = field(default_factory=list)
    email_principal: str | None = None
    telefones: list[str] = field(default_factory=list)
    whatsapp: str | None = None
    redes: list[dict] = field(default_factory=list)
    fontes: list[dict] = field(default_factory=list)
    titulo: str | None = None
    jsonld: list[dict] = field(default_factory=list)


class _Coletor(HTMLParser):
    """Coleta hrefs, títulos, texto visível, JSON-LD e cfemail."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []
        self.cfemail: list[str] = []
        self.scripts: list[str] = []
        self.titulo_partes: list[str] = []
        self.texto_partes: list[str] = []
        self._em_titulo = False
        self._em_script = False
        self._script_ld = False
        self._buffer_script: list[str] = []
        self._ignorar = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        atributos = {nome.lower(): (valor or "") for nome, valor in attrs}
        if "data-cfemail" in atributos:
            self.cfemail.append(atributos["data-cfemail"])
        if tag == "a":
            href = atributos.get("href", "").strip()
            if href:
                self.hrefs.append(href)
                if href.lower().startswith("/cdn-cgi/l/email-protection#"):
                    self.cfemail.append(href.split("#", 1)[1])
        elif tag == "script":
            tipo = atributos.get("type", "").lower()
            self._em_script = True
            self._script_ld = "ld+json" in tipo
            self._buffer_script = []
        elif tag == "title":
            self._em_titulo = True
        elif tag in ("style", "noscript", "template"):
            self._ignorar += 1
        elif tag in _TAGS_BLOCO:
            self.texto_partes.append(" ")

    def handle_startendtag(self, tag: str, attrs) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            if self._script_ld and self._buffer_script:
                self.scripts.append("".join(self._buffer_script))
            self._em_script = False
            self._script_ld = False
            self._buffer_script = []
        elif tag == "title":
            self._em_titulo = False
        elif tag in ("style", "noscript", "template") and self._ignorar > 0:
            self._ignorar -= 1
        elif tag in _TAGS_BLOCO:
            self.texto_partes.append(" ")

    def handle_data(self, data: str) -> None:
        if self._em_script:
            if self._script_ld:
                self._buffer_script.append(data)
            return
        if self._ignorar:
            return
        if self._em_titulo:
            self.titulo_partes.append(data)
            return
        self.texto_partes.append(data)


def decode_cfemail(valor: str) -> str | None:
    """Decodifica o atributo Cloudflare ``data-cfemail``; inválido vira ``None``."""
    if not isinstance(valor, str):
        return None
    texto = valor.strip()
    if texto.startswith("#"):
        texto = texto[1:]
    if not texto:
        return None
    try:
        dados = bytes.fromhex(texto)
    except ValueError:
        return None
    if len(dados) < 2:
        return None
    chave = dados[0]
    email = "".join(chr(byte ^ chave) for byte in dados[1:]).strip()
    if not EMAIL_RE.fullmatch(email):
        return None
    return email


def email_valido(email: str) -> bool:
    """Aplica os filtros de lixo e valida a forma do e-mail."""
    if not isinstance(email, str):
        return False
    valor = email.strip().strip(".,;:")
    if not valor or len(valor) > 254:
        return False
    if not EMAIL_RE.fullmatch(valor):
        return False

    local, _, dominio = valor.rpartition("@")
    if not local or not dominio:
        return False
    dominio = dominio.lower().rstrip(".")
    local_low = local.lower()
    valor_low = valor.lower()

    if "@2x" in valor_low:
        return False
    if valor_low.endswith(EXTENSOES_IMAGEM):
        return False
    if dominio in DOMINIOS_LIXO:
        return False
    if any(dominio == sufixo or dominio.endswith("." + sufixo) for sufixo in SUFIXOS_LIXO):
        return False
    if "noreply" in local_low or "no-reply" in local_low or "seuemail" in local_low:
        return False
    if re.fullmatch(r"[0-9a-f]{16,}", local_low):
        return False
    if local.startswith(".") or local.endswith(".") or ".." in local:
        return False
    if dominio.startswith(".") or dominio.endswith(".") or ".." in dominio:
        return False
    return True


def canonical_social(url: str) -> dict | None:
    """Canonicaliza uma URL de rede social; devolve ``None`` se não for perfil."""
    if not isinstance(url, str):
        return None
    bruto = url.strip()
    if not bruto:
        return None
    if bruto.startswith("//"):
        bruto = "https:" + bruto
    if "://" not in bruto:
        bruto = "https://" + bruto

    try:
        partes = urlsplit(bruto)
    except ValueError:
        return None
    if (partes.scheme or "").lower() not in ("http", "https"):
        return None

    host = (partes.hostname or "").lower().rstrip(".")
    for prefixo in ("www.", "m.", "mobile.", "web."):
        if host.startswith(prefixo):
            host = host[len(prefixo) :]

    tipo = None
    for dominio, nome in _REDES_POR_DOMINIO.items():
        if host == dominio or host.endswith("." + dominio):
            tipo = nome
            break
    if tipo is None:
        return None

    segmentos = [unquote(segmento) for segmento in partes.path.split("/") if segmento]
    if _segmentos_bloqueados(segmentos):
        return None

    if tipo == "instagram":
        if not segmentos:
            return None
        handle = segmentos[0]
        if handle.lower() in _INSTAGRAM_RESERVADOS or not _SLUG_RE.fullmatch(handle):
            return None
        return {
            "tipo": "instagram",
            "url": f"https://www.instagram.com/{handle}",
            "handle": handle,
        }

    if tipo == "facebook":
        if not segmentos:
            return None
        primeiro = segmentos[0].lower()
        if primeiro == "profile.php":
            identificador = (parse_qs(partes.query).get("id") or [None])[0]
            if not identificador or not identificador.isdigit():
                return None
            return {
                "tipo": "facebook",
                "url": f"https://www.facebook.com/profile.php?id={identificador}",
                "handle": identificador,
            }
        if primeiro in _FACEBOOK_RESERVADOS:
            return None
        handle = segmentos[-1] if primeiro == "pages" and len(segmentos) >= 2 else segmentos[0]
        if not _SLUG_RE.fullmatch(handle):
            return None
        return {
            "tipo": "facebook",
            "url": f"https://www.facebook.com/{handle}",
            "handle": handle,
        }

    if tipo == "linkedin":
        if len(segmentos) < 2 or segmentos[0].lower() not in ("company", "in"):
            return None
        caminho = segmentos[0].lower()
        handle = segmentos[1]
        if not _SLUG_RE.fullmatch(handle):
            return None
        return {
            "tipo": "linkedin",
            "url": f"https://www.linkedin.com/{caminho}/{handle}",
            "handle": handle,
        }

    if tipo == "tiktok":
        if not segmentos or not segmentos[0].startswith("@"):
            return None
        handle = segmentos[0][1:]
        if not _SLUG_RE.fullmatch(handle):
            return None
        return {
            "tipo": "tiktok",
            "url": f"https://www.tiktok.com/@{handle}",
            "handle": handle,
        }

    if tipo == "youtube":
        if host == "youtu.be" or not segmentos:
            return None
        if segmentos[0].startswith("@"):
            handle = segmentos[0][1:]
            if not _SLUG_RE.fullmatch(handle):
                return None
            return {
                "tipo": "youtube",
                "url": f"https://www.youtube.com/@{handle}",
                "handle": handle,
            }
        caminho = segmentos[0].lower()
        if caminho in ("channel", "c", "user") and len(segmentos) >= 2:
            handle = segmentos[1]
            if not _SLUG_RE.fullmatch(handle):
                return None
            return {
                "tipo": "youtube",
                "url": f"https://www.youtube.com/{caminho}/{handle}",
                "handle": handle,
            }
        return None

    if tipo == "twitter":
        if not segmentos:
            return None
        handle = segmentos[0]
        if handle.lower() in _TWITTER_RESERVADOS or not _SLUG_RE.fullmatch(handle):
            return None
        return {"tipo": "twitter", "url": f"https://x.com/{handle}", "handle": handle}

    if tipo == "pinterest":
        if not segmentos:
            return None
        handle = segmentos[0]
        if handle.lower() in _PINTEREST_RESERVADOS or not _SLUG_RE.fullmatch(handle):
            return None
        return {
            "tipo": "pinterest",
            "url": f"https://www.pinterest.com/{handle}",
            "handle": handle,
        }

    if tipo == "threads":
        if not segmentos:
            return None
        handle = segmentos[0].lstrip("@")
        if not _SLUG_RE.fullmatch(handle):
            return None
        return {
            "tipo": "threads",
            "url": f"https://www.threads.net/@{handle}",
            "handle": handle,
        }

    if tipo == "linktree":
        if not segmentos:
            return None
        handle = segmentos[0]
        if not _SLUG_RE.fullmatch(handle):
            return None
        return {"tipo": "linktree", "url": f"https://linktr.ee/{handle}", "handle": handle}

    return None


def extract_from_html(html: str, page_url: str, *, site_host: str | None = None) -> Contato:
    """Extrai contatos do HTML, registrando fonte e método de cada campo."""
    coletor = _Coletor()
    try:
        coletor.feed(html or "")
        coletor.close()
    except Exception:
        pass

    titulo = _normalizar_titulo(" ".join(coletor.titulo_partes))
    documentos = _ler_jsonld(coletor.scripts)
    site = _host_normalizado(site_host) if site_host else _host_normalizado(page_url)

    emails: list[str] = []
    telefones: list[str] = []
    redes: list[dict] = []
    fontes: list[dict] = []
    vistos_email: set[str] = set()
    vistos_telefone: set[str] = set()
    vistos_rede: set[tuple[str, str]] = set()
    vistos_fonte: set[tuple[str, str, str]] = set()

    def fonte(campo: str, metodo: str) -> None:
        chave = (campo, metodo, page_url)
        if chave in vistos_fonte:
            return
        vistos_fonte.add(chave)
        fontes.append({"campo": campo, "url": page_url, "metodo": metodo})

    def adicionar_email(valor: str, metodo: str) -> None:
        email = _extrair_email(valor)
        if not email:
            return
        chave = email.lower()
        if chave in vistos_email:
            return
        vistos_email.add(chave)
        emails.append(email)
        fonte("email", metodo)

    def adicionar_telefone(valor: str, metodo: str) -> None:
        numero = _normalizar_telefone(valor)
        if not _telefone_valido(numero):
            return
        if numero in vistos_telefone:
            return
        vistos_telefone.add(numero)
        telefones.append(numero)
        fonte("telefone", metodo)

    def adicionar_rede(valor: str) -> None:
        rede = canonical_social(valor)
        if not rede:
            return
        chave = (rede["tipo"], (rede["handle"] or "").lower())
        if chave in vistos_rede:
            return
        vistos_rede.add(chave)
        redes.append(rede)
        fonte(rede["tipo"], "link")

    tipo_site = _tipo_rede_do_site(site)
    if tipo_site:
        rede = canonical_social(page_url)
        if rede is None:
            rede = {"tipo": tipo_site, "url": page_url, "handle": None}
        redes.append(rede)
        fonte(rede["tipo"], "link")
        return Contato(
            emails=[],
            email_principal=None,
            telefones=[],
            whatsapp=None,
            redes=redes,
            fontes=fontes,
            titulo=titulo,
            jsonld=documentos,
        )

    for href in coletor.hrefs:
        if href.lower().startswith("mailto:"):
            destino = href[7:].split("?", 1)[0]
            for parte in destino.split(","):
                adicionar_email(parte, "mailto")

    for documento in documentos:
        _percorrer_jsonld(documento, adicionar_email, adicionar_telefone, adicionar_rede)

    for valor in coletor.cfemail:
        email = decode_cfemail(valor)
        if email:
            adicionar_email(email, "cfemail")

    for email in _emails_do_texto(" ".join(coletor.texto_partes)):
        adicionar_email(email, "texto")

    for href in coletor.hrefs:
        if href.lower().startswith("tel:"):
            adicionar_telefone(href[4:].split(";", 1)[0], "tel")

    whatsapp = None
    for href in coletor.hrefs:
        numero = _whatsapp_de_url(href)
        if numero:
            whatsapp = numero
            fonte("whatsapp", "link")
            break

    for href in coletor.hrefs:
        adicionar_rede(href)

    return Contato(
        emails=emails,
        email_principal=_escolher_principal(emails, site),
        telefones=telefones,
        whatsapp=whatsapp,
        redes=redes,
        fontes=fontes,
        titulo=titulo,
        jsonld=documentos,
    )


# --------------------------------------------------------------------- apoio


def _desofuscar(texto: str) -> str:
    """Desfaz ofuscações comuns antes de aplicar a regex de e-mail."""
    valor = texto
    valor = re.sub(r"\s*[\[\(\{]\s*at\s*[\]\)\}]\s*", "@", valor, flags=re.IGNORECASE)
    valor = re.sub(r"\s*\barroba\b\s*", "@", valor, flags=re.IGNORECASE)
    valor = re.sub(r"\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*", ".", valor, flags=re.IGNORECASE)
    valor = valor.replace("&#64;", "@").replace("&#x40;", "@")
    return valor


def _emails_do_texto(texto: str) -> list[str]:
    return [achado.group(0) for achado in EMAIL_RE.finditer(_desofuscar(texto))]


def _extrair_email(valor: str) -> str | None:
    if not isinstance(valor, str):
        return None
    texto = valor.strip()
    if texto.lower().startswith("mailto:"):
        texto = texto[7:]
    texto = texto.split("?", 1)[0]
    texto = unquote(texto)
    achado = EMAIL_RE.search(texto)
    if not achado:
        return None
    email = achado.group(0).strip(".,;:")
    return email if email_valido(email) else None


def _normalizar_telefone(valor: str | None) -> str | None:
    numero = normalize_phone(valor)
    if not numero or not isinstance(valor, str):
        return numero
    bruto = valor.strip()
    digitos = re.sub(r"\D", "", bruto)
    # normalize_phone só remove o 55 de celulares (13 dígitos); para fixo
    # com DDI (12 dígitos) repetimos a chamada sem o prefixo, sem duplicar
    # as regras de formatação.
    if numero == bruto and len(digitos) == 12 and digitos.startswith("55"):
        numero = normalize_phone(digitos[2:])
    return numero


def _telefone_valido(valor: str | None) -> bool:
    if not valor:
        return False
    return len(re.sub(r"\D", "", valor)) >= 8


def _whatsapp_de_url(href: str) -> str | None:
    if not isinstance(href, str):
        return None
    baixo = href.lower()
    if "wa.me/" not in baixo and "whatsapp.com/send" not in baixo:
        return None
    numero = extract_whatsapp(href)
    if numero:
        return _normalizar_telefone(numero)
    try:
        consulta = parse_qs(urlsplit(href).query)
    except ValueError:
        return None
    telefone = (consulta.get("phone") or [None])[0]
    if not telefone:
        return None
    return _normalizar_telefone(
        extract_whatsapp(f"https://api.whatsapp.com/send?phone={telefone}")
    )


def _segmentos_bloqueados(segmentos: list[str]) -> bool:
    for segmento in segmentos:
        baixo = segmento.lower()
        if baixo in _SEGMENTOS_BLOQUEADOS:
            return True
        if baixo.startswith(_PREFIXOS_BLOQUEADOS):
            return True
    return False


def _host_normalizado(valor: str | None) -> str | None:
    if not isinstance(valor, str):
        return None
    texto = valor.strip()
    if not texto:
        return None
    try:
        if "://" in texto:
            host = urlsplit(texto).hostname
        else:
            host = urlsplit("//" + texto).hostname
    except ValueError:
        return None
    if not host:
        return None
    host = host.lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def _tipo_rede_do_site(host: str | None) -> str | None:
    if not host:
        return None
    for dominio, tipo in _REDES_POR_DOMINIO.items():
        if tipo not in _REDES_COMO_SITE:
            continue
        if host == dominio or host.endswith("." + dominio):
            return tipo
    return None


def _dominio_base(host: str) -> str:
    partes = (host or "").lower().strip(".").removeprefix("www.").split(".")
    if len(partes) <= 2:
        return ".".join(partes)
    if ".".join(partes[-2:]) in _SUFIXOS_DUPLOS:
        return ".".join(partes[-3:])
    return ".".join(partes[-2:])


def _prioridade_email(email: str, site: str | None) -> int:
    dominio = email.rsplit("@", 1)[-1].lower().strip(".")
    base = _dominio_base(dominio)
    if site and base == _dominio_base(site):
        return 0
    if dominio in PROVEDORES_GRATUITOS or base in PROVEDORES_GRATUITOS:
        return 1
    return 2


def _escolher_principal(emails: list[str], site: str | None) -> str | None:
    if not emails:
        return None
    indice = min(
        range(len(emails)),
        key=lambda posicao: (_prioridade_email(emails[posicao], site), posicao),
    )
    return emails[indice]


def _normalizar_titulo(valor: str) -> str | None:
    texto = re.sub(r"\s+", " ", valor or "").strip()
    return texto or None


def _ler_jsonld(textos: list[str]) -> list[dict]:
    documentos: list[dict] = []
    for bruto in textos:
        valor = _carregar_json(bruto)
        if isinstance(valor, dict):
            documentos.append(valor)
        elif isinstance(valor, list):
            documentos.extend(item for item in valor if isinstance(item, dict))
    return documentos


def _carregar_json(texto: str):
    limpo = (texto or "").strip()
    if not limpo:
        return None
    try:
        return json.loads(limpo)
    except (json.JSONDecodeError, ValueError):
        try:
            return json.JSONDecoder().raw_decode(limpo)[0]
        except (json.JSONDecodeError, ValueError):
            return None


def _como_lista(valor) -> list:
    if valor is None:
        return []
    if isinstance(valor, (list, tuple)):
        return list(valor)
    return [valor]


def _percorrer_jsonld(valor, adicionar_email, adicionar_telefone, adicionar_rede) -> None:
    if isinstance(valor, dict):
        for chave, item in valor.items():
            if chave == "email":
                for bruto in _como_lista(item):
                    if isinstance(bruto, str):
                        adicionar_email(bruto, "jsonld")
            elif chave == "telephone":
                for bruto in _como_lista(item):
                    if isinstance(bruto, str):
                        adicionar_telefone(bruto, "jsonld")
            elif chave == "sameAs":
                for bruto in _como_lista(item):
                    if isinstance(bruto, str):
                        adicionar_rede(bruto)
            _percorrer_jsonld(item, adicionar_email, adicionar_telefone, adicionar_rede)
    elif isinstance(valor, list):
        for item in valor:
            _percorrer_jsonld(item, adicionar_email, adicionar_telefone, adicionar_rede)
