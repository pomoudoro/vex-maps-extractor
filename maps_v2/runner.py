"""Orquestrador v2: fila SQLite, pipeline concorrente e consolidacao."""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import time
from collections import Counter, deque
from pathlib import Path

import main as v1

from . import consolidate as cons
from . import geo as geo_mod
from . import parse as p
from .collector import CityState, build_extra_queries, build_query
from .endpoint import BlockedError, EndpointClient
from .store import Store
from .template import TemplateError, capture_template, refresh_needed
from .util import (
    BASE_DIR,
    Log,
    TokenBucket,
    atomic_write_json,
    configure_stdio,
    fmt_eta,
    now_iso,
    read_json,
)
from .writer import save_city

OUT_DIR = BASE_DIR / "out"
CAPITAIS = {
    "AC": "Rio Branco", "AL": "Maceió", "AM": "Manaus", "AP": "Macapá",
    "BA": "Salvador", "CE": "Fortaleza", "DF": "Brasília", "ES": "Vitória",
    "GO": "Goiânia", "MA": "São Luís", "MG": "Belo Horizonte", "MS": "Campo Grande",
    "MT": "Cuiabá", "PA": "Belém", "PB": "João Pessoa", "PE": "Recife",
    "PI": "Teresina", "PR": "Curitiba", "RJ": "Rio de Janeiro", "RN": "Natal",
    "RO": "Porto Velho", "RR": "Boa Vista", "RS": "Porto Alegre", "SC": "Florianópolis",
    "SE": "Aracaju", "SP": "São Paulo", "TO": "Palmas",
}


def _rotulo_ufs(ufs: list[str]) -> str:
    if not ufs:
        raise SystemExit("nenhuma UF selecionada")
    if len(ufs) == 1:
        return ufs[0]
    if len(ufs) == 27:
        return "BR"
    return "+".join(ufs)


REGIOES = {
    "n": "N", "norte": "N",
    "ne": "NE", "nordeste": "NE",
    "sudeste": "SE",
    "s": "S", "sul": "S",
    "co": "CO", "centrooeste": "CO",
}


def _ufs_da_regiao(estados: list[dict], token: str) -> list[str]:
    """Siglas das UFs de ``sul``/``S`` etc., na ordem de estados.json."""
    chave = p.norm(token).replace("-", "").replace(" ", "")
    sigla_regiao = REGIOES.get(chave)
    if not sigla_regiao:
        return []
    alvo = p.norm(sigla_regiao)
    return [
        estado["sigla"]
        for estado in estados
        if p.norm((estado.get("regiao") or {}).get("sigla")) == alvo
    ]


def _normalizar_ufs(raw: str) -> list[str]:
    estados = v1.load_json(p.BASE_DIR / "estados.json")
    validas = [estado["sigla"] for estado in estados]
    ufs: list[str] = []
    for token in (token.strip() for token in (raw or "").split(",")):
        if not token:
            continue
        if p.norm(token) == "all":
            candidatas = validas
        else:
            # Sigla/nome de UF tem precedencia; "SE" continua sendo Sergipe.
            estado = v1.resolve_uf(estados, token)
            if estado:
                candidatas = [estado["sigla"]]
            else:
                candidatas = _ufs_da_regiao(estados, token)
                if not candidatas:
                    raise SystemExit(
                        f"UF invalida: {token} (validas: {', '.join(validas)}; "
                        "regioes: N, NE, S, CO)"
                    )
        for sigla in candidatas:
            if sigla not in ufs:
                ufs.append(sigla)
    if not ufs:
        raise SystemExit(f"UF invalida: {raw!r} (validas: {', '.join(validas)})")
    return ufs


MAX_TERMOS = 8
MAX_TERMO_CHARS = 100


def _normalizar_termos(raw: str) -> list[str]:
    """``pizzaria, hamburgueria`` -> termos validados (max. 8, ate 100 chars).

    Remove espacos, descarta vazios e deduplica sem diferenciar maiusculas e
    pelo slug (evita colisao de ``_progresso-<slug>``/pasta), preservando a
    primeira grafia.
    """
    termos: list[str] = []
    vistos: set[str] = set()
    for token in (token.strip() for token in (raw or "").split(",")):
        if not token:
            continue
        chaves = {token.casefold(), p.slug(token)}
        if chaves & vistos:
            continue
        vistos.update(chaves)
        termos.append(token)
    if not termos:
        raise SystemExit("termo de busca invalido: informe ao menos um termo")
    if len(termos) > MAX_TERMOS:
        raise SystemExit(f"--termo aceita no maximo {MAX_TERMOS} termos")
    for termo in termos:
        if len(termo) > MAX_TERMO_CHARS:
            raise SystemExit(
                f"termo de busca muito longo (maximo {MAX_TERMO_CHARS} caracteres): {termo!r}"
            )
    return termos


def _out_dir_padrao(args) -> Path:
    """`out/batch-UF-termo-v2`; multi-termo usa `slug1+slug2` no nome."""
    termos = list(getattr(args, "termos", None) or [args.termo])
    sufixo = "+".join(p.slug(termo) for termo in termos)
    return OUT_DIR / f"batch-{args.uf}-{sufixo}-v2"


