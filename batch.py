#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Varredura em lote: um termo em todos os municipios de uma UF.

Reaproveita o main.py (BrowserSession + MapsScraper + walkers) e adiciona:
  - checkpoint por cidade (retoma de onde parou)
  - pausa entre cidades (rate limit)
  - consolidacao em CSV/JSONL
  - deteccao de captcha e parada segura

Exemplos:
    .venv/Scripts/python.exe batch.py --uf SP --termo pizzaria
    .venv/Scripts/python.exe batch.py --uf SP --termo pizzaria --limite 20 --detalhes 0
    .venv/Scripts/python.exe batch.py --uf SP --termo pizzaria --cidades "Campinas,Santos"
    .venv/Scripts/python.exe batch.py --uf SP --termo pizzaria --consolidar

Saida:
    out/batch-SP-pizzaria/
        _progresso.json          checkpoint (pode apagar para refazer tudo)
        _log.txt                 log da execucao
        _lugares.csv             todos os lugares consolidados
        _lugares.jsonl
        _cidades.csv             resumo por cidade
        <slug-da-cidade>/        index.json, search/, places/ (igual ao main.py)
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import shutil
import time
from datetime import datetime
from pathlib import Path

import main as m

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "out"


# ---------------------------------------------------------------------------
# log / checkpoint
# ---------------------------------------------------------------------------


class Log:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, msg: str) -> None:
        line = f"[{datetime.now():%H:%M:%S}] {msg}"
        print(line, flush=True)
        try:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:
            pass


def carregar_checkpoint(path: Path) -> dict:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("cidades"), dict):
                return data
        except Exception:
            pass
    return {"cidades": {}}


def salvar_checkpoint(path: Path, data: dict) -> None:
    data["atualizado_em"] = m.now_iso()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# cidades
# ---------------------------------------------------------------------------


def selecionar_cidades(municipios: list[dict], uf: str, filtro: str | None) -> list[dict]:
    todas = sorted(
        (x for x in municipios if m.uf_of(x) == uf), key=lambda x: m.norm(x["nome"])
    )
    if not filtro:
        return todas

    escolhidas: list[dict] = []
    for bruto in (p.strip() for p in filtro.split(",")):
        if not bruto:
            continue
        exatos = [x for x in todas if m.norm(x["nome"]) == m.norm(bruto)]
        if exatos:
            escolhidas.extend(exatos)
            continue
        parciais = [x for x in todas if m.norm(bruto) in m.norm(x["nome"])]
        if len(parciais) == 1:
            escolhidas.extend(parciais)
        elif not parciais:
            raise SystemExit(f"cidade nao encontrada em {uf}: {bruto}")
        else:
            nomes = ", ".join(x["nome"] for x in parciais[:10])
            raise SystemExit(f"cidade ambigua: {bruto} -> {nomes}")

    vistos: set[int] = set()
    unicas = []
    for cidade in escolhidas:
        if cidade["id"] not in vistos:
            vistos.add(cidade["id"])
            unicas.append(cidade)
    return unicas


# ---------------------------------------------------------------------------
# sessao chrome (reaproveitada entre cidades)
# ---------------------------------------------------------------------------


class ScraperLote(m.MapsScraper):
    """MapsScraper com parada antecipada quando a lista para de crescer."""

    def _scroll(self) -> None:
        total = self._wait_cards_stable(timeout=12)
        print(f"  lista inicial: {total} card(s)")
        parado = 0
        for i in range(self.scrolls):
            try:
                self.page.eval_on_selector(
                    m.FEED_SELECTOR, "el => el.scrollBy(0, el.scrollHeight)"
                )
            except Exception:
                break
            self.page.wait_for_timeout(1200)
            novo = self._wait_cards_stable(timeout=8)
            print(
                f"  scroll {i + 1}/{self.scrolls} - {novo} card(s), "
                f"{len(self.search_lotes)} lote(s)"
            )
            if self._at_end_of_list():
                print("  fim da lista")
                break
            parado = parado + 1 if novo == total else 0
            total = novo
            if parado >= 2:
                print("  lista estavel - parando o scroll")
                break


class Sessao:
    def __init__(self, args):
        self.args = args
        self.bs = None
        self.page = None

    def abrir(self):
        self.bs = m.BrowserSession(
            chrome=self.args.chrome,
            profile=self.args.profile,
            port=self.args.port,
            keep_open=self.args.manter_chrome,
        )
        self.page = self.bs.__enter__()
        return self.page

    def fechar(self) -> None:
        if self.bs is not None:
            try:
                self.bs.__exit__(None, None, None)
            except Exception:
                pass
        self.bs = None
        self.page = None

    def reiniciar(self):
        self.fechar()
        return self.abrir()


