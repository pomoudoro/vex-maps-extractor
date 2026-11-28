"""Orquestrador do enriquecimento de contatos a partir dos sites do dataset.

Lê o dataset com :mod:`maps_v2.dataset`, busca a homepage de cada empresa com
:class:`maps_v2.fetch.Fetcher`, tenta páginas de contato quando necessário e
materializa o sidecar ``_contatos.jsonl``/``_contatos.csv`` sem tocar nos
arquivos brutos. Cada resultado fica em cache SQLite (``_enriquecimento.db``)
para que a execução possa ser retomada sem repetir requisições.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlsplit

from .dataset import DatasetPlace, scan_dataset
from .enrich_cache import EnrichCache, hash_html
from .extract_contacts import Contato, canonical_social, extract_from_html
from .fetch import Fetcher
from .util import atomic_write_json, atomic_write_text, now_iso

__all__ = [
    "ARQUIVO_CSV",
    "ARQUIVO_JSONL",
    "ARQUIVO_REJEITADAS",
    "ARQUIVO_RESUMO",
    "enriquecer",
    "main",
    "site_key",
]

ARQUIVO_JSONL = "_contatos.jsonl"
ARQUIVO_CSV = "_contatos.csv"
ARQUIVO_RESUMO = "_enriquecimento_resumo.json"
ARQUIVO_REJEITADAS = "_contatos.rejeitadas.jsonl"

COLUNAS_CSV = (
    "place_id",
    "nome",
    "cidade",
    "uf",
    "site",
    "site_final",
    "site_status",
    "emails",
    "email_principal",
    "email_status",
    "telefones",
    "whatsapp",
    "instagram",
    "facebook",
    "linkedin",
    "tiktok",
    "youtube",
    "twitter",
    "coletado_em",
    "erro",
)

CAMINHOS_CONTATO = (
    "/contato",
    "/contact",
    "/fale-conosco",
    "/faleconosco",
    "/sobre",
    "/quem-somos",
    "/institucional",
    "/atendimento",
)

DOMINIOS_SOCIAIS = {
    "instagram.com": "instagram",
    "facebook.com": "facebook",
    "linkedin.com": "linkedin",
    "tiktok.com": "tiktok",
    "youtube.com": "youtube",
    "twitter.com": "twitter",
    "x.com": "twitter",
    "linktr.ee": "linktree",
    "wa.me": "whatsapp",
    "beacons.ai": "beacons",
}

_CAMINHOS_PROIBIDOS = ("/login", "/signin", "/formulario", "/form", "/cadastro")

REDES_CSV = ("instagram", "facebook", "linkedin", "tiktok", "youtube", "twitter")

Progresso = Callable[[int, int, str], None]


# --------------------------------------------------------------------------- #
# URLs e redes sociais
# --------------------------------------------------------------------------- #

def site_key(url: str) -> str:
    """Normaliza a URL para a chave de cache: ``esquema://host/caminho``.

    O host perde ``www.`` e fica minúsculo; query, fragmento e barra final são
    descartados. URLs sem host reconhecível voltam apenas com ``strip``.
    """
    texto = (url or "").strip()
    if not texto:
        return ""
    try:
        partes = urlsplit(texto)
        host = (partes.hostname or "").lower().rstrip(".")
    except ValueError:
        return texto
    if not host:
        return texto
    if host.startswith("www."):
        host = host[4:]
    esquema = (partes.scheme or "https").lower()
    caminho = partes.path.rstrip("/")
    return f"{esquema}://{host}{caminho}"


def _host_de(url: str | None) -> str | None:
    """Host minúsculo sem ponto final; ``None`` quando a URL não tem host."""
    if not url:
        return None
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return None
    if not host:
        return None
    return host.lower().rstrip(".")


def _tipo_social(url: str) -> str | None:
    """Tipo de rede social quando o site é um perfil/Linktree, senão ``None``."""
    host = _host_de(url)
    if not host:
        return None
    for dominio, tipo in DOMINIOS_SOCIAIS.items():
        if host == dominio or host.endswith("." + dominio):
            return tipo
    return None


def _rede_social(url: str, tipo: str) -> dict:
    """Registro de rede social para um site que já é a própria rede."""
    canonica = canonical_social(url)
    handle = canonica.get("handle") if canonica else None
    if handle is None:
        try:
            segmentos = [segmento for segmento in urlsplit(url).path.split("/") if segmento]
        except ValueError:
            segmentos = []
        if segmentos:
            handle = segmentos[0].lstrip("@") or None
    return {"tipo": tipo, "url": url, "handle": handle}


def _pagina_util(url: str) -> bool:
    """Rejeita PDF, formulário e login antes de gastar uma requisição."""
    try:
        caminho = (urlsplit(url).path or "").lower()
    except ValueError:
        return False
    if caminho.endswith(".pdf"):
        return False
    return not any(trecho in caminho for trecho in _CAMINHOS_PROIBIDOS)


# --------------------------------------------------------------------------- #
# Extração e mesclagem
# --------------------------------------------------------------------------- #

def _contato_vazio(coletado_em: str | None = None) -> dict:
    """Contato sem nenhum campo preenchido."""
    return {
        "emails": [],
        "email_principal": None,
        "email_status": None,
        "telefones": [],
        "whatsapp": None,
        "redes": [],
        "fontes": [],
        "coletado_em": coletado_em or now_iso(),
    }


def _extrair_pagina(html: str | None, page_url: str, site_host: str | None) -> Contato:
    """Extrai contatos sem deixar uma página estranha derrubar o worker."""
    try:
        return extract_from_html(html or "", page_url, site_host=site_host)
    except Exception:
        return Contato()


def _merge_contatos(contatos: list[Contato]) -> dict:
    """Une páginas na ordem em que foram lidas, preservando a primeira grafia."""
    emails: list[str] = []
    telefones: list[str] = []
    redes: list[dict] = []
    fontes: list[dict] = []
    vistos_email: set[str] = set()
    vistos_telefone: set[str] = set()
    vistos_rede: set[tuple[str, str]] = set()
    vistos_fonte: set[tuple[str, str, str]] = set()
    principal: str | None = None
    whatsapp: str | None = None

    for contato in contatos:
        for email in contato.emails or []:
            chave = str(email).lower()
            if chave and chave not in vistos_email:
                vistos_email.add(chave)
                emails.append(str(email))
        for telefone in contato.telefones or []:
            chave = str(telefone)
            if chave and chave not in vistos_telefone:
                vistos_telefone.add(chave)
                telefones.append(chave)
        for rede in contato.redes or []:
            if not isinstance(rede, dict):
                continue
            tipo = str(rede.get("tipo") or "").lower()
            identificador = str(rede.get("handle") or rede.get("url") or "").lower()
            chave_rede = (tipo, identificador)
            if chave_rede not in vistos_rede:
                vistos_rede.add(chave_rede)
                redes.append(dict(rede))
        for fonte in contato.fontes or []:
            if not isinstance(fonte, dict):
                continue
            chave_fonte = (
                str(fonte.get("campo") or ""),
                str(fonte.get("url") or ""),
                str(fonte.get("metodo") or ""),
            )
            if chave_fonte not in vistos_fonte:
                vistos_fonte.add(chave_fonte)
                fontes.append(dict(fonte))
        if principal is None and contato.email_principal:
            principal = contato.email_principal
        if whatsapp is None and contato.whatsapp:
            whatsapp = contato.whatsapp

    return {
        "emails": emails,
        "email_principal": principal,
        "telefones": telefones,
        "whatsapp": whatsapp,
        "redes": redes,
        "fontes": fontes,
        "email_status": None,
        "coletado_em": now_iso(),
    }


def _tem_email_e_redes(contatos: list[Contato]) -> bool:
    """Diz se o conjunto já tem e-mail e pelo menos duas redes distintas."""
    tem_email = False
    redes: set[tuple[str, str]] = set()
    for contato in contatos:
        if contato.emails:
            tem_email = True
        for rede in contato.redes or []:
            if not isinstance(rede, dict):
                continue
            redes.add(
                (
                    str(rede.get("tipo") or "").lower(),
                    str(rede.get("handle") or rede.get("url") or "").lower(),
                )
            )
    return tem_email and len(redes) >= 2


def _status_email(email: str | None) -> str | None:
    """Classifica o e-mail como ``mx_ok``/``sem_mx``/``publicado``.

    ``dnspython`` é opcional: sem ele (ou em qualquer falha de DNS) o status
    fica ``publicado``, sem inventar validação que não aconteceu.
    """
    if not email or "@" not in email:
        return None
    dominio = email.rsplit("@", 1)[-1].strip().strip(".").lower()
    if not dominio:
        return None
    try:
        import dns.resolver  # type: ignore
    except Exception:
        return "publicado"
    try:
        try:
            respostas = dns.resolver.resolve(dominio, "MX", lifetime=3.0)
        except TypeError:
            # Assinaturas de teste/fakes podem não aceitar ``lifetime``.
            respostas = dns.resolver.resolve(dominio, "MX")
        return "mx_ok" if len(respostas) else "sem_mx"
    except Exception:
        return "publicado"


# --------------------------------------------------------------------------- #
# Busca de um site
# --------------------------------------------------------------------------- #

def _buscar_site(
    fetcher: Fetcher,
    url: str,
    max_paginas: int,
    *,
    site_anterior: dict | None = None,
    contato_anterior: dict | None = None,
) -> tuple[dict, dict, bool]:
    """Busca homepage e páginas de contato; devolve site, contato e reuso.

    ``reuso`` é ``True`` quando o HTML tem o mesmo hash do cache e a extração
    anterior pôde ser reaproveitada sem refazer o trabalho.
    """
    resultado = fetcher.get(url)
    if resultado.erro:
        site_info = {
            "url": url,
            "final_url": resultado.final_url,
            "status": None,
            "titulo": None,
            "html_hash": None,
            "erro": resultado.erro,
        }
        return site_info, _contato_vazio(), False

    final_url = resultado.final_url or url
    site_host = _host_de(final_url) or _host_de(url)
    novo_hash = hash_html(resultado.texto)

    if (
        site_anterior
        and site_anterior.get("html_hash")
        and site_anterior.get("html_hash") == novo_hash
        and contato_anterior
    ):
        site_info = {
            "url": url,
            "final_url": final_url,
            "status": resultado.status,
            "titulo": site_anterior.get("titulo"),
            "html_hash": novo_hash,
            "erro": None,
        }
        return site_info, dict(contato_anterior), True

    pagina = _extrair_pagina(resultado.texto, final_url, site_host)
    contatos = [pagina]
    titulo = pagina.titulo

    try:
        partes = urlsplit(final_url)
        esquema = partes.scheme or "https"
        netloc = partes.netloc
    except ValueError:
        esquema = "https"
        netloc = site_host or ""

    visitadas = {site_key(url), site_key(final_url)}
    tentativas = max(0, int(max_paginas) - 1)
    if tentativas and netloc and (not pagina.emails or len(pagina.redes) < 2):
        for caminho in CAMINHOS_CONTATO:
            if tentativas <= 0 or _tem_email_e_redes(contatos):
                break
            candidato = f"{esquema}://{netloc}{caminho}"
            chave = site_key(candidato)
            if not chave or chave in visitadas:
                continue
            if not _pagina_util(candidato):
                continue
            if not fetcher.pode_visitar(candidato):
                continue
            visitadas.add(chave)
            tentativas -= 1
            extra = fetcher.get(candidato)
            if extra.erro or not extra.texto:
                continue
            final_extra = extra.final_url or candidato
            if not _pagina_util(final_extra):
                continue
            if "pdf" in (extra.content_type or "").lower():
                continue
            contato_extra = _extrair_pagina(extra.texto, final_extra, site_host)
            contatos.append(contato_extra)
            if contato_extra.titulo and not titulo:
                titulo = contato_extra.titulo

    merged = _merge_contatos(contatos)
    merged["email_status"] = _status_email(merged.get("email_principal"))
    site_info = {
        "url": url,
        "final_url": final_url,
        "status": resultado.status,
        "titulo": titulo,
        "html_hash": novo_hash,
        "erro": None,
    }
    return site_info, merged, False


# --------------------------------------------------------------------------- #
# Cache e processamento por site
# --------------------------------------------------------------------------- #

def _linha(place: DatasetPlace, site_info: dict, contato: dict) -> dict:
    """Monta a linha do sidecar para um lugar."""
    return {
        "place_id": place.place_id,
        "site": place.site,
        "site_final": site_info.get("final_url"),
        "site_status": site_info.get("status"),
        "site_titulo": site_info.get("titulo"),
        "emails": list(contato.get("emails") or []),
        "email_principal": contato.get("email_principal"),
        "email_status": contato.get("email_status"),
        "telefones": list(contato.get("telefones") or []),
        "whatsapp": contato.get("whatsapp"),
        "redes": [dict(rede) for rede in (contato.get("redes") or []) if isinstance(rede, dict)],
        "fontes": [dict(fonte) for fonte in (contato.get("fontes") or []) if isinstance(fonte, dict)],
        "coletado_em": contato.get("coletado_em") or now_iso(),
        "erro": site_info.get("erro"),
    }


def _processar_social(
    chave: str, lugares: list[DatasetPlace], tipo: str, cache: EnrichCache
) -> dict:
    """Registra o próprio perfil social em ``redes``, sem nenhuma busca."""
    agora = now_iso()
    url = lugares[0].site or chave
    linhas = []
    for place in lugares:
        rede = _rede_social(place.site or chave, tipo)
        contato = _contato_vazio(agora)
        contato["redes"] = [rede]
        cache.salvar_contato(place.place_id, chave, contato)
        site_info = {
            "url": url,
            "final_url": place.site or chave,
            "status": None,
            "titulo": None,
            "html_hash": None,
            "erro": None,
        }
        linhas.append(_linha(place, site_info, contato))
    cache.salvar_site(chave, url, url, None, None, None, None)
    return {"linhas": linhas, "usou_cache": False, "erro": None, "social": True}


def _processar_grupo(
    chave: str,
    lugares: list[DatasetPlace],
    *,
    fetcher: Fetcher,
    cache: EnrichCache,
    refazer: bool,
    somente_sem_email: bool,
    ttl_dias: int,
    max_paginas: int,
) -> dict:
    """Processa todos os lugares que compartilham o mesmo ``site_key``."""
    tipo = _tipo_social(chave)
    if tipo:
        return _processar_social(chave, lugares, tipo, cache)

    contatos_cache: dict[str, dict] = {}
    if not refazer:
        for place in lugares:
            cacheado = cache.contato(place.place_id, ttl_dias)
            if cacheado:
                contatos_cache[place.place_id] = cacheado

    preservar: set[str] = set()
    if somente_sem_email and not refazer:
        preservar = {
            place_id
            for place_id, cacheado in contatos_cache.items()
            if cacheado.get("email_principal")
        }

    site_cache = None if refazer else cache.site_fresco(chave, ttl_dias)

    if site_cache and site_cache.get("erro"):
        linhas = [
            _linha(
                place,
                site_cache,
                contatos_cache.get(place.place_id) or _contato_vazio(),
            )
            for place in lugares
        ]
        return {
            "linhas": linhas,
            "usou_cache": True,
            "erro": site_cache.get("erro"),
            "social": False,
        }

    todos_cacheados = all(place.place_id in contatos_cache for place in lugares)
    if site_cache and todos_cacheados:
        if not somente_sem_email or len(preservar) == len(lugares):
            linhas = [
                _linha(place, site_cache, contatos_cache[place.place_id])
                for place in lugares
            ]
            return {"linhas": linhas, "usou_cache": True, "erro": None, "social": False}

    url = lugares[0].site or chave
    contato_anterior = next(iter(contatos_cache.values()), None) if not refazer else None
    site_info, novo, _ = _buscar_site(
        fetcher,
        url,
        max_paginas,
        site_anterior=None if refazer else site_cache,
        contato_anterior=contato_anterior,
    )

    if site_info.get("erro"):
        cache.salvar_site(
            chave,
            url,
            site_info.get("final_url"),
            None,
            None,
            None,
            site_info["erro"],
        )
        linhas = []
        agora = now_iso()
        for place in lugares:
            cacheado = contatos_cache.get(place.place_id)
            if cacheado is None:
                cacheado = _contato_vazio(agora)
                cache.salvar_contato(place.place_id, chave, cacheado)
            linhas.append(_linha(place, site_info, cacheado))
        return {
            "linhas": linhas,
            "usou_cache": False,
            "erro": site_info["erro"],
            "social": False,
        }

    cache.salvar_site(
        chave,
        url,
        site_info.get("final_url"),
        site_info.get("status"),
        site_info.get("titulo"),
        site_info.get("html_hash"),
        None,
    )
    if not novo.get("coletado_em"):
        novo["coletado_em"] = now_iso()

    linhas = []
    for place in lugares:
        if place.place_id in preservar and place.place_id in contatos_cache:
            cacheado = contatos_cache[place.place_id]
        else:
            cacheado = novo
            cache.salvar_contato(place.place_id, chave, novo)
        linhas.append(_linha(place, site_info, cacheado))
    return {"linhas": linhas, "usou_cache": False, "erro": None, "social": False}


def _resultado_erro(lugares: list[DatasetPlace], mensagem: str) -> dict:
    """Linhas de emergência quando um worker falha de forma inesperada."""
    site_info = {
        "url": None,
        "final_url": None,
        "status": None,
        "titulo": None,
        "html_hash": None,
        "erro": mensagem,
    }
    agora = now_iso()
    return {
        "linhas": [_linha(place, site_info, _contato_vazio(agora)) for place in lugares],
        "usou_cache": False,
        "erro": mensagem,
        "social": False,
    }


# --------------------------------------------------------------------------- #
# Execução concorrente
# --------------------------------------------------------------------------- #

def _avisar(progresso: Progresso | None, feitos: int, total: int, msg: str) -> None:
    """Chama o callback de progresso (ou imprime em passos adaptativos)."""
    if progresso is None:
        passo = max(1, (total + 9) // 10) if total > 0 else 1
        if feitos == total or feitos % passo == 0:
            print(f"[{feitos}/{total}] {msg}", flush=True)
        return
    try:
        progresso(feitos, total, msg)
    except Exception:
        pass


def _executar(
    grupos: list[tuple[str, list[DatasetPlace]]],
    *,
    fetcher: Fetcher,
    cache: EnrichCache,
    workers: int,
    refazer: bool,
    somente_sem_email: bool,
    ttl_dias: int,
    max_paginas: int,
    progresso: Progresso | None,
) -> list[dict]:
    """Processa os grupos em threads e devolve os resultados por site."""
    if not grupos:
        return []
    total = sum(len(grupo) for _, grupo in grupos)
    _avisar(progresso, 0, total, f"{len(grupos)} site(s) na fila")
    feitos = 0
    resultados: list[dict] = []
    with ThreadPoolExecutor(max_workers=max(1, int(workers))) as executor:
        futuros = {
            executor.submit(
                _processar_grupo,
                chave,
                grupo,
                fetcher=fetcher,
                cache=cache,
                refazer=refazer,
                somente_sem_email=somente_sem_email,
                ttl_dias=ttl_dias,
                max_paginas=max_paginas,
            ): (chave, grupo)
            for chave, grupo in grupos
        }
        for futuro in as_completed(futuros):
            chave, grupo = futuros[futuro]
            try:
                resultado = futuro.result()
            except Exception as exc:
                resultado = _resultado_erro(grupo, f"erro_interno:{type(exc).__name__}")
            resultados.append(resultado)
            feitos += len(grupo)
            _avisar(progresso, feitos, total, f"{chave} ({len(grupo)} lugar(es))")
    return resultados


# --------------------------------------------------------------------------- #
# Materialização do sidecar
# --------------------------------------------------------------------------- #

def _linha_csv(linha: dict, place: DatasetPlace | None) -> dict:
    """Converte uma linha do JSONL nas colunas estáveis do CSV."""
    redes = linha.get("redes") or []
    row = {
        "place_id": linha.get("place_id") or "",
        "nome": (place.nome if place else "") or "",
        "cidade": (place.cidade if place else "") or "",
        "uf": (place.uf if place else "") or "",
        "site": linha.get("site") or "",
        "site_final": linha.get("site_final") or "",
        "site_status": "" if linha.get("site_status") is None else linha.get("site_status"),
        "emails": "|".join(str(email) for email in (linha.get("emails") or [])),
        "email_principal": linha.get("email_principal") or "",
        "email_status": linha.get("email_status") or "",
        "telefones": "|".join(str(telefone) for telefone in (linha.get("telefones") or [])),
        "whatsapp": linha.get("whatsapp") or "",
        "coletado_em": linha.get("coletado_em") or "",
        "erro": linha.get("erro") or "",
    }
    for tipo in REDES_CSV:
        urls: list[str] = []
        vistos: set[str] = set()
        for rede in redes:
            if not isinstance(rede, dict):
                continue
            if str(rede.get("tipo") or "").lower() != tipo:
                continue
            url = str(rede.get("url") or "")
            if url and url not in vistos:
                vistos.add(url)
                urls.append(url)
        row[tipo] = "|".join(urls)
    return row


def _ler_linhas_existentes(dataset_dir: Path) -> tuple[list[dict], list[str]]:
    """Lê o sidecar anterior; linha malformada é separada com aviso.

    A ausência é decidida pela própria leitura (``FileNotFoundError``): um
    ``exists()`` que devolvesse ``False`` por falha de ``stat`` faria o
    sidecar existente ser tratado como inexistente e sobrescrito. Qualquer
    outra falha de leitura levanta :class:`RuntimeError` em vez de devolver
    uma lista vazia: seguir adiante apagaria os contatos anteriores.
    """
    caminho = dataset_dir / ARQUIVO_JSONL
    try:
        texto = caminho.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return [], []
    except (OSError, UnicodeError) as exc:
        raise RuntimeError(f"sidecar ilegível: {caminho}: {exc}") from exc
    linhas: list[dict] = []
    rejeitadas: list[str] = []
    for numero, bruta in enumerate(texto.splitlines(), start=1):
        if not bruta.strip():
            continue
        try:
            linha = json.loads(bruta)
        except ValueError:
            print(f"aviso: linha {numero} inválida em {caminho}; ignorada", file=sys.stderr)
            rejeitadas.append(bruta)
            continue
        if not isinstance(linha, dict) or not linha.get("place_id"):
            print(f"aviso: linha {numero} sem place_id em {caminho}; ignorada", file=sys.stderr)
            rejeitadas.append(bruta)
            continue
        linhas.append(linha)
    return linhas, rejeitadas


def _anexar_rejeitadas(dataset_dir: Path, rejeitadas: list[str]) -> None:
    """Anexa as linhas cruas rejeitadas para não haver perda silenciosa.

    Se a gravação falhar, levanta :class:`RuntimeError`: reescrever o sidecar
    sem essas linhas perderia os registros malformados.
    """
    if not rejeitadas:
        return
    caminho = dataset_dir / ARQUIVO_REJEITADAS
    try:
        with caminho.open("a", encoding="utf-8", newline="\n") as fh:
            for bruta in rejeitadas:
                fh.write(bruta.rstrip("\r\n") + "\n")
    except OSError as exc:
        raise RuntimeError(f"falha ao gravar a quarentena {caminho}: {exc}") from exc


CAMPOS_CONTATO = (
    "emails",
    "email_principal",
    "email_status",
    "telefones",
    "whatsapp",
    "redes",
    "fontes",
    "coletado_em",
)


def _tem_contato(linha: dict) -> bool:
    """Diz se a linha traz algum contato preenchido."""
    if linha.get("email_principal") or linha.get("whatsapp"):
        return True
    return any(linha.get(campo) for campo in ("emails", "telefones", "redes"))


def _mesclar_linha(antiga: dict, nova: dict) -> dict:
    """Combina a linha antiga com a nova campo a campo.

    O estado da verificação (``site``, ``site_final``, ``site_status``,
    ``site_titulo`` e ``erro``) é sempre o da linha nova, pois reflete a
    checagem mais recente. Se a linha nova não trouxer nenhum contato —
    típico de falha de fetch, que gera ``_contato_vazio`` — os campos de
    contato da antiga (``emails``, ``email_principal``, ``email_status``,
    ``telefones``, ``whatsapp``, ``redes``, ``fontes`` e ``coletado_em``)
    são preservados. ``fontes`` e ``coletado_em`` são proveniência e data do
    contato, não da verificação. Se a nova tiver qualquer contato, ela vence
    por inteiro (dado fresco).
    """
    if _tem_contato(nova) or not _tem_contato(antiga):
        return nova
    mesclada = dict(nova)
    for campo in CAMPOS_CONTATO:
        if campo in antiga:
            mesclada[campo] = antiga[campo]
    return mesclada


def _mesclar_linhas(anteriores: list[dict], novas: list[dict]) -> list[dict]:
    """Merge por ``place_id``, preservando contatos quando a nova está vazia.

    Linha nova sem nenhum contato não apaga os contatos da antiga; o estado
    de verificação continua sendo o da linha nova. A ordem final é definida
    pelo chamador.
    """
    por_pid = {
        str(linha.get("place_id")): linha for linha in novas if linha.get("place_id")
    }
    resultado: list[dict] = []
    vistos: set[str] = set()
    for antiga in anteriores:
        pid = str(antiga.get("place_id"))
        if pid in vistos:
            continue
        vistos.add(pid)
        nova = por_pid.pop(pid, None)
        resultado.append(antiga if nova is None else _mesclar_linha(antiga, nova))
    for nova in novas:
        pid = str(nova.get("place_id") or "")
        if not pid or pid in vistos:
            continue
        vistos.add(pid)
        resultado.append(por_pid[pid])
    return resultado


def _materializar(
    dataset_dir: Path,
    linhas: list[dict],
    lugares_por_pid: dict[str, DatasetPlace],
    resumo: dict,
) -> None:
    """Escreve JSONL, CSV e resumo de forma atômica (nunca o dataset bruto)."""
    texto_jsonl = "".join(
        json.dumps(linha, ensure_ascii=False, default=str) + "\n" for linha in linhas
    )
    atomic_write_text(dataset_dir / ARQUIVO_JSONL, texto_jsonl)

    buffer = io.StringIO()
    escritor = csv.DictWriter(buffer, fieldnames=COLUNAS_CSV, extrasaction="ignore")
    escritor.writeheader()
    for linha in linhas:
        escritor.writerow(_linha_csv(linha, lugares_por_pid.get(linha["place_id"])))
    atomic_write_text(dataset_dir / ARQUIVO_CSV, buffer.getvalue(), encoding="utf-8-sig")

    atomic_write_json(dataset_dir / ARQUIVO_RESUMO, resumo)


# --------------------------------------------------------------------------- #
# Seleção de lugares e API pública
# --------------------------------------------------------------------------- #

def _lugares_com_site(places: list[DatasetPlace]) -> list[DatasetPlace]:
    """Lugares com ``place_id`` e site, sem duplicar ``place_id``."""
    vistos: set[str] = set()
    saida: list[DatasetPlace] = []
    for place in places:
        if not place.place_id or not place.site:
            continue
        if place.place_id in vistos:
            continue
        vistos.add(place.place_id)
        saida.append(place)
    return saida


def _agrupar(lugares: list[DatasetPlace]) -> list[tuple[str, list[DatasetPlace]]]:
    """Agrupa por ``site_key`` preservando a ordem do dataset."""
    ordem: dict[str, list[DatasetPlace]] = {}
    for place in lugares:
        chave = site_key(place.site or "")
        if not chave:
            continue
        ordem.setdefault(chave, []).append(place)
    return list(ordem.items())


def _so_escolhidos(places, place_ids: set[str] | None):
    """Restringe aos ``place_ids`` escolhidos (ex.: so os filtrados na interface)."""
    if place_ids is None:
        return places
    return [place for place in places if place.place_id in place_ids]


def ler_place_ids(arquivo: Path) -> set[str]:
    """Um place_id por linha; linhas vazias ignoradas."""
    return {
        linha.strip()
        for linha in Path(arquivo).read_text(encoding="utf-8").splitlines()
        if linha.strip()
    }


def enriquecer(
    dataset_dir: Path,
    *,
    fetcher: Fetcher | None = None,
    workers: int = 8,
    max_sites: int = 0,
    somente_sem_email: bool = False,
    refazer: bool = False,
    ttl_dias: int = 90,
    max_paginas: int = 5,
    progresso: Progresso | None = None,
    place_ids: set[str] | None = None,
) -> dict:
    """Enriquece os contatos de todos os lugares com site do dataset.

    O dataset bruto não é alterado: os resultados vão para ``_contatos.jsonl``,
    ``_contatos.csv`` e ``_enriquecimento_resumo.json``. ``max_sites`` limita
    apenas quantos sites são visitados nesta execução; o sidecar anterior é
    mesclado por ``place_id`` para não perder contatos já coletados. ``fetcher``
    é injetável para testes; quando omitido, um :class:`Fetcher` é criado e
    fechado ao final.
    """
    dataset_dir = Path(dataset_dir)
    scan = scan_dataset(dataset_dir)
    lugares = _lugares_com_site(_so_escolhidos(scan.places, place_ids))
    grupos = _agrupar(lugares)
    if max_sites and int(max_sites) > 0:
        grupos = grupos[: int(max_sites)]

    lugares_por_pid = {place.place_id: place for place in scan.places if place.place_id}

    cache = EnrichCache(dataset_dir)
    proprio = fetcher is None
    if fetcher is None:
        fetcher = Fetcher()
    try:
        resultados = _executar(
            grupos,
            fetcher=fetcher,
            cache=cache,
            workers=workers,
            refazer=refazer,
            somente_sem_email=somente_sem_email,
            ttl_dias=ttl_dias,
            max_paginas=max_paginas,
            progresso=progresso,
        )
    finally:
        cache.fechar()
        if proprio:
            try:
                fetcher.close()
            except Exception:
                pass

    linhas = [linha for resultado in resultados for linha in resultado["linhas"]]
    anteriores, rejeitadas = _ler_linhas_existentes(dataset_dir)
    _anexar_rejeitadas(dataset_dir, rejeitadas)
    linhas = _mesclar_linhas(anteriores, linhas)
    linhas.sort(key=lambda linha: str(linha.get("place_id") or ""))

    resumo = {
        "gerado_em": now_iso(),
        "dataset": str(dataset_dir),
        "lugares_com_site": len(lugares),
        "sites_processados": len(grupos),
        "sites_em_cache": sum(1 for resultado in resultados if resultado["usou_cache"]),
        "com_email": sum(1 for linha in linhas if linha.get("email_principal")),
        "com_rede": sum(1 for linha in linhas if linha.get("redes")),
        "sites_com_erro": sum(1 for resultado in resultados if resultado.get("erro")),
        "sites_sociais": sum(1 for resultado in resultados if resultado.get("social")),
        "ttl_dias": ttl_dias,
    }
    _materializar(dataset_dir, linhas, lugares_por_pid, resumo)
    return resumo


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def _parse_args(argv=None):
    """Argumentos da linha de comando do enriquecedor."""
    parser = argparse.ArgumentParser(
        description="Enriquece contatos a partir dos sites de um dataset (cache SQLite)."
    )
    parser.add_argument(
        "--out", type=Path, required=True,
        help="Pasta do dataset de entrada/saída (ex.: out/batch-SP-pizzaria-v2).",
    )
    parser.add_argument("--workers", type=int, default=8, help="Threads simultâneas (padrão: 8).")
    parser.add_argument(
        "--max-sites", type=int, default=0, help="Limita sites distintos (0 = todos)."
    )
    parser.add_argument(
        "--somente-sem-email", action="store_true",
        help="Pula lugares que já têm e-mail no cache.",
    )
    parser.add_argument("--refazer", action="store_true", help="Ignora o cache e busca de novo.")
    parser.add_argument("--ttl-dias", type=int, default=90, help="Validade do cache em dias.")
    parser.add_argument(
        "--max-paginas", type=int, default=5,
        help="Máximo de páginas por site, incluindo a homepage.",
    )
    parser.add_argument(
        "--place-ids-arquivo", type=Path, default=None,
        help="Arquivo com um place_id por linha: enriquece so esses lugares.",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Lista os sites que seriam processados, sem buscar nem escrever.",
    )
    return parser.parse_args(argv)


def _dry_run(dataset_dir: Path, max_sites: int, place_ids: set[str] | None = None) -> int:
    """Lista o trabalho planejado sem instanciar fetcher nem escrever arquivos."""
    try:
        scan = scan_dataset(dataset_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    lugares = _lugares_com_site(_so_escolhidos(scan.places, place_ids))
    grupos = _agrupar(lugares)
    if max_sites and int(max_sites) > 0:
        grupos = grupos[: int(max_sites)]
    print(f"[dry-run] dataset: {dataset_dir}")
    print(
        f"[dry-run] {len(lugares)} lugar(es) com site; "
        f"{len(grupos)} site(s) distinto(s) selecionado(s)"
    )
    for chave, grupo in grupos:
        tipo = _tipo_social(chave)
        marca = f" [social: {tipo}, sem fetch]" if tipo else ""
        print(f"[dry-run] {chave} ({len(grupo)} lugar(es)){marca}")
    return 0


def main(argv=None) -> int:
    """Ponto de entrada do CLI; devolve 0 em sucesso e 1 em erro."""
    args = _parse_args(argv)
    dataset_dir = Path(args.out)
    if not dataset_dir.is_dir():
        print(f"erro: dataset inexistente: {dataset_dir}", file=sys.stderr)
        return 1
    place_ids = None
    if args.place_ids_arquivo is not None:
        try:
            place_ids = ler_place_ids(args.place_ids_arquivo)
        except OSError as exc:
            print(f"erro: {exc}", file=sys.stderr)
            return 1
    if args.dry_run:
        return _dry_run(dataset_dir, args.max_sites, place_ids)
    try:
        resumo = enriquecer(
            dataset_dir,
            workers=args.workers,
            max_sites=args.max_sites,
            somente_sem_email=args.somente_sem_email,
            refazer=args.refazer,
            ttl_dias=args.ttl_dias,
            max_paginas=args.max_paginas,
            place_ids=place_ids,
        )
    except (FileNotFoundError, ValueError, RuntimeError, OSError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    print(
        f"contatos: {resumo['com_email']} com e-mail, {resumo['com_rede']} com rede; "
        f"sidecar em {dataset_dir / ARQUIVO_JSONL}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