def _progresso_paths(args, out_dir: Path) -> tuple[Path, Path]:
    """Checkpoint do termo: em multi-termo, `_progresso-<slug>.db/.json`."""
    sufixo = getattr(args, "termo_sufixo", None) if args is not None else None
    if sufixo:
        return out_dir / f"_progresso-{sufixo}.db", out_dir / f"_progresso-{sufixo}.json"
    return out_dir / "_progresso.db", out_dir / "_progresso.json"


def _stats(out_dir: Path, args=None) -> dict:
    db_path, _json_path = _progresso_paths(args, out_dir)
    if not db_path.exists():
        return {}
    store = Store(db_path)
    try:
        return store.stats()
    finally:
        store.close()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Varredura Google Maps v2 (endpoint JSON + SQLite + concorrencia)."
    )
    parser.add_argument(
        "--uf", default="SP",
        help="UF(s) ou regiao: SP, SP,RJ, sul, nordeste, sudeste, norte, "
             "centro-oeste (ou N, NE, S, CO) ou all (padrao: SP).",
    )
    parser.add_argument(
        "--termo", default="pizzaria",
        help="Termo(s) de busca separados por virgula (ex.: pizzaria,hamburgueria; max. 8).",
    )
    parser.add_argument(
        "--out", type=Path,
        help="Saida (padrao: out/batch-UF-termo-v2; multi-termo: out/batch-UF-t1+t2-v2).",
    )
    parser.add_argument("--engine", default="endpoint", choices=["endpoint", "dom"])
    parser.add_argument("--workers", type=int, default=1, help="Processos Chrome (padrao: 1).")
    parser.add_argument("--concurrency", type=int, default=4, help="Fetches simultaneos por worker.")
    parser.add_argument("--rate", type=float, default=2.5, help="Requisicoes/s globais.")
    parser.add_argument(
        "--cidades",
        help="Lista de cidades (virgula) para rodar so algumas; use 'Nome (UF)' "
             "quando houver multiplas UFs.",
    )
    parser.add_argument("--limite", type=int, default=0, help="Maximo de cidades (por termo em multi-termo).")
    parser.add_argument("--refazer", action="store_true", help="Reseta o checkpoint das cidades alvo (todos os termos).")
    parser.add_argument("--consolidar", action="store_true", help="So consolida e sai (multi-termo: uma vez no fim).")
    parser.add_argument(
        "--baseline", type=Path,
        help="Coleta anterior para comparar; gera _alertas.json no fim (nunca por termo).",
    )
    parser.add_argument(
        "--alerta-minimo", type=int, default=1,
        help="Minimo de novos+removidos para disparar o alerta (padrao: 1).",
    )
    parser.add_argument("--max-minutos", type=float, default=0, help="Para de pegar cidades apos N min.")
    parser.add_argument("--seed-cidade", help="Cidade usada no warm-up do template.")
    parser.add_argument("--template-refresh-min", type=float, default=30.0)
    parser.add_argument("--template-refresh-cidades", type=int, default=200)
    parser.add_argument("--lease", type=float, default=600.0, help="Lease por cidade em segundos.")
    parser.add_argument(
        "--max-erros-seguidos", type=int, default=10,
        help="Para (codigo 43) apos N cidades seguidas com erro; 0 desliga (padrao: 10).",
    )
    parser.add_argument("--chrome", default=v1.CHROME)
    parser.add_argument("--profile-base", default=r"C:\chrome-bot-profile-v2")
    parser.add_argument("--port-base", type=int, default=9333)
    parser.add_argument("--manter-chrome", action="store_true")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument(
        "--v1-dir", type=Path, default=None,
        help="Coleta v1 para o _diff-v1-v2 (padrao: out/batch-UF-termo, se existir).",
    )
    parser.add_argument(
        "--extras", default=None,
        help=(
            "Consultas extras separadas por ';' ({cidade}, {uf}, {termo}). Vazio desliga. "
            "Padrao: '{termo} {cidade}' (pizzaria: tambem 'pizza em {cidade}, {uf}')."
        ),
    )
    parser.add_argument(
        "--extras-ate", type=int, default=40,
        help="Roda as extras so se a consulta principal trouxer menos que N lugares.",
    )
    tiling = parser.add_argument_group("F4 tiling (segunda fase sobre uma pasta ja varrida)")
    tiling.add_argument("--tiling", action="store_true", help="Roda o quadtree nas cidades grandes de --out.")
    tiling.add_argument("--tiling-min", type=int, default=100,
                        help="Cidades com >= N lugares na varredura entram no tiling.")
    tiling.add_argument("--tile-km", type=float, default=12.0,
                        help="Passo da grade inicial (calibrado: 12 km = metade das req de 6 km, -2%% lugares do termo).")
    tiling.add_argument("--tile-min-km", type=float, default=1.5, help="Menor passo do quadtree.")
    tiling.add_argument("--tile-split", type=int, default=100,
                        help="Divide o tile em 4 se ele devolver >= N lugares.")
    tiling.add_argument("--tiling-max-req", type=int, default=1500,
                        help="Orcamento de requisicoes por cidade por sessao.")
    tiling.add_argument("--tiling-reabrir", action="store_true",
                        help="Divide tiles ja ok que ficaram cheios (use com --tile-min-km menor).")
    args = parser.parse_args(argv)
    if args.alerta_minimo < 0:
        raise SystemExit("--alerta-minimo deve ser >= 0")
    args.termos = _normalizar_termos(args.termo)
    args.termo = args.termos[0]
    args.ufs = _normalizar_ufs(args.uf)
    args.uf = _rotulo_ufs(args.ufs)
    if args.v1_dir is None:
        sufixo = "+".join(p.slug(termo) for termo in args.termos)
        args.v1_dir = BASE_DIR / "out" / f"batch-{args.uf}-{sufixo}"
    if args.tiling and len(args.termos) > 1:
        raise SystemExit("--tiling não suporta múltiplos termos")
    return args


