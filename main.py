#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Google Maps Scraper - coleta por estado/cidade (VEX Maps Extractor).

Fluxo:
  1. escolhe a UF (estados.json)
  2. escolhe o municipio (municipios.json)
  3. abre o Google Maps no Chrome real via CDP (:9222)
  4. rola a lista e intercepta /search?tbm=map
  5. extrai os lugares do JSON e abre o detalhe de cada um (/maps/preview/place)
  6. grava tudo em out/<UF>-<cidade>-<data>/

Uso interativo:
    python main.py

Uso direto (sem menus):
    python main.py --uf SP --cidade Campinas --termo pizzaria --scrolls 6 --detalhes 20

Observacoes:
  - Nao rode `playwright install`: o browser e o Chrome real do sistema.
  - O perfil dedicado (C:\\chrome-bot-profile) mantem a sessao do Maps viva.
  - Se ja houver um Chrome com CDP na porta, o script apenas se conecta a ele.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from contextlib import AbstractContextManager
from datetime import datetime
from pathlib import Path

try:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    print("Falta o Playwright. Rode: python -m pip install playwright")
    raise SystemExit(1)


BASE_DIR = Path(__file__).resolve().parent
ESTADOS_PATH = BASE_DIR / "estados.json"
MUNICIPIOS_PATH = BASE_DIR / "municipios.json"
OUT_DIR = BASE_DIR / "out"

