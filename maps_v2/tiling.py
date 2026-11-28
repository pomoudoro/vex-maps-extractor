"""F4: cobertura por tiles (quadtree) nas cidades grandes.

A consulta principal ("pizzaria em X, SP, Brasil") ignora o viewport e o
endpoint devolve no maximo ~150-200 lugares. Sem o nome da cidade
("pizzaria"), o Maps respeita o viewport: cada tile de ~6 km rende 100-150
lugares com mediana a ~1,3 km do centro (sonda de 29/10). Entao: grade de
tiles dentro do poligono IBGE do municipio; tile que rende >= split lugares
e dividido em 4 ate passo_min_km.

    .venv/Scripts/python.exe run_parallel.py --uf SP --out out/batch-SP-pizzaria-v2-f35 --tiling
"""

from __future__ import annotations

import gzip
import json
import math
import time
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from . import geo as geo_mod
from . import parse as p
from .collector import CityState
from .endpoint import BlockedError, EndpointClient
from .store import Store
from .template import capture_template, refresh_needed
from .util import (
    BASE_DIR,
    Log,
    TokenBucket,
    atomic_write_gzip_jsonl,
    atomic_write_json,
    haversine_km,
    now_iso,
    read_json,
)

MALHAS_DIR = BASE_DIR / "malhas"
IBGE_MALHA = (
    "https://servicodados.ibge.gov.br/api/v3/malhas/municipios/{id}"
    "?formato=application/vnd.geo%2Bjson&qualidade=intermediaria"
)
KM_LAT = 111.0


# -- geometria ----------------------------------------------------------------