# Consulta extra generica: "<termo> <cidade>" (sem "em ..., Brasil") recupera
# parte do que a consulta principal nao devolve em cidades pequenas.
EXTRAS_PADRAO = "{termo} {cidade}"
# Sonda de 29/10: para pizzaria, "pizza em X" tambem recupera lugares que a v1
# achava; o padrao historico fica so para termos com "pizza".
EXTRAS_PADRAO_PIZZA = "pizza em {cidade}, {uf};{termo} {cidade}"


def extras_padrao(termo: str) -> str:
    """Consultas extras padrao para o termo (formato do ``--extras``)."""
    return EXTRAS_PADRAO_PIZZA if "pizza" in p.norm(termo or "") else EXTRAS_PADRAO


def formatos_extras(extras: str | None, termo: str) -> list[str]:
    """``--extras`` -> formatos; ``None`` usa o padrao do termo e ``""`` desliga."""
    texto = extras_padrao(termo) if extras is None else extras
    return [x for x in texto.split(";") if x.strip()]


def _cidade_qualificada(bruto: str) -> tuple[str, str | None]:
    """``Campinas (SP)`` -> (``Campinas``, ``SP``); sem qualificacao -> (bruto, None)."""
    texto = bruto.strip()
    if not texto.endswith(")"):
        return texto, None
    abre = texto.rfind("(")
    if abre <= 0:
        return texto, None
    nome = texto[:abre].strip()
    uf = texto[abre + 1:-1].strip().upper()
    if nome and len(uf) == 2 and uf.isalpha():
        return nome, uf
    return texto, None


def _selecionar(municipios: list[dict], ufs: list[str], filtro: str | None) -> list[dict]:
    if isinstance(ufs, str):
        ufs = [ufs]
    ufs = [str(uf).upper() for uf in ufs]
    selecionadas = set(ufs)
    ordem = {uf: i for i, uf in enumerate(ufs)}
    todas = sorted(
        (x for x in municipios if p.uf_of(x) in selecionadas),
        key=lambda x: (ordem.get(p.uf_of(x), len(ufs)), p.norm(x["nome"])),
    )
    if not filtro:
        return todas
    rotulo = _rotulo_ufs(ufs)
    escolhidas: list[dict] = []
    for bruto in (x.strip() for x in filtro.split(",")):
        if not bruto:
            continue
        nome, uf_qualificada = _cidade_qualificada(bruto)
        if uf_qualificada:
            exatos = [
                x for x in todas
                if p.uf_of(x) == uf_qualificada and p.norm(x["nome"]) == p.norm(nome)
            ]
            if not exatos:
                raise SystemExit(f"cidade nao encontrada em {rotulo}: {bruto}")
            escolhidas.extend(exatos)
            continue
        exatos = [x for x in todas if p.norm(x["nome"]) == p.norm(bruto)]
        if len({p.uf_of(x) for x in exatos}) > 1:
            nomes = ", ".join(f"{x['nome']} ({p.uf_of(x)})" for x in exatos)
            raise SystemExit(f"cidade ambigua: {bruto} -> {nomes}")
        if exatos:
            escolhidas.extend(exatos)
            continue
        parciais = [x for x in todas if p.norm(bruto) in p.norm(x["nome"])]
        if len(parciais) == 1:
            escolhidas.extend(parciais)
        elif not parciais:
            raise SystemExit(f"cidade nao encontrada em {rotulo}: {bruto}")
        else:
            nomes = ", ".join(f"{x['nome']} ({p.uf_of(x)})" for x in parciais[:10])
            raise SystemExit(f"cidade ambigua: {bruto} -> {nomes}")
    vistos, unicas = set(), []
    for cidade in escolhidas:
        if cidade["id"] not in vistos:
            vistos.add(cidade["id"])
            unicas.append(cidade)
    return unicas