def detectar_bloqueio(page) -> str | None:
    try:
        if "google.com/sorry" in page.url.lower():
            return "captcha (google.com/sorry)"
        texto = page.locator("body").inner_text(timeout=2500).lower()
    except Exception:
        return None
    for marcador in (
        "não é um robô",
        "nao e um robo",
        "recaptcha",
        "tráfego incomum",
        "trafego incomum",
        "unusual traffic",
    ):
        if marcador in texto:
            return f"captcha ({marcador})"
    return None


# ---------------------------------------------------------------------------
# consolidacao
# ---------------------------------------------------------------------------

CAMPOS = [
    "uf", "cidade", "termo", "ordem", "nome", "categoria",
    "nota", "avaliacoes", "endereco", "bairro", "telefone", "whatsapp",
    "site", "place_id", "place_id_url", "lat", "lng", "url_maps",
    "detalhe", "pasta",
]


def consolidar(out_dir: Path, uf: str, termo: str) -> tuple[int, int, int, int]:
    linhas: list[dict] = []
    resumo: list[dict] = []
    cidades = 0

    for pasta in sorted(p for p in out_dir.iterdir() if p.is_dir()):
        index_path = pasta / "index.json"
        if not index_path.exists():
            continue
        try:
            data = json.loads(index_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        cidade = data.get("cidade") or pasta.name
        lugares = data.get("lugares") or []
        cidades += 1

        detalhes = 0
        for p in lugares:
            coords = p.get("coordenadas") or {}
            detalhe = p.get("detalhe") or ""
            if detalhe:
                detalhes += 1
            linhas.append({
                "uf": uf,
                "cidade": cidade,
                "termo": data.get("termo") or termo,
                "ordem": p.get("ordem"),
                "nome": p.get("nome"),
                "categoria": p.get("categoria") or (p.get("categorias") or [None])[0],
                "nota": p.get("nota"),
                "avaliacoes": p.get("avaliacoes"),
                "endereco": p.get("endereco"),
                "bairro": p.get("bairro"),
                "telefone": p.get("telefone"),
                "whatsapp": p.get("whatsapp"),
                "site": p.get("site"),
                "place_id": p.get("place_id"),
                "place_id_url": p.get("place_id_url"),
                "lat": coords.get("lat"),
                "lng": coords.get("lng"),
                "url_maps": p.get("url_maps"),
                "detalhe": f"{pasta.name}/{detalhe}" if detalhe else "",
                "pasta": pasta.name,
            })

        resumo.append({
            "cidade": cidade,
            "lugares": len(lugares),
            "detalhes": detalhes,
            "gerado_em": data.get("gerado_em") or "",
            "pasta": pasta.name,
        })

    with (out_dir / "_lugares.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=CAMPOS)
        writer.writeheader()
        writer.writerows(linhas)

    with (out_dir / "_lugares.jsonl").open("w", encoding="utf-8") as fh:
        for linha in linhas:
            fh.write(json.dumps(linha, ensure_ascii=False) + "\n")

    with (out_dir / "_cidades.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["cidade", "lugares", "detalhes", "gerado_em", "pasta"]
        )
        writer.writeheader()
        writer.writerows(resumo)

    # o Maps repete lugares da regiao em cidades vizinhas; dedupe por place_id
    vistos: dict[str, dict] = {}
    for linha in linhas:
        chave = linha["place_id"] or f"{linha['nome']}|{linha['endereco']}"
        vistos.setdefault(chave, linha)
    unicos = list(vistos.values())

    with (out_dir / "_lugares_unicos.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as fh:
        writer = csv.DictWriter(fh, fieldnames=CAMPOS)
        writer.writeheader()
        writer.writerows(unicos)

    with (out_dir / "_lugares_unicos.jsonl").open("w", encoding="utf-8") as fh:
        for linha in unicos:
            fh.write(json.dumps(linha, ensure_ascii=False) + "\n")

    # recorte estrito: categoria ou nome com "pizza"/"pizzaria"
    pizzarias = [
        linha for linha in unicos
        if "pizza" in m.norm(f"{linha.get('nome') or ''} {linha.get('categoria') or ''}")
    ]
    with (out_dir / "_pizzarias.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=CAMPOS)
        writer.writeheader()
        writer.writerows(pizzarias)

    with (out_dir / "_pizzarias.jsonl").open("w", encoding="utf-8") as fh:
        for linha in pizzarias:
            fh.write(json.dumps(linha, ensure_ascii=False) + "\n")

    return len(linhas), len(unicos), len(pizzarias), cidades


# ---------------------------------------------------------------------------
# execucao
# ---------------------------------------------------------------------------


def fmt_eta(segundos: float) -> str:
    segundos = max(0, int(segundos))
    horas, resto = divmod(segundos, 3600)
    minutos, seg = divmod(resto, 60)
    if horas:
        return f"{horas}h{minutos:02d}"
    if minutos:
        return f"{minutos}min{seg:02d}"
    return f"{seg}s"


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Varredura Google Maps por todos os municipios de uma UF."
    )
    parser.add_argument("--uf", default="SP", help="UF alvo (padrao: SP).")
    parser.add_argument("--termo", default="pizzaria", help="Termo de busca.")
    parser.add_argument(
        "--detalhes", type=int, default=-1,
        help="Detalhes por cidade: -1 = nenhum (padrao), 0 = todos, N = N primeiros.",
    )
    parser.add_argument(
        "--scrolls", type=int, default=6, help="Scrolls por cidade (padrao: 6)."
    )
    parser.add_argument("--limite", type=int, default=0, help="Maximo de cidades nesta execucao.")
    parser.add_argument("--cidades", help="Lista de cidades (virgula) para rodar so algumas.")
    parser.add_argument("--out", type=Path, help="Pasta de saida (padrao: out/batch-UF-termo).")
    parser.add_argument(
        "--pausa", type=float, default=4.0, help="Segundos entre cidades (padrao: 4)."
    )
    parser.add_argument(
        "--max-minutos", type=float, default=0,
        help="Para depois de N minutos (0 = sem limite).",
    )
    parser.add_argument(
        "--reiniciar-cada", type=int, default=60,
        help="Reinicia o Chrome a cada N cidades (0 = nunca).",
    )
    parser.add_argument("--refazer", action="store_true", help="Ignora o checkpoint e refaz.")
    parser.add_argument("--consolidar", action="store_true", help="So gera CSV/JSONL e sai.")
    parser.add_argument("--chrome", default=m.CHROME, help="Caminho do chrome.exe.")
    parser.add_argument("--profile", default=m.PROFILE, help="Perfil dedicado do Chrome.")
    parser.add_argument("--port", type=int, default=m.PORT, help="Porta CDP.")
    parser.add_argument("--manter-chrome", action="store_true", help="Nao fecha o Chrome no fim.")
    parser.add_argument("--debug", action="store_true", help="Loga erros de resposta.")
    parser.add_argument(
        "--engine", choices=["dom", "endpoint"], default="dom",
        help="dom = motor v1 (padrao); endpoint = motor v2 via run_parallel.",
    )
    parser.add_argument("--workers", type=int, default=1, help="Processos do motor endpoint.")
    parser.add_argument("--concurrency", type=int, default=4, help="Fetches simultaneos por worker.")
    parser.add_argument("--rate", type=float, default=2.5, help="Requisicoes/s globais no endpoint.")
    return parser.parse_args(argv)


def executar(args) -> int:
    estados = m.load_json(m.ESTADOS_PATH)
    municipios = m.load_json(m.MUNICIPIOS_PATH)

    estado = m.resolve_uf(estados, args.uf)
    if not estado:
        print(f"UF invalida: {args.uf}")
        return 1
    uf = estado["sigla"]

    cidades = selecionar_cidades(municipios, uf, args.cidades)
    if not cidades:
        print(f"nenhuma cidade em {uf}")
        return 1

    out_dir = args.out or (OUT_DIR / f"batch-{uf}-{m.slug(args.termo)}")
    out_dir.mkdir(parents=True, exist_ok=True)
    log = Log(out_dir / "_log.txt")
    ck_path = out_dir / "_progresso.json"

    if args.consolidar:
        total, unicos, pizzarias, n_cidades = consolidar(out_dir, uf, args.termo)
        log(
            f"consolidado: {total} lugar(es) em {n_cidades} cidade(s), "
            f"{unicos} unicos, {pizzarias} pizzarias -> {out_dir}"
        )
        return 0

    ck = carregar_checkpoint(ck_path)
    conclusoes = ck["cidades"]

    pendentes = []
    for cidade in cidades:
        status = (conclusoes.get(str(cidade["id"])) or {}).get("status")
        if not args.refazer and status == "ok":
            continue
        pendentes.append(cidade)
    if args.limite:
        pendentes = pendentes[: args.limite]

    total_ok = sum(1 for c in cidades if (conclusoes.get(str(c["id"])) or {}).get("status") == "ok")
    log(f"{uf}: {len(cidades)} cidade(s) | ja concluidas: {total_ok} | nesta execucao: {len(pendentes)}")
    log(
        f"termo={args.termo!r} scrolls={args.scrolls} detalhes={m.detalhes_label(args.detalhes)} "
        f"pausa={args.pausa}s"
    )

    if not pendentes:
        total, unicos, pizzarias, n_cidades = consolidar(out_dir, uf, args.termo)
        log(
            f"nada pendente. consolidado: {total} lugar(es) em {n_cidades} cidade(s), "
            f"{unicos} unicos, {pizzarias} pizzarias"
        )
        return 0

    sessao = Sessao(args)
    inicio = time.monotonic()
    processadas = 0
    erros_seguidos = 0
    motivo_parada = None
    total_lugares = 0

    try:
        sessao.abrir()
        for indice, cidade in enumerate(pendentes, 1):
            decorrido = time.monotonic() - inicio
            if args.max_minutos and decorrido >= args.max_minutos * 60:
                motivo_parada = "limite de tempo"
                break

            nome = cidade["nome"]
            run_dir = out_dir / m.slug(nome)
            if run_dir.exists():
                shutil.rmtree(run_dir, ignore_errors=True)
            scraper = ScraperLote(
                page=sessao.page,
                run_dir=run_dir,
                uf=uf,
                cidade=nome,
                termo=args.termo,
                scrolls=args.scrolls,
                max_detalhes=args.detalhes,
                debug=args.debug,
            )

            log(f"({indice}/{len(pendentes)}) {nome}")
            status, erro = "ok", ""
            try:
                scraper.run()
                if any("Interrompido" in w for w in scraper._warnings):
                    status = "interrompido"
                    motivo_parada = "Ctrl+C"
            except Exception as exc:
                status, erro = "erro", str(exc)
                erros_seguidos += 1
            finally:
                try:
                    sessao.page.remove_listener("response", scraper._on_response)
                except Exception:
                    pass

            lugares = len(scraper.entries)
            detalhes = len(scraper.details)
            total_lugares += lugares
            conclusoes[str(cidade["id"])] = {
                "nome": nome,
                "status": status,
                "lugares": lugares,
                "detalhes": detalhes,
                "pasta": str(run_dir.relative_to(out_dir)),
                "erro": erro,
                "atualizado_em": m.now_iso(),
            }
            salvar_checkpoint(ck_path, ck)

            processadas += 1
            if status == "ok":
                erros_seguidos = 0
            log(f"    {status}: {lugares} lugar(es), {detalhes} detalhe(s)")

            bloqueio = detectar_bloqueio(sessao.page)
            if bloqueio:
                log(f"    ! BLOQUEIO DETECTADO: {bloqueio} - parando para nao piorar")
                conclusoes[str(cidade["id"])]["status"] = "bloqueado"
                salvar_checkpoint(ck_path, ck)
                motivo_parada = bloqueio
                break

            if status in ("interrompido",):
                motivo_parada = "Ctrl+C"
                break
            if erros_seguidos >= 5:
                motivo_parada = "5 erros seguidos"
                break

            if args.reiniciar_cada and processadas % args.reiniciar_cada == 0:
                log("    reiniciando o Chrome...")
                sessao.reiniciar()
            elif args.pausa > 0:
                time.sleep(args.pausa + random.uniform(0, 2))
    except KeyboardInterrupt:
        motivo_parada = "Ctrl+C"
        log("interrompido pelo usuario")
    finally:
        sessao.fechar()
        total, unicos, pizzarias, n_cidades = consolidar(out_dir, uf, args.termo)
        decorrido = time.monotonic() - inicio
        log(f"fim: {processadas} cidade(s) nesta execucao, {total_lugares} lugar(es) novos")
        log(
            f"consolidado total: {total} lugar(es) em {n_cidades} cidade(s), "
            f"{unicos} unicos, {pizzarias} pizzarias"
        )
        if processadas:
            media = decorrido / processadas
            log(f"tempo: {fmt_eta(decorrido)} | media {fmt_eta(media)}/cidade")
        if motivo_parada:
            log(f"parada: {motivo_parada}")
        log(f"retome com o mesmo comando (checkpoint em {ck_path.name})")

    return 0


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.engine == "endpoint":
        from maps_v2.runner import main as v2_main

        argv2 = [
            "--uf", args.uf,
            "--termo", args.termo,
            "--workers", str(args.workers),
            "--concurrency", str(args.concurrency),
            "--rate", str(args.rate),
            "--chrome", args.chrome,
            "--profile-base", args.profile,
            "--port-base", str(args.port),
        ]
        if args.out:
            argv2 += ["--out", str(args.out)]
        if args.cidades:
            argv2 += ["--cidades", args.cidades]
        if args.limite:
            argv2 += ["--limite", str(args.limite)]
        if args.refazer:
            argv2 += ["--refazer"]
        if args.consolidar:
            argv2 += ["--consolidar"]
        if args.max_minutos:
            argv2 += ["--max-minutos", str(args.max_minutos)]
        if args.manter_chrome:
            argv2 += ["--manter-chrome"]
        if args.debug:
            argv2 += ["--debug"]
        if args.detalhes >= 0:
            print("aviso: --detalhes nao se aplica ao engine endpoint (F5).")
        return v2_main(argv2)
    return executar(args)


if __name__ == "__main__":
    raise SystemExit(main())