CHROME = os.environ.get(
    "MAPS_CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe"
)
CHROME_FALLBACKS = [
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    str(Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe"),
]
PROFILE = os.environ.get("MAPS_PROFILE", r"C:\chrome-bot-profile")
PORT = int(os.environ.get("MAPS_PORT", "9222"))

CARD_SELECTOR = "a.hfpxzc"
FEED_SELECTOR = 'div[role="feed"]'
SCROLL_MAX = 60  # teto de seguranca quando --scrolls 0 (ate o fim da lista)
HEX_ID_RE = re.compile(r"0x[0-9a-fA-F]+:0x[0-9a-fA-F]+")

# Evita erro de encoding em console antigo.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ---------------------------------------------------------------------------
# utilidades
# ---------------------------------------------------------------------------


def load_json(path: Path):
    with path.open("r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def write_json(path: Path, data, indent: int | None = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=indent)
    path.write_text(text, encoding="utf-8")


def norm(text: str | None) -> str:
    """Minusculas e sem acento, para comparar nomes digitados."""
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).casefold().strip()


def slug(text: str) -> str:
    base = norm(text)
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
    return base or "cidade"


def uf_of(municipio: dict) -> str | None:
    micro = (municipio.get("microrregiao") or {}).get("mesorregiao") or {}
    sigla = (micro.get("UF") or {}).get("sigla")
    if sigla:
        return sigla
    imediata = municipio.get("regiao-imediata") or {}
    intermediaria = imediata.get("regiao-intermediaria") or {}
    return (intermediaria.get("UF") or {}).get("sigla")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        value = input(f"{prompt}{suffix}: ").strip()
    except EOFError:
        value = ""
    return value or default


def ask_int(prompt: str, default: int, minimum: int = 0) -> int:
    while True:
        raw = ask(prompt, str(default))
        try:
            value = int(raw)
        except ValueError:
            print("  digite um numero inteiro")
            continue
        if value < minimum:
            print(f"  minimo: {minimum}")
            continue
        return value


def detalhes_label(max_detalhes: int) -> str:
    if max_detalhes < 0:
        return "nenhum"
    return "todos" if max_detalhes == 0 else str(max_detalhes)


def resolve_uf(estados: list[dict], raw: str) -> dict | None:
    raw_n = norm(raw)
    for estado in estados:
        if raw_n in (norm(estado["sigla"]), norm(estado["nome"]), str(estado["id"])):
            return estado
    return None


def choose_state(estados: list[dict]) -> dict:
    ordered = sorted(estados, key=lambda e: e["nome"])
    print("\nEstados:")
    for i, estado in enumerate(ordered, 1):
        print(f"  [{i:2d}] {estado['sigla']}  {estado['nome']} ({estado['regiao']['nome']})")
    while True:
        raw = input("\nEscolha o estado (numero, sigla ou nome): ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(ordered):
            return ordered[int(raw) - 1]
        estado = resolve_uf(ordered, raw)
        if estado:
            return estado
        print("  estado invalido, tente de novo")


def print_columns(itens: list[str], largura: int = 118) -> None:
    if not itens:
        return
    col = max(len(item) for item in itens) + 2
    por_linha = max(1, largura // col)
    linhas = -(-len(itens) // por_linha)
    for r in range(linhas):
        print("".join(itens[c * linhas + r].ljust(col)
                      for c in range(por_linha) if c * linhas + r < len(itens)).rstrip())


def choose_cities(cidades: list[dict], uf: str) -> list[dict]:
    """Lista todos os municipios numerados. 0 = todos; '3,17,40' = varios."""
    ordered = sorted(cidades, key=lambda c: norm(c["nome"]))
    larg = len(str(len(ordered)))
    print(f"\nMunicipios de {uf}:")
    print_columns([f"[{i:>{larg}}] {c['nome'][:24]}" for i, c in enumerate(ordered, 1)])
    print(f"\n  [{0:>{larg}}] TODOS os {len(ordered)} municipios de {uf}")
    while True:
        raw = input(
            "\nEscolha (numero, varios separados por virgula, nome, ou 0 = todos): "
        ).strip()
        if raw == "0":
            return ordered
        partes = [x.strip() for x in raw.split(",") if x.strip()]
        if partes and all(x.isdigit() for x in partes):
            if all(1 <= int(x) <= len(ordered) for x in partes):
                return [ordered[int(x) - 1] for x in dict.fromkeys(partes)]
            print(f"  numeros validos: 1 a {len(ordered)} (ou 0)")
            continue
        if not raw:
            continue
        exatos = [c for c in ordered if norm(c["nome"]) == norm(raw)]
        matches = exatos or [c for c in ordered if norm(raw) in norm(c["nome"])]
        if len(matches) == 1:
            print(f"  cidade: {matches[0]['nome']} ({uf})")
            return matches
        if not matches:
            print("  nenhum municipio com esse nome")
        else:
            print("  varios municipios com esse nome: "
                  + ", ".join(f"[{ordered.index(c) + 1}] {c['nome']}" for c in matches[:20]))


# ---------------------------------------------------------------------------
# Chrome / CDP
# ---------------------------------------------------------------------------


def cdp_version(port: int, timeout: float = 1.0) -> dict | None:
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/json/version", timeout=timeout
        ) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except Exception:
        return None


def wait_cdp(port: int, timeout: float = 30.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        version = cdp_version(port, 0.5)
        if version:
            return version
        time.sleep(0.25)
    raise RuntimeError(
        f"CDP nao subiu em 127.0.0.1:{port}. "
        "Feche o perfil C:\\chrome-bot-profile se ele ja estiver aberto sem CDP."
    )


def find_chrome(preferred: str) -> str:
    for candidate in [preferred, *CHROME_FALLBACKS]:
        if candidate and Path(candidate).exists():
            return candidate
    raise RuntimeError(
        "Chrome nao encontrado. Passe o caminho com --chrome "
        r'("C:\Program Files\Google\Chrome\Application\chrome.exe").'
    )


def chrome_args(chrome: str, profile: str, port: int) -> list[str]:
    """Argumentos do Chrome do bot (sem repeticao).

    As flags de crash/restore evitam que o perfil reabra abas antigas e
    escondem o balao de "restaurar paginas" ao iniciar.
    """
    return [
        chrome,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-session-crashed-bubble",
        "--hide-crash-restore-bubble",
        "--disable-blink-features=AutomationControlled",
        "--disable-features=IsolateOrigins,site-per-process",
        "--lang=pt-BR",
        "--window-size=1440,900",
        "about:blank",
    ]


def _aba_vazia(page) -> bool:
    try:
        return (page.url or "about:blank") in ("about:blank", "chrome://newtab/")
    except Exception:
        return False


def _fechar_abas(context, manter, so_vazias: bool) -> int:
    """Fecha as abas do contexto, exceto ``manter``; devolve quantas fechou."""
    fechadas = 0
    for aba in list(context.pages):
        if aba is manter or (so_vazias and not _aba_vazia(aba)):
            continue
        try:
            aba.close()
            fechadas += 1
        except Exception:
            pass
    return fechadas


class BrowserSession(AbstractContextManager):
    def __init__(self, chrome: str, profile: str, port: int, keep_open: bool = False):
        self.chrome = chrome
        self.profile = profile
        self.port = port
        self.keep_open = keep_open
        self.launched = False
        self.proc: subprocess.Popen | None = None
        self.pw = None
        self.browser = None
        self.context = None
        self.page = None

    def __enter__(self):
        from maps_v2.util import exigir_rede

        exigir_rede("abrir/conectar o Chrome")
        version = cdp_version(self.port)
        if version:
            print(f"• Chrome ja esta na porta {self.port} - conectando sem abrir outro")
        else:
            chrome = find_chrome(self.chrome)
            Path(self.profile).mkdir(parents=True, exist_ok=True)
            args = chrome_args(chrome, self.profile, self.port)
            print(f"• Abrindo Chrome (perfil {self.profile})...")
            self.proc = subprocess.Popen(
                args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            self.launched = True
            version = wait_cdp(self.port)
            print(f"• CDP pronto: {version.get('Browser', 'Chrome')}")

        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.connect_over_cdp(
            f"http://127.0.0.1:{self.port}", timeout=30_000
        )
        self.context = (
            self.browser.contexts[0] if self.browser.contexts else self.browser.new_context()
        )
        if self.launched:
            # O Chrome abre com about:blank (chrome_args): reaproveita essa aba
            # em vez de criar outra e descarta as restauradas pelo perfil.
            paginas = list(self.context.pages)
            if paginas and _aba_vazia(paginas[0]):
                self.page = paginas[0]
            else:
                self.page = self.context.new_page()
            _fechar_abas(self.context, manter=self.page, so_vazias=False)
        else:
            # Chrome ja aberto na porta: abre a propria aba PRIMEIRO (fechar a
            # ultima aba encerraria o Chrome) e so entao fecha as about:blank
            # que execucoes interrompidas deixaram. Abas com conteudo ficam.
            self.page = self.context.new_page()
            _fechar_abas(self.context, manter=self.page, so_vazias=True)
        self.page.set_default_timeout(15_000)
        return self.page

    def __exit__(self, exc_type, exc, tb):
        # Se apenas nos conectamos a um Chrome existente, fecha somente a aba
        # que esta sessao criou (as abas do usuario ficam abertas).
        if not self.launched and self.page:
            try:
                self.page.close()
            except Exception:
                pass
        # Fecha o Chrome pelo CDP para ele sair limpo (exit_type != Crashed).
        if self.launched and not self.keep_open and self.browser:
            try:
                self.browser.close()
            except Exception:
                pass
        try:
            if self.pw:
                self.pw.stop()
        except Exception:
            pass
        if self.launched and not self.keep_open and self.proc:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        return False


# ---------------------------------------------------------------------------
# parsing do JSON interno do Maps
# ---------------------------------------------------------------------------


def decode_payload(body: bytes):
    """Decodifica as duas formas de resposta do Maps:

    A) ``)]}'`` + JSON array                   -> busca inicial
    B) ``{"c":0,"d":")]}'[...]",...}/*""*/``  -> lotes paginados do scroll

    O formato B embrulha o payload real (string) em ``d`` e ainda deixa
    ``/*""*/`` sobrando no fim do corpo, o que quebra ``json.loads``.
    """
    text = body.decode("utf-8", errors="replace").lstrip("\ufeff \r\n\t")
    if text.startswith(")]}'"):
        text = text[4:].lstrip("\r\n")
    if not text:
        raise ValueError("resposta vazia")

    # raw_decode aceita lixo depois do JSON (o /*""*/ final)
    payload, _ = json.JSONDecoder().raw_decode(text)
    if isinstance(payload, dict) and isinstance(payload.get("d"), str):
        return decode_payload(payload["d"].encode("utf-8"))
    return payload


def pid_from_url(url: str) -> str | None:
    match = HEX_ID_RE.search(urllib.parse.unquote(url))
    return match.group(0) if match else None


def safe_pid(pid: str) -> str:
    return re.sub(r"[^0-9A-Za-z]+", "_", pid).strip("_")


def get_path(node, *path):
    current = node
    for key in path:
        try:
            current = current[key]
        except (IndexError, KeyError, TypeError):
            return None
    return current


def is_place_seed(seed) -> bool:
    return (
        isinstance(seed, list)
        and len(seed) > 90
        and isinstance(get_path(seed, 10), str)
        and bool(HEX_ID_RE.fullmatch(seed[10]))
        and isinstance(get_path(seed, 11), str)
        and bool(seed[11].strip())
    )


def seed_of_entry(entry, depth: int = 0):
    """Item organico da busca: [None, [..260 campos..]]."""
    if depth > 2 or not isinstance(entry, list):
        return None
    if len(entry) >= 2 and is_place_seed(entry[1]):
        return entry[1]
    for child in entry[:2]:
        seed = seed_of_entry(child, depth + 1)
        if seed:
            return seed
    return None


def score_results_list(node) -> int:
    if not isinstance(node, list):
        return 0
    return sum(1 for entry in node[:60] if seed_of_entry(entry))


def find_results_list(payload):
    """A lista de resultados costuma ficar em payload[64], mas o indice muda."""
    best = (0, None, None)  # (score, indice, lista)
    for index, child in enumerate(payload):
        if not isinstance(child, list):
            continue
        score = score_results_list(child)
        if score and (score > best[0] or (score == best[0] and index == 64)):
            best = (score, index, child)
    if best[1] is not None:
        return best[2], best[1]

    # fallback: procura um nivel abaixo (layout com wrapper)
    for index, child in enumerate(payload):
        if not isinstance(child, list):
            continue
        for sub_index, sub in enumerate(child):
            if not isinstance(sub, list):
                continue
            score = score_results_list(sub)
            if score > best[0]:
                best = (score, f"{index}/{sub_index}", sub)
    return best[2], best[1]


def place_from_seed(seed: dict, lote: int, posicao: int) -> dict | None:
    pid = get_path(seed, 10)
    nome = (get_path(seed, 11) or "").strip()
    if not pid or not nome:
        return None

    categorias = [c for c in (get_path(seed, 13) or []) if isinstance(c, str)]
    endereco = get_path(seed, 39)
    if not isinstance(endereco, str) or not endereco.strip():
        partes = [p for p in (get_path(seed, 2) or []) if isinstance(p, str) and p.strip()]
        endereco = ", ".join(partes) if partes else None

    coords = get_path(seed, 9)
    lat = lng = None
    if isinstance(coords, list) and len(coords) >= 4:
        if isinstance(coords[2], (int, float)) and isinstance(coords[3], (int, float)):
            lat, lng = coords[2], coords[3]

    chij = get_path(seed, 78)
    if not isinstance(chij, str) or not chij.startswith("ChIJ"):
        chij = get_path(seed, 227, 0, 4)
    if not isinstance(chij, str) or not chij.startswith("ChIJ"):
        chij = None

    nota = get_path(seed, 4, 7)
    if not isinstance(nota, (int, float)):
        nota = None
    avaliacoes = get_path(seed, 4, 8)
    if not isinstance(avaliacoes, int):
        avaliacoes = None

    telefone = get_path(seed, 178, 0, 0)
    if not isinstance(telefone, str) or not telefone.strip():
        telefone = None
    whatsapp = get_path(seed, 46, 0, 0)
    if not isinstance(whatsapp, str) or not whatsapp.startswith("http"):
        whatsapp = None
    site = get_path(seed, 7, 0)
    if not isinstance(site, str) or not site.startswith("http"):
        site = None
    foto = get_path(seed, 37, 0, 0, 6, 0)
    if not isinstance(foto, str) or not foto.startswith("http"):
        foto = None

    url_place = (
        f"https://www.google.com/maps/place/?q=place_id:{chij}" if chij else None
    )
    if chij:
        url_detalhe = (
            "https://www.google.com/maps/search/?api=1&query="
            + urllib.parse.quote_plus(nome)
            + "&query_place_id="
            + chij
            + "&hl=pt-BR&gl=br"
        )
    else:
        url_detalhe = url_place

    return {
        "ordem": None,
        "nome": nome,
        "place_id": pid,
        "place_id_url": chij,
        "url_maps": url_place,
        "url_detalhe": url_detalhe,
        "coordenadas": {"lat": lat, "lng": lng} if lat is not None else None,
        "categoria": categorias[0] if categorias else None,
        "categorias": categorias or None,
        "nota": nota,
        "avaliacoes": avaliacoes,
        "endereco": endereco,
        "bairro": get_path(seed, 14),
        "telefone": telefone,
        "whatsapp": whatsapp,
        "site": site,
        "foto": foto,
        "origem": {"lote": lote, "posicao": posicao},
        "detalhe": None,
    }


def extrair_lugares(payload, lote: int) -> list[dict]:
    container, _ = find_results_list(payload)
    if not container:
        return []
    places = []
    for posicao, entry in enumerate(container):
        seed = seed_of_entry(entry)
        if not seed:
            continue
        place = place_from_seed(seed, lote, posicao)
        if place:
            places.append(place)
    return places


# ---------------------------------------------------------------------------
# scraper
# ---------------------------------------------------------------------------


class MapsScraper:
    def __init__(
        self,
        page,
        run_dir: Path,
        uf: str,
        cidade: str,
        termo: str,
        scrolls: int,
        max_detalhes: int,
        debug: bool = False,
    ):
        self.page = page
        self.run_dir = run_dir
        self.uf = uf
        self.cidade = cidade
        self.termo = termo
        self.scrolls = max(0, scrolls)
        # -1 = nao abrir nenhum detalhe (--sem-detalhes); 0 = todos
        self.max_detalhes = max(-1, max_detalhes)
        self.debug = debug

        self.search_url = ""
        self.search_lotes: list[dict] = []
        self.search_urls: set[str] = set()
        self.details: dict[str, dict] = {}
        self.entries: list[dict] = []
        self.collect_search = True
        self._started = now_iso()
        self._finished: str | None = None
        self._warnings: list[str] = []

    # -- respostas de rede ---------------------------------------------------

    def attach(self) -> None:
        self.page.on("response", self._on_response)

    def _on_response(self, resp) -> None:
        try:
            url = resp.url
            if self.collect_search and "tbm=map" in url and "/search" in url:
                if url in self.search_urls:
                    return
                payload = decode_payload(resp.body())
                self.search_urls.add(url)
                self.search_lotes.append(
                    {"numero": len(self.search_lotes) + 1, "url": url, "payload": payload}
                )
                print(f"  [busca] lote {len(self.search_lotes)} capturado")
            elif "/maps/preview/place" in url:
                pid = pid_from_url(url)
                if not pid or pid in self.details:
                    return
                payload = decode_payload(resp.body())
                self.details[pid] = {"url": url, "payload": payload, "capturado_em": now_iso()}
                print(f"  [detalhe] {pid}")
        except Exception as exc:
            if self.debug:
                print(f"  [resp] ignorada ({exc})")

    # -- pagina de busca -----------------------------------------------------

    def _dismiss_overlays(self) -> None:
        labels = ["Aceitar tudo", "Aceito", "Concordo", "Aceitar todos", "Entendi", "Fechar"]
        for label in labels:
            try:
                button = self.page.get_by_role("button", name=label, exact=False).first
                if button.count() and button.is_visible():
                    button.click(timeout=2500)
                    self.page.wait_for_timeout(600)
                    print(f"  popup fechado: {label}")
                    return
            except Exception:
                continue

    def _feed_visible(self) -> bool:
        try:
            feed = self.page.locator(FEED_SELECTOR).first
            return feed.count() > 0 and feed.is_visible()
        except Exception:
            return False

    def _at_end_of_list(self) -> bool:
        try:
            return self.page.get_by_text(re.compile("fim da lista", re.I)).count() > 0
        except Exception:
            return False

    def _goto_search(self, wait_feed: bool = True) -> bool:
        print(f"\n→ {self.search_url}")
        self.page.goto(self.search_url, wait_until="domcontentloaded", timeout=60_000)
        self._dismiss_overlays()
        if not wait_feed:
            return True
        try:
            self.page.wait_for_selector(FEED_SELECTOR, timeout=25_000)
            return True
        except PlaywrightTimeoutError:
            return False

    def _wait_cards_stable(self, timeout: float = 10.0, quiet: float = 1.6) -> int:
        """Espera a lista parar de crescer (o Maps renderiza em ondas)."""
        last = -1
        stable_since = time.monotonic()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                count = self.page.locator(CARD_SELECTOR).count()
            except Exception:
                count = last
            if count != last:
                last = count
                stable_since = time.monotonic()
            elif time.monotonic() - stable_since >= quiet:
                break
            self.page.wait_for_timeout(250)
        return max(0, last)

    def _scroll(self) -> None:
        total_cards = self._wait_cards_stable(timeout=12)
        print(f"  lista inicial: {total_cards} card(s)")
        limite = self.scrolls or SCROLL_MAX
        parado = 0
        for i in range(limite):
            try:
                self.page.eval_on_selector(
                    FEED_SELECTOR, "el => el.scrollBy(0, el.scrollHeight)"
                )
            except Exception:
                break
            self.page.wait_for_timeout(1200)
            antes, total_cards = total_cards, self._wait_cards_stable(timeout=8)
            print(
                f"  scroll {i + 1}{'/' + str(self.scrolls) if self.scrolls else ''} - "
                f"{total_cards} card(s), {len(self.search_lotes)} lote(s)"
            )
            if self._at_end_of_list():
                print("  fim da lista")
                break
            parado = parado + 1 if total_cards <= antes else 0
            if parado >= 3:
                print("  a lista parou de crescer")
                break

    def _save_debug(self, motivo: str) -> None:
        debug_dir = self.run_dir / "debug"
        debug_dir.mkdir(parents=True, exist_ok=True)
        try:
            (debug_dir / "pagina.html").write_text(
                self.page.content(), encoding="utf-8", errors="replace"
            )
        except Exception:
            pass
        try:
            self.page.screenshot(path=str(debug_dir / "pagina.png"), full_page=False)
        except Exception:
            pass
        write_json(debug_dir / "info.json", {"motivo": motivo, "url": self.page.url})

    # -- lugares -------------------------------------------------------------

    def _places_from_lotes(self) -> list[dict]:
        found: list[dict] = []
        seen: set[str] = set()
        for lote in self.search_lotes:
            try:
                places = extrair_lugares(lote["payload"], lote["numero"])
            except Exception as exc:
                self._warnings.append(f"Falha ao interpretar lote {lote['numero']}: {exc}")
                continue
            for place in places:
                key = place["place_id"]
                if key in seen:
                    continue
                seen.add(key)
                found.append(place)
        if found:
            print(f"• {len(found)} lugar(es) extraidos do(s) JSON(s) de busca")
        return found

    def _cards_by_pid(self) -> dict[str, dict]:
        cards = {}
        try:
            total = self.page.locator(CARD_SELECTOR).count()
        except Exception:
            return cards
        for i in range(total):
            card = self.page.locator(CARD_SELECTOR).nth(i)
            try:
                href = card.get_attribute("href") or ""
            except Exception:
                href = ""
            pid = pid_from_url(href) if href else None
            if not pid:
                continue
            try:
                nome = (card.get_attribute("aria-label") or "").strip()
            except Exception:
                nome = ""
            cards.setdefault(pid, {"href": href, "nome": nome})
        return cards

    def _places_from_dom(self) -> list[dict]:
        places = []
        for i, (pid, card) in enumerate(self._cards_by_pid().items(), 1):
            places.append(
                {
                    "ordem": i,
                    "nome": card.get("nome") or None,
                    "place_id": pid,
                    "place_id_url": None,
                    "url_maps": card.get("href") or None,
                    "url_detalhe": card.get("href") or None,
                    "coordenadas": None,
                    "categoria": None,
                    "categorias": None,
                    "nota": None,
                    "avaliacoes": None,
                    "endereco": None,
                    "bairro": None,
                    "telefone": None,
                    "whatsapp": None,
                    "site": None,
                    "foto": None,
                    "origem": {"dom": True},
                    "detalhe": None,
                }
            )
        return places

    def _single_place_entry(self) -> list[dict]:
        """Fallback: a busca abriu direto o painel de um unico lugar."""
        pid = next(iter(self.details), None) or pid_from_url(self.page.url)
        if not pid:
            return []
        dom = self._read_detail_panel(self.page)
        entry = {
            "ordem": 1,
            "nome": dom.get("nome"),
            "place_id": pid,
            "place_id_url": None,
            "url_maps": self.page.url,
            "url_detalhe": None,
            "coordenadas": None,
            "categoria": dom.get("categoria"),
            "categorias": None,
            "nota": dom.get("nota"),
            "avaliacoes": dom.get("avaliacoes"),
            "endereco": dom.get("endereco"),
            "bairro": None,
            "telefone": dom.get("telefone"),
            "whatsapp": None,
            "site": dom.get("site"),
            "foto": None,
            "origem": {"unico": True},
            "detalhe": self._dump_place(pid),
        }
        return [entry]

    # -- painel de detalhe ---------------------------------------------------

    def _read_detail_panel(self, page) -> dict:
        def text_of(selector: str, timeout: int = 1500) -> str | None:
            try:
                loc = page.locator(selector).first
                if loc.count() and loc.is_visible():
                    value = loc.inner_text(timeout=timeout).strip()
                    return value or None
            except Exception:
                pass
            return None

        def attr_of(selector: str, attr: str) -> str | None:
            try:
                loc = page.locator(selector).first
                if loc.count():
                    value = (loc.get_attribute(attr) or "").strip()
                    return value or None
            except Exception:
                pass
            return None

        data: dict = {}
        data["nome"] = text_of("h1.DUwDvf") or text_of('div[role="main"] h1')
        data["categoria"] = text_of("button.DkEaL") or text_of(
            'button[jsaction*="category"]'
        )

        endereco = attr_of('button[data-item-id="address"]', "aria-label")
        if endereco:
            data["endereco"] = re.sub(r"^Endere[cç]o:\s*", "", endereco, flags=re.I)

        telefone = attr_of('button[data-item-id^="phone:tel:"]', "aria-label")
        if telefone:
            data["telefone"] = re.sub(r"^Telefone:\s*", "", telefone, flags=re.I)

        data["site"] = attr_of('a[data-item-id="authority"]', "href")

        f7 = text_of("div.F7nice")
        if f7:
            nota = re.search(r"\d+[.,]\d+|\d+", f7)
            if nota:
                data["nota"] = nota.group(0).replace(",", ".")
            avaliacoes = re.search(r"\(([\d.,]+)\)", f7)
            if avaliacoes:
                data["avaliacoes"] = avaliacoes.group(1).replace(".", "").replace(",", "")
        return {k: v for k, v in data.items() if v}

    def _dump_place(self, pid: str) -> str | None:
        item = self.details.get(pid)
        if not item:
            return None
        filename = f"{safe_pid(pid)}.json"
        path = self.run_dir / "places" / filename
        if not path.exists():
            write_json(path, item["payload"], indent=None)
        return f"places/{filename}"

    def _collect_details(self, entries: list[dict]) -> None:
        detail_page = self.page.context.new_page()
        detail_page.set_default_timeout(15_000)
        detail_page.on("response", self._on_response)
        try:
            for i, entry in enumerate(entries, 1):
                url = entry.get("url_detalhe")
                pid = entry.get("place_id")
                if not url:
                    self._warnings.append(f"Sem URL de detalhe: {entry.get('nome')}")
                    continue
                if entry.get("detalhe") and pid in self.details:
                    continue

                print(f"  abrindo {i}/{len(entries)}: {entry.get('nome') or pid}")
                before = len(self.details)
                try:
                    detail_page.goto(url, wait_until="domcontentloaded", timeout=60_000)
                except PlaywrightTimeoutError:
                    print("    ! timeout ao abrir o lugar")
                    continue

                deadline = time.monotonic() + 12
                while time.monotonic() < deadline and len(self.details) <= before:
                    detail_page.wait_for_timeout(250)
                try:
                    detail_page.wait_for_selector("h1", timeout=4000)
                except PlaywrightTimeoutError:
                    pass
                detail_page.wait_for_timeout(500)

                dom = self._read_detail_panel(detail_page)
                new_pid = next(reversed(self.details)) if len(self.details) > before else None
                # prefere o id que pedimos; o preview pode chegar fora de ordem
                final_pid = pid if pid and pid in self.details else (new_pid or pid)

                for key, value in dom.items():
                    if value and not entry.get(key):
                        entry[key] = value
                if final_pid:
                    entry["place_id"] = final_pid
                    entry["detalhe"] = self._dump_place(final_pid)
                if not new_pid:
                    print("    ! resposta de detalhe nao capturada")
                    self._warnings.append(
                        f"Detalhe nao capturado: {entry.get('nome') or pid}"
                    )
                elif not dom:
                    print("    (HTML do painel nao lido, JSON salvo mesmo assim)")
                detail_page.wait_for_timeout(400)
        finally:
            try:
                detail_page.close()
            except Exception:
                pass

    # -- execucao ------------------------------------------------------------

    def run(self) -> None:
        query = f"{self.termo} em {self.cidade}, {self.uf}, Brasil"
        self.search_url = (
            "https://www.google.com/maps/search/"
            + urllib.parse.quote_plus(query)
            + "?hl=pt-BR&gl=br"
        )

        (self.run_dir / "search").mkdir(parents=True, exist_ok=True)
        (self.run_dir / "places").mkdir(parents=True, exist_ok=True)
        self.attach()
        self._started = now_iso()

        try:
            if not self._goto_search(wait_feed=True):
                print("  a lista (div[role=feed]) nao apareceu.")
                self._save_debug("feed ausente")
                self.page.wait_for_timeout(2500)
                self.collect_search = False
                self.entries = self._single_place_entry()
                if not self.entries:
                    self._warnings.append(
                        "Nenhuma lista de resultados e nenhum detalhe capturados."
                    )
                    print("  nada capturado. Veja out/.../debug/pagina.png")
                return

            self._scroll()
            # deixa o ultimo lote em voo chegar antes de parar de escutar
            self.page.wait_for_timeout(1200)
            self.collect_search = False

            places = self._places_from_lotes()
            if places:
                cards = self._cards_by_pid()
                for place in places:
                    card = cards.get(place["place_id"])
                    if card:
                        if not place.get("nome"):
                            place["nome"] = card.get("nome")
                        if not place.get("url_detalhe"):
                            place["url_detalhe"] = card.get("href")
                self.entries = places
            else:
                print("  ! nenhum lugar extraido do JSON; usando os cards do DOM")
                self._warnings.append(
                    "Parse do JSON de busca falhou; indice veio do DOM."
                )
                self.entries = self._places_from_dom()
                if not self.entries:
                    self.entries = self._single_place_entry()

            for i, entry in enumerate(self.entries, 1):
                entry["ordem"] = i

            if not self.entries:
                self._warnings.append("Nenhum lugar encontrado.")
                self._save_debug("sem lugares")
                return

            print(f"• {len(self.entries)} lugar(es) no indice")
            if self.max_detalhes < 0:
                total_details = 0
            elif self.max_detalhes == 0:
                total_details = len(self.entries)
            else:
                total_details = min(len(self.entries), self.max_detalhes)
            if total_details:
                print(f"• Abrindo detalhe de {total_details} lugar(es)\n")
                self._collect_details(self.entries[:total_details])
            else:
                print("• Sem abrir detalhes (use --detalhes 0 para abrir todos)")

        except KeyboardInterrupt:
            self._warnings.append("Interrompido pelo usuario (Ctrl+C).")
            print("\n! interrompido - salvando o que ja foi coletado")
        except Exception as exc:
            self._warnings.append(f"Erro inesperado: {exc}")
            print(f"\n! erro: {exc}")
            self._save_debug("erro inesperado")
            raise
        finally:
            self._finished = now_iso()
            self.save()

    # -- saida ---------------------------------------------------------------

    def save(self) -> None:
        search_dir = self.run_dir / "search"
        search_dir.mkdir(parents=True, exist_ok=True)
        manifest = []
        for i, lote in enumerate(self.search_lotes, 1):
            filename = f"lote_{i:03d}.json"
            write_json(search_dir / filename, lote["payload"], indent=None)
            manifest.append({"lote": i, "arquivo": f"search/{filename}", "url": lote["url"]})
        write_json(search_dir / "lotes.json", manifest)

        places_manifest = []
        for pid, item in self.details.items():
            filename = f"{safe_pid(pid)}.json"
            self._dump_place(pid)
            places_manifest.append(
                {
                    "place_id": pid,
                    "arquivo": f"places/{filename}",
                    "url": item["url"],
                    "capturado_em": item.get("capturado_em"),
                }
            )
        write_json(self.run_dir / "places" / "_manifest.json", places_manifest)

        index = {
            "estado": self.uf,
            "cidade": self.cidade,
            "termo": self.termo,
            "consulta": f"{self.termo} em {self.cidade}, {self.uf}, Brasil",
            "url_busca": self.search_url,
            "gerado_em": now_iso(),
            "total_lugares": len(self.entries),
            "lugares": self.entries,
        }
        write_json(self.run_dir / "index.json", index)

        run_info = {
            "iniciado_em": self._started,
            "finalizado_em": self._finished or now_iso(),
            "estado": self.uf,
            "cidade": self.cidade,
            "termo": self.termo,
            "url_busca": self.search_url,
            "scrolls": self.scrolls,
            "max_detalhes": self.max_detalhes,
            "detalhes": detalhes_label(self.max_detalhes),
            "lotes_capturados": len(self.search_lotes),
            "detalhes_capturados": len(self.details),
            "lugares_indexados": len(self.entries),
            "avisos": self._warnings,
            "saida": str(self.run_dir),
        }
        write_json(self.run_dir / "run.json", run_info)

        print("\n• Saida:")
        print(f"  {self.run_dir}")
        print(
            f"  {len(self.search_lotes)} lote(s) de busca, "
            f"{len(self.details)} detalhe(s), {len(self.entries)} lugar(es) no indice"
        )
        for warning in self._warnings:
            print(f"  ! {warning}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Coleta Google Maps por estado/cidade via CDP + Playwright."
    )
    parser.add_argument("--uf", help="UF (sigla, nome ou id IBGE). Sem isso, abre o menu.")
    parser.add_argument("--cidade", help="Municipio. Sem isso, abre o menu.")
    parser.add_argument("--termo", default=None, help='Termo de busca (padrao: "pizzaria").')
    parser.add_argument(
        "--scrolls",
        type=int,
        default=None,
        help="Limite de rodadas de scroll (padrao: 0 = ate o fim da lista).",
    )
    parser.add_argument(
        "--detalhes",
        type=int,
        default=None,
        help="Abre a pagina de N lugares para completar campos que faltaram; 0 = todos "
        "(padrao: nenhum, a busca ja traz telefone/site/nota).",
    )
    parser.add_argument(
        "--sem-detalhes",
        action="store_true",
        help="Nao abre nenhum detalhe; so captura os lotes da busca.",
    )
    parser.add_argument("--out", type=Path, default=OUT_DIR, help="Pasta base de saida.")
    parser.add_argument("--chrome", default=CHROME, help="Caminho do chrome.exe.")
    parser.add_argument("--profile", default=PROFILE, help="Perfil dedicado do Chrome.")
    parser.add_argument("--port", type=int, default=PORT, help="Porta CDP (padrao: 9222).")
    parser.add_argument(
        "--manter-chrome",
        action="store_true",
        help="Nao fecha o Chrome no fim, mesmo se o script o tiver aberto.",
    )
    parser.add_argument("--debug", action="store_true", help="Mostra erros de resposta.")
    return parser.parse_args(argv)


def run_varredura(uf: str, termo: str, cidades: list[dict], todas: bool, out: Path) -> int:
    """Varias cidades: usa o motor v2 (endpoint JSON, checkpoint, tiling nas grandes)."""
    from maps_v2 import runner

    pasta = out / f"batch-{uf}-{slug(termo)}-v2"
    base = ["--uf", uf, "--termo", termo, "--out", str(pasta)]
    if termo != "pizzaria":
        base += ["--extras", "{termo} {cidade}"]
    varredura = base if todas else base + ["--cidades", ",".join(c["nome"] for c in cidades)]
    print("\n" + "=" * 60)
    print(f"  {uf} / {'todos os ' if todas else ''}{len(cidades)} municipio(s)   termo: {termo}")
    print(f"  motor v2 (retomavel: rode de novo para continuar)")
    print(f"  saida: {pasta}")
    print("=" * 60)
    codigo = runner.main(varredura)
    if codigo != 0:
        return codigo
    print("\n• Tiling nas cidades grandes (>= 100 lugares)")
    return runner.main(base + ["--tiling"])


def main(argv=None) -> int:
    args = parse_args(argv)

    if not ESTADOS_PATH.exists() or not MUNICIPIOS_PATH.exists():
        print("estados.json / municipios.json nao encontrados ao lado do main.py")
        return 1
    estados = load_json(ESTADOS_PATH)
    municipios = load_json(MUNICIPIOS_PATH)

    estado = None
    if args.uf:
        estado = resolve_uf(estados, args.uf)
        if not estado:
            print(f"UF invalida: {args.uf}")
            return 1
    if not estado:
        estado = choose_state(estados)
    uf = estado["sigla"]

    cidades = [m for m in municipios if uf_of(m) == uf]
    cidade_nome = None
    if args.cidade:
        matches = [m for m in cidades if norm(m["nome"]) == norm(args.cidade)]
        if not matches:
            parciais = [m["nome"] for m in cidades if norm(args.cidade) in norm(m["nome"])]
            print(f"Cidade nao encontrada em {uf}: {args.cidade}")
            if parciais:
                print("  parecidas: " + ", ".join(parciais[:15]))
            return 1
        cidade_nome = matches[0]["nome"]
    escolhidas = None
    if not cidade_nome:
        escolhidas = choose_cities(cidades, uf)
        if len(escolhidas) == 1:
            cidade_nome = escolhidas[0]["nome"]

    termo = args.termo or ask("Termo de busca", "pizzaria")

    if not cidade_nome:
        return run_varredura(uf, termo, escolhidas, todas=len(escolhidas) == len(cidades), out=args.out)

    # 0 = rola ate o fim da lista (o Maps para em ~120 lugares por busca)
    scrolls = args.scrolls if args.scrolls is not None else 0

    # a busca ja traz telefone/site/nota/endereco; abrir cada lugar so completa o que faltou
    if args.sem_detalhes or args.detalhes is None:
        max_detalhes = -1
    else:
        max_detalhes = args.detalhes

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = args.out / f"{uf}-{slug(cidade_nome)}-{stamp}"
    run_dir.mkdir(parents=True, exist_ok=True)

    print("\n" + "=" * 60)
    print(f"  {estado['nome']} / {cidade_nome}")
    print(f"  termo: {termo}")
    print(f"  scroll: {scrolls or 'ate o fim da lista'}   detalhes: {detalhes_label(max_detalhes)}")
    print(f"  saida: {run_dir}")
    print("=" * 60)

    try:
        with BrowserSession(
            chrome=args.chrome,
            profile=args.profile,
            port=args.port,
            keep_open=args.manter_chrome,
        ) as page:
            scraper = MapsScraper(
                page=page,
                run_dir=run_dir,
                uf=uf,
                cidade=cidade_nome,
                termo=termo,
                scrolls=scrolls,
                max_detalhes=max_detalhes,
                debug=args.debug,
            )
            scraper.run()
        return 0
    except KeyboardInterrupt:
        print("\ninterrompido")
        return 130
    except Exception as exc:
        print(f"\nERRO: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