def _baseline_counts(v1_dir: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    ck = v1_dir / "_progresso.json"
    if ck.exists():
        try:
            data = read_json(ck)
            for cid, item in (data.get("cidades") or {}).items():
                counts[str(cid)] = int(item.get("lugares") or 0)
            return counts
        except Exception:
            pass
    if v1_dir.exists():
        for pasta in v1_dir.iterdir():
            index = pasta / "index.json"
            if not pasta.is_dir() or not index.exists():
                continue
            try:
                data = read_json(index)
                # nao temos o id IBGE na pasta; o nome serve de fallback
                counts[p.norm(data.get("cidade") or pasta.name)] = len(data.get("lugares") or [])
            except Exception:
                continue
    return counts


def _seed_cidade(
    cidades: list[dict], ufs: list[str], escolhida: str | None, todos: list[dict] | None = None
) -> tuple[str, str]:
    if escolhida:
        # --seed-cidade pode apontar para fora de --cidades/--uf; nesse caso o
        # catalogo completo resolve a UF real em vez de assumir ufs[0].
        for catalogo in (cidades, todos or []):
            exatos = [x for x in catalogo if p.norm(x["nome"]) == p.norm(escolhida)]
            if not exatos:
                parciais = [x for x in catalogo if p.norm(escolhida) in p.norm(x["nome"])]
                exatos = parciais if len(parciais) == 1 else []
            if exatos:
                return exatos[0]["nome"], p.uf_of(exatos[0])
        return escolhida, ufs[0]
    # A capital sempre, mesmo fora de --cidades: o template precisa de uma
    # busca que pagine, e cidade pequena (1 pagina curta) nao gera a URL.
    capital = CAPITAIS.get(ufs[0])
    if capital:
        return capital, ufs[0]
    return cidades[0]["nome"], ufs[0]


def _status_result(result) -> str:
    if result.errors and not result.places:
        return "erro"
    if not result.places:
        return "sem_resultados"
    if result.errors:
        return "parcial"
    return "ok"


def _worker_profile(args, worker_id: int) -> str:
    if args.workers <= 1:
        return args.profile_base
    return f"{args.profile_base}-w{worker_id}"


def _worker_port(args, worker_id: int) -> int:
    return args.port_base + worker_id - 1


def _metric_line(worker: str, result, novos: int) -> dict:
    return {
        "ts": now_iso(),
        "worker": worker,
        "cidade": getattr(result, "cidade_nome", None),
        "offset": result.offset,
        "status": result.status,
        "ok": result.ok,
        "n": len(result.places),
        "novos": novos,
        "bytes": result.bytes,
        "elapsed_ms": result.elapsed_ms,
        "error": result.error,
    }


CODIGO_ERROS_SEGUIDOS = 43


class ErrosEmSequencia(RuntimeError):
    """Muitas cidades seguidas com erro: algo quebrou (Chrome, rede, template)."""

    def __init__(self, n: int):
        super().__init__(f"{n} cidades seguidas com erro")
        self.n = n


class Worker:
    def __init__(self, args, worker_id: int, stop_event=None):
        self.args = args
        self.worker_id = worker_id
        self.worker = f"w{worker_id}" if args.workers > 1 else "w1"
        self.stop_event = stop_event
        self.out_dir = args.out
        self.progresso_db, self.progresso_json = _progresso_paths(args, self.out_dir)
        self.store = Store(self.progresso_db)
        self.log = Log(
            self.out_dir / "_log.txt",
            prefix=(f"[{self.worker}]" if args.workers > 1 else ""),
        )
        self.metric_path = self.out_dir / f"_metricas-{self.worker}.jsonl"
        self.geo = geo_mod.load_geo()
        self.geo_index = geo_mod.indexar_por_nome(self.geo)
        self.template = None
        self.seed_uf = (getattr(args, "ufs", None) or [args.uf])[0]
        self.cidades_desde_template = 0
        self.cidades_feitas = 0
        self.inicio = time.monotonic()
        self.status_final = 0
        self.erros_seguidos = 0
        self.reaberturas = 0

    # -- setup --------------------------------------------------------------

    def _pagina(self):
        from main import BrowserSession

        profile = _worker_profile(self.args, self.worker_id)
        port = _worker_port(self.args, self.worker_id)
        self.log(f"abrindo Chrome (perfil {profile}, CDP {port})")
        self.bs = BrowserSession(
            chrome=self.args.chrome,
            profile=profile,
            port=port,
            keep_open=self.args.manter_chrome,
        )
        self.page = self.bs.__enter__()
        return self.page

    def _warmup(self, seed_cidade: str, uf: str):
        self.log(f"warm-up do template em {seed_cidade} ({uf})")
        self.template = capture_template(
            self.page, seed_cidade, uf, self.args.termo, max_scrolls=10
        )
        self.cidades_desde_template = 0
        self.log(
            f"template capturado ({len(self.template.url)} chars, "
            f"8i={self._offset_do_template()})"
        )

    def _offset_do_template(self) -> str:
        import re

        m = re.search(r"!8i(\d+)", self.template.url)
        return m.group(1) if m else "?"

    def _metrica(self, result, novos: int, cidade_nome: str) -> None:
        row = _metric_line(self.worker, result, novos)
        row["cidade"] = cidade_nome
        try:
            with self.metric_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        except Exception:
            pass

    # -- execucao -----------------------------------------------------------

    def run(self) -> int:
        args = self.args
        try:
            self.page = self._pagina()
        except Exception as exc:
            self.log(f"ERRO ao abrir Chrome: {exc}")
            return 1

        try:
            municipios = v1.load_json(p.BASE_DIR / "municipios.json")
            seed_cidade, seed_uf = _seed_cidade(
                _selecionar(municipios, args.ufs, args.cidades),
                args.ufs,
                args.seed_cidade,
                todos=municipios,
            )
            self.seed_uf = seed_uf
            self._warmup(seed_cidade, seed_uf)
            self._pipeline()
        except TemplateError as exc:
            self.log(f"ERRO no template: {exc}")
            self.status_final = 1
        except BlockedError as exc:
            self.log(f"BLOQUEIO: {exc.motivo} - parada segura")
            self.status_final = 42
        except ErrosEmSequencia as exc:
            self.log(
                f"PARADA: {exc.n} cidades seguidas com erro (Chrome fechado, sem rede "
                "ou template invalido). Checkpoint preservado; rode de novo para continuar."
            )
            self.status_final = CODIGO_ERROS_SEGUIDOS
        except KeyboardInterrupt:
            self.log("interrompido pelo usuario")
            self.status_final = 130
        except Exception as exc:
            self.log(f"ERRO inesperado: {exc}")
            if args.debug:
                import traceback

                traceback.print_exc()
            self.status_final = 1
        finally:
            try:
                self.store.export_progress(self.progresso_json)
            except Exception:
                pass
            try:
                self.bs.__exit__(None, None, None)
            except Exception:
                pass
            self.store.close()
            self.log(f"worker encerrado (codigo {self.status_final})")
        return self.status_final

    def _pipeline(self) -> None:
        args = self.args
        per_worker_rate = args.rate / max(1, args.workers)
        bucket = TokenBucket(
            per_worker_rate,
            capacity=max(2.0, min(float(args.concurrency), per_worker_rate * 2)),
        )
        client = EndpointClient(self.page, bucket=bucket, max_retries=3, debug=args.debug)
        self.log(
            f"pipeline: concorrencia={args.concurrency} "
            f"taxa={bucket.rate:.2f} req/s por worker"
        )

        active: dict[int, CityState] = {}
        ready: deque[CityState] = deque()
        deadline = (self.inicio + args.max_minutos * 60) if args.max_minutos else None
        ultimo_export = 0.0
        bloqueado = False

        while True:
            if self.stop_event is not None and self.stop_event.is_set():
                self.log("outro worker sinalizou bloqueio; parando")
                bloqueado = True
                self._abortar_ativos(active, ready, "bloqueio em outro worker")
                break

            # repoe a fila
            if not bloqueado and (deadline is None or time.monotonic() < deadline):
                while len(active) < args.concurrency:
                    row = self.store.claim(self.worker, lease_s=args.lease)
                    if not row:
                        break
                    g = self.geo_index.get((row.get("uf"), p.norm(row["nome"])))
                    if not g:
                        self.log(f"sem centroide para {row['nome']}; marcando erro")
                        self.store.finish(
                            row["id"], self.worker, "erro", erro="sem centroide", engine="endpoint"
                        )
                        continue
                    state = CityState(
                        cidade={"id": row["id"], "nome": row["nome"]},
                        uf=row["uf"],
                        termo=args.termo,
                        lat=float(g["lat"]),
                        lng=float(g["lng"]),
                        dist_m=int(round(float(g.get("raio_km") or 25) * 2000)),
                        extras=build_extra_queries(
                            formatos_extras(args.extras, args.termo),
                            row["nome"], row["uf"], args.termo,
                        ),
                        extras_ate=args.extras_ate,
                    )
                    active[row["id"]] = state
                    ready.append(state)

            if not ready:
                if not active:
                    break
                # todos os ativos estao em voo (nao deve acontecer neste loop sincrono)
                time.sleep(0.2)
                continue

            batch: list[tuple[CityState, str]] = []
            while ready and len(batch) < args.concurrency:
                state = ready.popleft()
                try:
                    url = state.next_url(self.template)
                except Exception as exc:
                    self.log(f"  {state.nome}: erro ao montar URL: {exc}")
                    self._finalizar(state, status="erro", erro=str(exc))
                    active.pop(state.cidade["id"], None)
                    continue
                batch.append((state, url))

            if not batch:
                continue

            requests = [(state.offset, url) for state, url in batch]
            try:
                results = client.fetch_batch(requests)
            except BlockedError:
                if self.stop_event is not None:
                    self.stop_event.set()
                bloqueado = True
                self._abortar_ativos(active, ready, "bloqueio detectado")
                raise

            for (state, _url), result in zip(batch, results):
                novos = state.apply_page(result)
                self._metrica(result, novos, state.nome)
                if state.done:
                    self._finalizar(state)
                    active.pop(state.cidade["id"], None)
                    self.cidades_feitas += 1
                    self.cidades_desde_template += 1
                else:
                    ready.append(state)

            client = self._checar_erros_seguidos(client, bucket, active, ready)

            # heartbeat + export periodico
            for state in active.values():
                try:
                    self.store.heartbeat(state.cidade["id"], self.worker, lease_s=args.lease)
                except Exception:
                    pass
            agora = time.monotonic()
            if agora - ultimo_export >= 20:
                self.store.export_progress(self.progresso_json)
                ultimo_export = agora
                st = self.store.stats()
                self.log(
                    f"progresso: {self.cidades_feitas} cidade(s) nesta sessao | "
                    f"{st['por_status']} | {st['lugares']} lugares | "
                    f"{st['paginas']} paginas | {fmt_eta(agora - self.inicio)}"
                )

            if refresh_needed(
                self.template,
                max_age_s=args.template_refresh_min * 60,
                max_cities=args.template_refresh_cidades,
                cidades_feitas=self.cidades_desde_template,
            ):
                try:
                    self._warmup(self.template.seed_city, self.seed_uf)
                except BlockedError:
                    if self.stop_event is not None:
                        self.stop_event.set()
                    self._abortar_ativos(active, ready, "bloqueio no warm-up")
                    raise
                except Exception as exc:
                    self.log(f"aviso: falha ao renovar template ({exc}); mantendo o antigo")
                    self.cidades_desde_template = 0

        self.store.export_progress(self.progresso_json)

    def _contar(self, status: str) -> None:
        """Erro soma; qualquer cidade que terminou bem zera a sequencia."""
        if status == "erro":
            self.erros_seguidos += 1
        elif status != "bloqueado":
            self.erros_seguidos = 0

    def _navegador_fechado(self) -> bool:
        try:
            if self.page is None or self.page.is_closed():
                return True
            browser = getattr(self.bs, "browser", None)
            return bool(browser is not None and not browser.is_connected())
        except Exception:
            return True

    def _checar_erros_seguidos(self, client, bucket, active, ready):
        """Disjuntor: N cidades seguidas com erro param o worker (codigo 43).

        Se o motivo for o Chrome fechado, tenta reabrir uma unica vez antes.
        As cidades em voo voltam como 'bloqueado' (retomadas no proximo run).
        """
        limite = int(getattr(self.args, "max_erros_seguidos", 0) or 0)
        if not limite or self.erros_seguidos < limite:
            return client
        if self._navegador_fechado() and self.reaberturas < 1:
            self.reaberturas += 1
            self.log(
                f"aviso: {self.erros_seguidos} cidades seguidas com erro e o Chrome "
                "fechou; reabrindo uma vez"
            )
            try:
                self.bs.__exit__(None, None, None)
            except Exception:
                pass
            try:
                self._pagina()
                self._warmup(self.template.seed_city, self.seed_uf)
            except BlockedError:
                self._abortar_ativos(active, ready, "bloqueio ao reabrir")
                raise
            except Exception as exc:
                self.log(f"falha ao reabrir o Chrome: {exc}")
                self._abortar_ativos(active, ready, "chrome fechado")
                raise ErrosEmSequencia(self.erros_seguidos) from exc
            self.erros_seguidos = 0
            return EndpointClient(
                self.page, bucket=bucket, max_retries=3, debug=self.args.debug
            )
        self._abortar_ativos(active, ready, "muitos erros seguidos")
        raise ErrosEmSequencia(self.erros_seguidos)

    def _abortar_ativos(self, active, ready, motivo: str) -> None:
        vistos = set()
        for state in list(active.values()) + list(ready):
            if state.cidade["id"] in vistos:
                continue
            vistos.add(state.cidade["id"])
            if state.pages:
                self._finalizar(state, status="bloqueado", erro=motivo)
            else:
                self.store.finish(
                    state.cidade["id"], self.worker, "bloqueado", erro=motivo, engine="endpoint"
                )
        active.clear()
        ready.clear()

    def _finalizar(self, state: CityState, status: str | None = None, erro: str = "") -> None:
        try:
            result = state.result()
        except Exception as exc:
            self.log(f"  {state.nome}: erro ao finalizar: {exc}")
            self.store.finish(
                state.cidade["id"], self.worker, "erro", erro=f"finalizar: {exc}", engine="endpoint"
            )
            self._contar("erro")
            return
        status = status or _status_result(result)
        try:
            meta = save_city(
                self.out_dir,
                result,
                template_age_s=self.template.age_s if self.template else 0,
                prefixar_uf=len(self.args.ufs) > 1,
                sufixo=getattr(self.args, "termo_sufixo", None),
            )
        except Exception as exc:
            self.log(f"  {state.nome}: erro ao gravar: {exc}")
            self.store.finish(
                state.cidade["id"], self.worker, "erro", erro=f"gravar: {exc}", engine="endpoint"
            )
            self._contar("erro")
            return

        self.store.finish(
            state.cidade["id"],
            self.worker,
            status,
            engine="endpoint",
            paginas=meta["paginas"],
            lugares=meta["lugares"],
            unicos=meta["unicos"],
            saturado=meta["saturado"],
            erro=erro or ("; ".join(result.errors[:3]) if result.errors else None),
        )
        self._contar(status)
        sufixo = " SATURADO" if meta["saturado"] else ""
        self.log(
            f"  {state.nome}: {status} | {meta['lugares']} lugares | "
            f"{meta['paginas']} paginas | {meta['elapsed_s']:.1f}s{sufixo}"
        )


def _preparar(args) -> tuple[list[dict], Path, Store, dict]:
    ufs = getattr(args, "ufs", None) or _normalizar_ufs(args.uf)
    municipios = v1.load_json(p.BASE_DIR / "municipios.json")
    cidades = _selecionar(municipios, ufs, args.cidades)
    for uf in ufs:
        if not any(p.uf_of(cidade) == uf for cidade in cidades):
            print(f"aviso: sem municipios para UF {uf}", flush=True)
    if args.limite:
        cidades = cidades[: args.limite]
    rotulo = _rotulo_ufs(ufs)
    if not cidades:
        raise SystemExit(f"nenhuma cidade em {rotulo}")

    out_dir = args.out or _out_dir_padrao(args)
    args.out = out_dir
    args.uf = rotulo
    args.ufs = ufs
    out_dir.mkdir(parents=True, exist_ok=True)

    geo = geo_mod.load_geo()
    counts = _baseline_counts(args.v1_dir) if args.v1_dir else {}
    db_path, _json_path = _progresso_paths(args, out_dir)
    store = Store(db_path)
    store.seed(
        cidades,
        geo=geo,
        baseline_counts=counts,
        prefixar_uf=len(ufs) > 1,
        sufixo=getattr(args, "termo_sufixo", None),
    )
    if args.refazer:
        ids = [int(c["id"]) for c in cidades]
        store.reset(ids)
        store.event("reset", detalhe=f"{len(ids)} cidades")
    return cidades, out_dir, store, geo


def _resumo_final(args, geo: dict) -> dict:
    termos = getattr(args, "termos", None)
    resumo = cons.consolidar(
        args.out,
        args.uf,
        args.termo,
        geo=geo,
        v1_dir=(args.v1_dir if args.v1_dir and args.v1_dir.exists() else None),
        ufs=args.ufs,
        termos=list(termos) if termos and len(termos) > 1 else None,
    )
    return resumo


def _alertar(args, out_dir: Path) -> None:
    """Gera ``_alertas.json`` apos a consolidacao final (nunca por termo)."""
    baseline = getattr(args, "baseline", None)
    if not baseline:
        return
    from . import alerta

    resultado = alerta.gerar_alertas(
        Path(baseline), Path(out_dir), getattr(args, "alerta_minimo", 1)
    )
    resumo = resultado["resumo"]
    estado = "disparado" if resultado["disparado"] else "abaixo do minimo"
    Log(Path(out_dir) / "_log.txt")(
        f"alerta: {resumo['novos']} novos, {resumo['removidos']} removidos ({estado})"
    )


def _export_final(out_dir: Path, args=None) -> None:
    db_path, json_path = _progresso_paths(args, out_dir)
    if not db_path.exists():
        # nao criar DB/JSON de um termo que nunca rodou
        return
    store = Store(db_path)
    try:
        store.export_progress(json_path)
    finally:
        store.close()


def _run_single(args) -> int:
    cidades, out_dir, store, geo = _preparar(args)
    if getattr(args, "pular_sem_pendentes", False) and not store.tem_pendentes():
        store.close()
        Log(out_dir / "_log.txt")(f"termo {args.termo}: sem cidades pendentes; pulando")
        return 0
    store.close()
    if args.consolidar:
        _export_final(out_dir, args)
        resumo = _resumo_final(args, geo)
        Log(out_dir / "_log.txt")(
            f"consolidado: {resumo['unicos']} unicos, {resumo['filtrados']} do termo"
        )
        _alertar(args, out_dir)
        return 0
    worker = Worker(args, worker_id=1)
    code = worker.run()
    _export_final(out_dir, args)
    if getattr(args, "consolidar_por_termo", True):
        resumo = _resumo_final(args, geo)
        Log(out_dir / "_log.txt")(
            f"fim: {resumo['cidades']} cidades, {resumo['unicos']} unicos, "
            f"{resumo['filtrados']} do termo, {resumo['saturadas']} saturadas"
        )
        _alertar(args, out_dir)
    else:
        st = _stats(out_dir, args)
        Log(out_dir / "_log.txt")(
            f"fim do termo {args.termo}: {st.get('por_status', {})} | "
            f"{st.get('lugares', 0)} lugares | {st.get('paginas', 0)} paginas"
        )
    return code


def _worker_entry(args, worker_id: int, stop_event) -> int:
    configure_stdio()
    worker = Worker(args, worker_id=worker_id, stop_event=stop_event)
    return worker.run()


MAX_REINICIOS = 2


def _fechar_chrome(port: int) -> bool:
    """Fecha o Chrome de um worker morto via CDP (Browser.close)."""
    from main import cdp_version
    from playwright.sync_api import sync_playwright

    from .util import sem_rede

    if sem_rede() or not cdp_version(port):
        return False
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}", timeout=10_000)
            try:
                browser.new_browser_cdp_session().send("Browser.close")
            except Exception:
                pass  # a conexao cai junto com o Chrome
        return True
    except Exception:
        return False