def carregar_malha(ibge_id: int, cache_dir: Path = MALHAS_DIR) -> list[list[tuple[float, float]]]:
    """Aneis externos (lng, lat) do municipio; baixa do IBGE uma vez e guarda em cache."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{int(ibge_id)}.json"
    if not path.exists():
        with urllib.request.urlopen(IBGE_MALHA.format(id=int(ibge_id)), timeout=30) as resp:
            raw = resp.read()
        if raw[:2] == b"\x1f\x8b":  # o IBGE responde gzip mesmo sem Accept-Encoding
            raw = gzip.decompress(raw)
        json.loads(raw)  # nao grava cache invalido
        path.write_bytes(raw)
    data = json.loads(path.read_text(encoding="utf-8"))
    aneis = []
    for feat in data.get("features") or []:
        geom = feat.get("geometry") or {}
        polys = geom.get("coordinates") or []
        if geom.get("type") == "Polygon":
            polys = [polys]
        for poly in polys:
            if poly:
                aneis.append([(float(x), float(y)) for x, y in poly[0]])
    if not aneis:
        raise ValueError(f"malha vazia para {ibge_id}")
    return aneis


def dentro(lng: float, lat: float, aneis) -> bool:
    """Ray casting em qualquer anel externo."""
    for anel in aneis:
        inside = False
        j = len(anel) - 1
        for i in range(len(anel)):
            xi, yi = anel[i]
            xj, yj = anel[j]
            if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
                inside = not inside
            j = i
        if inside:
            return True
    return False


def _toca(lat: float, lng: float, passo_km: float, aneis) -> bool:
    """Tile entra se o centro ou um canto cai no municipio, ou se um vertice do
    municipio cai no tile (municipio pequeno inteiro dentro de um tile, ex.: Poa)."""
    meio_lat = passo_km / 2 / KM_LAT
    meio_lng = passo_km / 2 / (KM_LAT * math.cos(math.radians(lat)))
    pontos = [(lat, lng)] + [
        (lat + a * meio_lat, lng + b * meio_lng) for a in (-1, 1) for b in (-1, 1)
    ]
    if any(dentro(x_lng, x_lat, aneis) for x_lat, x_lng in pontos):
        return True
    return any(
        abs(y - lat) <= meio_lat and abs(x - lng) <= meio_lng for anel in aneis for x, y in anel
    )


def grade(aneis, passo_km: float) -> list[dict]:
    lngs = [x for anel in aneis for x, _ in anel]
    lats = [y for anel in aneis for _, y in anel]
    lat0, lat1 = min(lats), max(lats)
    lng0, lng1 = min(lngs), max(lngs)
    dlat = passo_km / KM_LAT
    tiles = []
    i = 0
    lat = lat0 + dlat / 2
    while lat - dlat / 2 < lat1:
        dlng = passo_km / (KM_LAT * math.cos(math.radians(lat)))
        j = 0
        lng = lng0 + dlng / 2
        while lng - dlng / 2 < lng1:
            if _toca(lat, lng, passo_km, aneis):
                tiles.append({"chave": f"{i}.{j}", "lat": round(lat, 6), "lng": round(lng, 6),
                              "passo_km": passo_km, "nivel": 0})
            j += 1
            lng += dlng
        i += 1
        lat += dlat
    return tiles


def filhos(tile: dict, aneis) -> list[dict]:
    passo = tile["passo_km"] / 2
    dlat = passo / 2 / KM_LAT
    dlng = passo / 2 / (KM_LAT * math.cos(math.radians(tile["lat"])))
    out = []
    for k, (a, b) in enumerate(((-1, -1), (-1, 1), (1, -1), (1, 1))):
        lat, lng = tile["lat"] + a * dlat, tile["lng"] + b * dlng
        if _toca(lat, lng, passo, aneis):
            out.append({"chave": f"{tile['chave']}/{k}", "lat": round(lat, 6), "lng": round(lng, 6),
                        "passo_km": passo, "nivel": tile["nivel"] + 1})
    return out


def dist_do_tile(passo_km: float) -> int:
    # sonda: passo 6 km com 1d=5000 m rendeu tiles com pouca sobreposicao
    return max(1500, int(round(passo_km * 850)))


# -- coleta -------------------------------------------------------------------

@dataclass
class TileState(CityState):
    """Paginacao de um tile: consulta so com o termo e vistos compartilhado com a cidade."""

    tile: dict = field(default_factory=dict)

    @property
    def consultas(self) -> list[str]:
        return [self.termo]

    @property
    def retornados(self) -> int:
        return sum(pg.n for pg in self.pages)


class VistosCidade(dict):
    """Places da cidade, mas `in` tambem consulta os ja achados em qualquer cidade.

    Tile de borda (Campinas) traz places de Valinhos; quando Valinhos rodar, esses
    contam como repetidos e o tile para em `sem_novos` em vez de paginar a toa.
    """

    def __init__(self, proprios: dict, global_ids: set):
        super().__init__(proprios)
        self.global_ids = global_ids

    def __contains__(self, pid) -> bool:
        return dict.__contains__(self, pid) or pid in self.global_ids

    def __setitem__(self, pid, place) -> None:
        dict.__setitem__(self, pid, place)
        self.global_ids.add(pid)


@dataclass
class CidadeTiling:
    row: dict
    pasta: Path
    index: dict
    vistos: dict
    centro: tuple[float, float]
    aneis: list
    fila: deque
    paginas: list[dict] = field(default_factory=list)
    requisicoes: int = 0
    novos: int = 0
    tiles_feitos: int = 0
    ativos: int = 0


class TilingRunner:
    def __init__(self, args):
        self.args = args
        self.out_dir = Path(args.out)
        self.store = Store(self.out_dir / "_progresso.db")
        self.log = Log(self.out_dir / "_log.txt", prefix="[tiling]")
        self.metric_path = self.out_dir / "_metricas-tiling.jsonl"
        self.geo = geo_mod.load_geo()
        self.sessao = time.strftime("%Y%m%d-%H%M%S")
        self.global_ids = self._ids_da_pasta()

    def _ids_da_pasta(self) -> set:
        ids = set()
        for index in self.out_dir.glob("*/index.json"):
            try:
                ids.update(x["place_id"] for x in read_json(index).get("lugares") or [] if x.get("place_id"))
            except Exception:
                continue
        return ids

    # -- selecao ---------------------------------------------------------------

    def _cidades(self) -> list[dict]:
        from .runner import _cidade_qualificada

        ufs = list(getattr(self.args, "ufs", None) or [self.args.uf])
        placeholders = ",".join("?" for _ in ufs)
        rows = self.store.conn.execute(
            f"SELECT * FROM cidades WHERE status IN ('ok','parcial') "
            f"AND uf IN ({placeholders}) ORDER BY lugares DESC",
            tuple(ufs),
        ).fetchall()
        alvo = []
        for bruto in (self.args.cidades or "").split(","):
            nome, uf = _cidade_qualificada(bruto)
            if nome:
                alvo.append((p.norm(nome), uf))
        out = []
        for row in map(dict, rows):
            if alvo:
                nome = p.norm(row["nome"])
                if any(nome == alvo_nome and (uf is None or str(row["uf"]).upper() == uf)
                       for alvo_nome, uf in alvo):
                    out.append(row)
                continue
            tiles = self.store.tiles(row["id"])
            # retomada: cidade com tiles ja semeados continua mesmo que tenha crescido
            if tiles or (row["lugares"] or 0) >= self.args.tiling_min:
                out.append(row)
        if alvo and not out:
            self.log(f"--cidades sem correspondencia no store: {self.args.cidades}")
        return out

    def _preparar(self, row: dict) -> CidadeTiling | None:
        pasta = self.out_dir / row["slug"]
        index_path = pasta / "index.json"
        if not index_path.exists():
            self.log(f"{row['nome']}: sem index.json; pulando")
            return None
        index = read_json(index_path)
        vistos = VistosCidade(
            {x["place_id"]: x for x in index.get("lugares") or [] if x.get("place_id")},
            self.global_ids,
        )
        try:
            aneis = carregar_malha(row["id"])
        except Exception as exc:
            self.log(f"{row['nome']}: sem malha IBGE ({exc}); pulando")
            return None
        if not self.store.tiles(row["id"]):
            semente = grade(aneis, self.args.tile_km)
            self.store.add_tiles(row["id"], semente)
            self.log(f"{row['nome']}: {len(semente)} tile(s) de {self.args.tile_km:g} km semeados")
        if self.args.tiling_reabrir:
            self._reabrir(row["id"], aneis)
        pendentes = self.store.tiles(row["id"], status="pendente")
        g = (self.geo.get("municipios") or {}).get(str(row["id"])) or {}
        centro = (float(g.get("lat") or row["lat"]), float(g.get("lng") or row["lng"]))
        return CidadeTiling(row=row, pasta=pasta, index=index, vistos=vistos, centro=centro,
                            aneis=aneis, fila=deque(pendentes))

    def _reabrir(self, cidade_id: int, aneis) -> None:
        """Divide tiles `ok` que ficaram cheios so por causa do passo minimo antigo."""
        for t in self.store.tiles(cidade_id, status="ok"):
            if (t["retornados"] or 0) >= self.args.tile_split and t["passo_km"] / 2 >= self.args.tile_min_km:
                self.store.finish_tile(cidade_id, t["chave"], "dividido", retornados=t["retornados"],
                                       novos=t["novos"], paginas=t["paginas"], parada=t["parada"])
                self.store.add_tiles(cidade_id, filhos(t, aneis))

    # -- execucao ------------------------------------------------------------

    def run(self) -> int:
        from main import BrowserSession

        args = self.args
        cidades = self._cidades()
        self.log(
            f"inicio: {len(cidades)} cidade(s) | tile {args.tile_km:g} km, divide se >= "
            f"{args.tile_split}, minimo {args.tile_min_km:g} km | orcamento {args.tiling_max_req} req/cidade"
        )
        if not cidades:
            return 0
        bs = BrowserSession(chrome=args.chrome, profile=f"{args.profile_base}-tiling",
                            port=args.port_base + 20, keep_open=args.manter_chrome)
        page = bs.__enter__()
        codigo = 0
        try:
            ufs = list(getattr(args, "ufs", None) or [args.uf])
            if "SP" in ufs:
                self.seed_cidade, self.seed_uf = "São Paulo", "SP"
            else:
                self.seed_cidade, self.seed_uf = cidades[0]["nome"], cidades[0]["uf"]
            self.template = capture_template(page, self.seed_cidade, self.seed_uf,
                                             args.termo, max_scrolls=10)
            bucket = TokenBucket(args.rate, capacity=max(2.0, float(args.concurrency)))
            self.client = EndpointClient(page, bucket=bucket, max_retries=3, debug=args.debug)
            inicio = time.monotonic()
            for n, row in enumerate(cidades, 1):
                cid = self._preparar(row)
                if cid is None:
                    continue
                antes = len(cid.vistos)
                self._cidade(cid)
                self.log(
                    f"  [{n}/{len(cidades)}] {row['nome']}: {antes} -> {len(cid.vistos)} lugares "
                    f"(+{len(cid.vistos) - antes}) | {cid.tiles_feitos} tile(s) | {cid.requisicoes} req"
                )
                if args.max_minutos and time.monotonic() - inicio > args.max_minutos * 60:
                    self.log("max-minutos atingido; parando (retome com o mesmo comando)")
                    break
        except BlockedError as exc:
            self.log(f"BLOQUEIO: {exc.motivo} - parada segura (retome depois)")
            codigo = 42
        except KeyboardInterrupt:
            self.log("interrompido pelo usuario")
            codigo = 130
        finally:
            try:
                bs.__exit__(None, None, None)
            except Exception:
                pass
            self.store.export_progress(self.out_dir / "_progresso.json")
            self.store.close()
        return codigo

    def _cidade(self, cid: CidadeTiling) -> None:
        args = self.args
        ativos: list[TileState] = []
        ultimo_save = time.monotonic()
        try:
            while cid.fila or ativos:
                while cid.fila and len(ativos) < args.concurrency and cid.requisicoes < args.tiling_max_req:
                    t = cid.fila.popleft()
                    ativos.append(TileState(
                        cidade={"id": cid.row["id"], "nome": cid.row["nome"]}, uf=cid.row["uf"],
                        termo=args.termo, lat=t["lat"], lng=t["lng"],
                        dist_m=dist_do_tile(t["passo_km"]), vistos=cid.vistos, tile=t,
                    ))
                if not ativos:
                    break  # orcamento esgotado: o que sobrou fica pendente para retomar
                if refresh_needed(self.template, max_age_s=args.template_refresh_min * 60,
                                  max_cities=10**9, cidades_feitas=0):
                    try:
                        self.template = capture_template(self.client.page, self.template.seed_city,
                                                         self.seed_uf, args.termo, max_scrolls=10)
                    except BlockedError:
                        raise
                    except Exception as exc:
                        self.log(f"aviso: falha ao renovar template ({exc})")
                reqs = [(st.offset, st.next_url(self.template)) for st in ativos]
                results = self.client.fetch_batch(reqs)
                cid.requisicoes += len(results)
                for st, res in zip(list(ativos), results):
                    antes = set(cid.vistos)
                    novos = st.apply_page(res)
                    self._marcar_novos(cid, st, set(cid.vistos) - antes)
                    self._metrica(cid, st, res, novos)
                    cid.paginas.append({
                        "tile": st.tile["chave"], "offset": st.pages[-1].offset, "status": res.status,
                        "n": len(res.places), "novos": novos, "elapsed_ms": res.elapsed_ms,
                        "error": res.error, "payload": res.payload,
                    })
                    if st.done:
                        ativos.remove(st)
                        self._fim_tile(cid, st)
                if time.monotonic() - ultimo_save > 30:
                    self._salvar(cid)
                    ultimo_save = time.monotonic()
        finally:
            # tiles em voo (bloqueio/ctrl-c) continuam pendentes no SQLite
            self._salvar(cid)

    def _marcar_novos(self, cid: CidadeTiling, st: TileState, pids: set) -> None:
        for pid in pids:
            place = cid.vistos[pid]
            p.enrich_place(place, cid.row["nome"], cid.row["uf"])
            place["consulta"] = "tile"
            place["tile"] = st.tile["chave"]
            coords = place.get("coordenadas") or {}
            if coords.get("lat") is not None:
                place["dist_centro_km"] = round(
                    haversine_km(cid.centro[0], cid.centro[1], coords["lat"], coords["lng"]), 2
                )
            cid.novos += 1

    def _fim_tile(self, cid: CidadeTiling, st: TileState) -> None:
        t = st.tile
        novos_tile = sum(pg.novos for pg in st.pages)
        divide = (
            st.retornados >= self.args.tile_split
            and t["passo_km"] / 2 >= self.args.tile_min_km
            and st.stop_reason != "erro"
        )
        status = "erro" if st.stop_reason == "erro" else ("dividido" if divide else "ok")
        self.store.finish_tile(cid.row["id"], t["chave"], status, retornados=st.retornados,
                               novos=novos_tile, paginas=len(st.pages), parada=st.stop_reason)
        cid.tiles_feitos += 1
        if divide:
            kids = filhos(t, cid.aneis)
            self.store.add_tiles(cid.row["id"], kids)
            cid.fila.extend(kids)

    def _metrica(self, cid: CidadeTiling, st: TileState, res, novos: int) -> None:
        row = {
            "ts": now_iso(), "worker": "tiling", "cidade": cid.row["nome"], "tile": st.tile["chave"],
            "offset": st.pages[-1].offset, "status": res.status, "ok": res.ok, "n": len(res.places),
            "novos": novos, "bytes": res.bytes, "elapsed_ms": res.elapsed_ms, "error": res.error,
        }
        try:
            with self.metric_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _salvar(self, cid: CidadeTiling) -> None:
        lugares = list(cid.vistos.values())
        for i, place in enumerate(lugares, 1):
            place["ordem"] = i
        tiles = self.store.tiles(cid.row["id"])
        resumo_tiles = {
            "tiles": len(tiles),
            "por_status": {s: sum(1 for t in tiles if t["status"] == s) for s in {t["status"] for t in tiles}},
            "paginas": sum(t["paginas"] or 0 for t in tiles),
            "novos": sum(t["novos"] or 0 for t in tiles),
            "passo_km": self.args.tile_km,
            "atualizado_em": now_iso(),
        }
        cid.index["lugares"] = lugares
        cid.index["total_lugares"] = len(lugares)
        cid.index["tiling"] = resumo_tiles
        atomic_write_json(cid.pasta / "index.json", cid.index)
        if cid.paginas:
            atomic_write_gzip_jsonl(cid.pasta / "search" / f"tiles-{self.sessao}.jsonl.gz", cid.paginas)
        paginas_base = int(cid.index.get("paginas") or 0)
        self.store.set_city_counts(cid.row["id"], len(lugares), paginas_base + resumo_tiles["paginas"])