def _recuperar_worker(args, out_dir: Path, worker_id: int) -> list[str]:
    db_path, _json_path = _progresso_paths(args, out_dir)
    store = Store(db_path)
    try:
        liberadas = store.release_worker(f"w{worker_id}")
        store.event("worker_caiu", worker=f"w{worker_id}", nivel="aviso",
                    detalhe=", ".join(liberadas))
    finally:
        store.close()
    _fechar_chrome(_worker_port(args, worker_id))
    return liberadas


def _run_multi(args) -> int:
    cidades, out_dir, store, geo = _preparar(args)
    if getattr(args, "pular_sem_pendentes", False) and not store.tem_pendentes():
        store.close()
        Log(out_dir / "_log.txt", prefix="[sup]")(
            f"termo {args.termo}: sem cidades pendentes; pulando"
        )
        return 0
    store.close()
    if args.consolidar:
        _export_final(out_dir, args)
        resumo = _resumo_final(args, geo)
        Log(out_dir / "_log.txt")(
            f"consolidado: {resumo['unicos']} unicos, {resumo['filtrados']} do termo"
        )
        _alertar(args, out_dir)
        return 0

    ctx = mp.get_context("spawn")
    stop_event = ctx.Event()
    log = Log(out_dir / "_log.txt", prefix="[sup]")

    def iniciar(wid: int):
        proc = ctx.Process(
            target=_worker_entry, args=(args, wid, stop_event), name=f"maps-v2-w{wid}"
        )
        proc.start()
        return proc

    running = {wid: iniciar(wid) for wid in range(1, args.workers + 1)}
    codigos: dict[int, int | None] = {}
    reinicios: Counter = Counter()
    try:
        while running:
            for wid, proc in list(running.items()):
                if proc.is_alive():
                    continue
                proc.join()
                codigo = proc.exitcode
                codigos[wid] = codigo
                del running[wid]
                # 42 (bloqueio) e 43 (erros seguidos) sao paradas de proposito:
                # reiniciar o worker so continuaria batendo no Google.
                if codigo in (0, 42, CODIGO_ERROS_SEGUIDOS) or stop_event.is_set():
                    continue
                # Worker caiu (kill, crash do Chrome...): sem isso as cidades dele
                # ficam em_andamento ate a lease vencer e o Chrome fica orfao.
                liberadas = _recuperar_worker(args, out_dir, wid)
                log(
                    f"w{wid} caiu (codigo {codigo}); {len(liberadas)} cidade(s) "
                    f"devolvida(s) a fila: {liberadas[:5]}"
                )
                if codigo != 130 and reinicios[wid] < MAX_REINICIOS:
                    reinicios[wid] += 1
                    log(f"reiniciando w{wid} ({reinicios[wid]}/{MAX_REINICIOS})")
                    running[wid] = iniciar(wid)
            time.sleep(0.5)
    except KeyboardInterrupt:
        stop_event.set()
        for proc in running.values():
            proc.join(timeout=15)
        raise

    _export_final(out_dir, args)
    if getattr(args, "consolidar_por_termo", True):
        resumo = _resumo_final(args, geo)
        Log(out_dir / "_log.txt")(
            f"fim multiworker: {resumo['cidades']} cidades, {resumo['unicos']} unicos, "
            f"{resumo['filtrados']} do termo, {resumo['saturadas']} saturadas | "
            f"codigos={codigos} reinicios={dict(reinicios)}"
        )
        _alertar(args, out_dir)
    else:
        st = _stats(out_dir, args)
        Log(out_dir / "_log.txt", prefix="[sup]")(
            f"fim do termo {args.termo} (multiworker): {st.get('por_status', {})} | "
            f"{st.get('lugares', 0)} lugares | codigos={codigos}"
        )
    if any(code not in (0, None) for code in codigos.values()):
        if any(code == 130 for code in codigos.values()):
            return 130
        if any(code == 42 for code in codigos.values()):
            return 42
        if any(code == CODIGO_ERROS_SEGUIDOS for code in codigos.values()):
            return CODIGO_ERROS_SEGUIDOS
        return 1
    return 0


def _run_termos(args) -> int:
    """Uma passada completa por termo no mesmo out_dir e uma consolidacao final."""
    rotulo = "+".join(args.termos)
    out_dir = args.out or _out_dir_padrao(args)
    args.out = out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    args.pular_sem_pendentes = True
    args.consolidar_por_termo = False
    log = Log(out_dir / "_log.txt")

    if args.consolidar:
        for termo in args.termos:
            args.termo = termo
            args.termo_sufixo = p.slug(termo)
            _export_final(out_dir, args)
        args.termo = rotulo
        resumo = _resumo_final(args, geo_mod.load_geo())
        log(f"consolidado: {resumo['unicos']} unicos, {resumo['filtrados']} do termo")
        _alertar(args, out_dir)
        return 0

    codigos: list[int] = []
    aborto = 0
    for pos, termo in enumerate(args.termos, 1):
        args.termo = termo
        args.termo_sufixo = p.slug(termo)
        log(f"termo {pos}/{len(args.termos)}: {termo} (_progresso-{args.termo_sufixo})")
        if args.workers > 1:
            codigo = _run_multi(args)
        else:
            codigo = _run_single(args)
        codigos.append(codigo)
        _export_final(out_dir, args)
        if codigo in (42, CODIGO_ERROS_SEGUIDOS, 130):
            aborto = codigo
            log(
                f"termo {pos}/{len(args.termos)} abortado (codigo {codigo}); "
                "termos seguintes nao serao executados"
            )
            break
    args.termo = rotulo
    resumo = _resumo_final(args, geo_mod.load_geo())
    log(
        f"fim multi-termo: {resumo['cidades']} cidades, {resumo['unicos']} unicos, "
        f"{resumo['filtrados']} do termo, {resumo['saturadas']} saturadas | termos={rotulo}"
        + (f" | abortado={aborto}" if aborto else "")
    )
    _alertar(args, out_dir)
    if any(code == 130 for code in codigos):
        return 130
    if any(code == 42 for code in codigos):
        return 42
    return next((code for code in codigos if code), 0)


def main(argv=None) -> int:
    configure_stdio()
    args = parse_args(argv)
    if args.baseline and not Path(args.baseline).is_dir():
        print(f"baseline nao encontrado: {args.baseline}")
        return 2
    if args.engine == "dom":
        print("engine dom: use o batch.py da v1 (--engine dom sera ligado ao fallback em F2).")
        return 2
    if args.tiling:
        from .tiling import TilingRunner

        if not args.out or not (Path(args.out) / "_progresso.db").exists():
            print("--tiling precisa de --out apontando para uma varredura v2 existente")
            return 2
        # TilingRunner monta a fila a partir do --out, mas --cidades/--ufs ainda
        # precisam ser validados (ambiguidade de homonimos aborta aqui).
        _selecionar(v1.load_json(p.BASE_DIR / "municipios.json"), args.ufs, args.cidades)
        codigo = TilingRunner(args).run()
        geo = geo_mod.load_geo()
        _export_final(Path(args.out))
        resumo = _resumo_final(args, geo)
        Log(Path(args.out) / "_log.txt", prefix="[tiling]")(
            f"fim: {resumo['cidades']} cidades, {resumo['unicos']} unicos, "
            f"{resumo['filtrados']} do termo"
        )
        _alertar(args, Path(args.out))
        return codigo
    if len(args.termos) > 1:
        return _run_termos(args)
    if args.workers > 1:
        return _run_multi(args)
    return _run_single(args)


if __name__ == "__main__":
    raise SystemExit(main())
