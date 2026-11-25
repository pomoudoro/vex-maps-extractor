"""Leitor único dos datasets produzidos pelos motores v1 e v2.

Reconhece os três layouts gravados em disco:

* ``consolidado``  — ``_lugares_unicos.jsonl`` (v1 em lote ou v2);
* ``index_unico``  — ``index.json`` na raiz (v1 de cidade única);
* ``cidades``      — ``<cidade>/index.json`` (v2 sem consolidar).

A normalização é independente de ``server.datasource`` para o CLI não depender
do FastAPI. As regras de ``identity_key``, porém, replicam as do servidor para
que os dois leitores enxerguem o mesmo lugar.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

__all__ = [
    "LAYOUT_CIDADES",
    "LAYOUT_CONSOLIDADO",
    "LAYOUT_INDEX_UNICO",
    "DatasetPlace",
    "DatasetScan",
    "identity_key",
    "iter_places",
    "load_places",
    "normalize_site",
    "scan_dataset",
]

LAYOUT_CONSOLIDADO = "consolidado"
LAYOUT_INDEX_UNICO = "index_unico"
LAYOUT_CIDADES = "cidades"

ORIGEM_V1 = "v1"
ORIGEM_V2 = "v2"
ORIGEM_DESCONHECIDO = "desconhecido"

# Chaves que só existem no consolidado do motor v2 (batch.py da v1 grava 20
# campos e nenhuma delas).
_MARCAS_V2 = ("engine", "cidade_principal", "whatsapp_url")

_ESQUEMA_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]*):")

_CAMPOS_PREENCHIVEIS = ("site", "telefone", "whatsapp", "cidade", "uf")


@dataclass(frozen=True)
class DatasetPlace:
    """Lugar normalizado, independente do layout de origem."""

    place_id: str | None
    nome: str
    site: str | None
    cidade: str | None
    uf: str | None
    telefone: str | None
    whatsapp: str | None
    endereco: str | None
    categoria: str | None
    origem: str
    layout: str
    registro: dict


@dataclass
class DatasetScan:
    """Resultado da varredura de um diretório de dataset."""

    layout: str
    origem: str
    places: list[DatasetPlace]
    arquivos: list[Path]
    avisos: list[str]


# --------------------------------------------------------------------------- #
# Normalização de campos
# --------------------------------------------------------------------------- #

def _texto(raw: object) -> str | None:
    """Texto sem espaços nas pontas; vazio vira ``None``."""
    if raw is None:
        return None
    texto = str(raw).strip()
    return texto or None


def _pid(raw: object) -> str | None:
    """``place_id`` como string não vazia (com strip) ou ``None``."""
    return _texto(raw)


def _categoria(row: dict) -> str | None:
    """``categoria`` direta; sem ela, a primeira de ``categorias``."""
    categoria = _texto(row.get("categoria"))
    if categoria:
        return categoria
    categorias = row.get("categorias")
    if isinstance(categorias, list):
        for item in categorias:
            texto = _texto(item)
            if texto:
                return texto
    return None


def _norm(texto: object) -> str:
    """Réplica de ``server.datasource.norm``: NFKD, sem acento, casefold, strip."""
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in texto if not unicodedata.combining(c)).casefold().strip()


def identity_key(p: DatasetPlace) -> str:
    """Chave de identidade: ``place_id`` ou ``nome|endereco`` normalizados.

    Sem ``place_id`` e sem nome/endereço, devolve string vazia (registro não
    deduplicável).
    """
    if p.place_id:
        return p.place_id
    nome = _norm(p.nome)
    endereco = _norm(p.endereco)
    if not nome and not endereco:
        return ""
    return f"{nome}|{endereco}"


def normalize_site(raw: object) -> str | None:
    """Normaliza o site: sem esquema vira ``https://``; esquema estranho vira None."""
    if not isinstance(raw, str):
        return None
    texto = raw.strip()
    if not texto:
        return None
    if texto.startswith("//"):
        return "https:" + texto
    esquema = _ESQUEMA_RE.match(texto)
    if esquema:
        if esquema.group(1).lower() not in ("http", "https"):
            return None
        return texto
    return "https://" + texto


# --------------------------------------------------------------------------- #
# Leitura tolerante de arquivos
# --------------------------------------------------------------------------- #

def _motivo(exc: BaseException) -> str:
    """Motivo curto para o aviso de arquivo ignorado."""
    if isinstance(exc, json.JSONDecodeError):
        return f"JSON inválido (linha {exc.lineno})"
    if isinstance(exc, UnicodeDecodeError):
        return "codificação inválida"
    if isinstance(exc, OSError):
        return exc.strerror or "erro de leitura"
    return type(exc).__name__


def _ler_json(path: Path, avisos: list[str]) -> dict | None:
    """Lê um objeto JSON; malformado/não-objeto vira aviso e ``None``."""
    try:
        with path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        avisos.append(f"ignorado: {path}: {_motivo(exc)}")
        return None
    if not isinstance(data, dict):
        avisos.append(f"ignorado: {path}: topo não é objeto")
        return None
    return data


def _ler_jsonl(path: Path, avisos: list[str]) -> list[dict]:
    """Lê JSONL tolerante: linhas inválidas viram aviso e são puladas."""
    linhas: list[dict] = []
    try:
        with path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            for numero, linha in enumerate(fh, 1):
                texto = linha.strip()
                if not texto:
                    continue
                try:
                    row = json.loads(texto)
                except json.JSONDecodeError:
                    avisos.append(f"ignorado: {path}: linha {numero} inválida")
                    continue
                if not isinstance(row, dict):
                    avisos.append(f"ignorado: {path}: linha {numero} não é objeto")
                    continue
                linhas.append(row)
    except OSError as exc:
        avisos.append(f"ignorado: {path}: {_motivo(exc)}")
    return linhas


# --------------------------------------------------------------------------- #
# Detecção de origem e extração de lugares
# --------------------------------------------------------------------------- #

def _origem_index(topo: dict) -> str:
    """Index com ``engine`` no topo é v2; sem ele é v1."""
    return ORIGEM_V2 if "engine" in topo else ORIGEM_V1


def _origem_consolidado(row: dict) -> str:
    """Consolidado com marcas exclusivas da v2; caso contrário é batch v1."""
    return ORIGEM_V2 if any(chave in row for chave in _MARCAS_V2) else ORIGEM_V1


def _place_consolidado(row: dict, origem: str) -> DatasetPlace:
    """Linha do ``_lugares_unicos.jsonl`` -> :class:`DatasetPlace`."""
    return DatasetPlace(
        place_id=_pid(row.get("place_id")),
        nome=_texto(row.get("nome")) or "",
        site=normalize_site(row.get("site")),
        cidade=_texto(row.get("cidade")),
        uf=_texto(row.get("uf")),
        telefone=_texto(row.get("telefone")),
        whatsapp=_texto(row.get("whatsapp")),
        endereco=_texto(row.get("endereco")),
        categoria=_categoria(row),
        origem=origem,
        layout=LAYOUT_CONSOLIDADO,
        registro=row,
    )


def _place_index(place: dict, topo: dict, origem: str, layout: str) -> DatasetPlace:
    """``lugares[]`` de um ``index.json`` -> :class:`DatasetPlace`.

    ``cidade``/``uf`` vêm do topo do arquivo. ``cidade_endereco`` do lugar não
    substitui a cidade da coleta: o enriquecedor usa a cidade buscada.
    """
    return DatasetPlace(
        place_id=_pid(place.get("place_id")),
        nome=_texto(place.get("nome")) or "",
        site=normalize_site(place.get("site")),
        cidade=_texto(topo.get("cidade")),
        uf=_texto(topo.get("estado")),
        telefone=_texto(place.get("telefone")),
        whatsapp=_texto(place.get("whatsapp")),
        endereco=_texto(place.get("endereco")),
        categoria=_categoria(place),
        origem=origem,
        layout=layout,
        registro=place,
    )


# --------------------------------------------------------------------------- #
# API pública
# --------------------------------------------------------------------------- #

def scan_dataset(dataset_dir: Path) -> DatasetScan:
    """Detecta o layout de ``dataset_dir`` e carrega os lugares normalizados.

    Ordem de detecção: consolidado, ``index.json`` na raiz, pastas de cidade.
    Pastas iniciadas por ``_`` ou ``.`` (``_jobs``, ``_runs``) são ignoradas.
    Arquivos malformados não interrompem: entram em ``avisos``.
    """
    dataset_dir = Path(dataset_dir)
    if not dataset_dir.is_dir():
        raise FileNotFoundError(f"dataset inexistente ou não é diretório: {dataset_dir}")

    avisos: list[str] = []

    consolidado = dataset_dir / "_lugares_unicos.jsonl"
    if consolidado.is_file():
        linhas = _ler_jsonl(consolidado, avisos)
        if linhas:
            origem = _origem_consolidado(linhas[0])
            return DatasetScan(
                layout=LAYOUT_CONSOLIDADO,
                origem=origem,
                places=[_place_consolidado(row, origem) for row in linhas],
                arquivos=[consolidado],
                avisos=avisos,
            )

    raiz = dataset_dir / "index.json"
    if raiz.is_file():
        topo = _ler_json(raiz, avisos)
        lugares = topo.get("lugares") if topo else None
        if isinstance(lugares, list) and lugares:
            origem = _origem_index(topo)
            return DatasetScan(
                layout=LAYOUT_INDEX_UNICO,
                origem=origem,
                places=[
                    _place_index(place, topo, origem, LAYOUT_INDEX_UNICO)
                    for place in lugares
                    if isinstance(place, dict)
                ],
                arquivos=[raiz],
                avisos=avisos,
            )

    try:
        subpastas = sorted(pasta for pasta in dataset_dir.iterdir() if pasta.is_dir())
    except OSError as exc:
        avisos.append(f"ignorado: {dataset_dir}: {_motivo(exc)}")
        subpastas = []

    arquivos: list[Path] = []
    places: list[DatasetPlace] = []
    origem_scan: str | None = None
    for pasta in subpastas:
        if pasta.name.startswith(("_", ".")):
            continue
        arquivo = pasta / "index.json"
        if not arquivo.is_file():
            continue
        topo = _ler_json(arquivo, avisos)
        lugares = topo.get("lugares") if topo else None
        if not isinstance(lugares, list) or not lugares:
            continue
        origem = _origem_index(topo)
        if origem_scan is None:
            origem_scan = origem
        arquivos.append(arquivo)
        places.extend(
            _place_index(place, topo, origem, LAYOUT_CIDADES)
            for place in lugares
            if isinstance(place, dict)
        )

    if arquivos:
        return DatasetScan(
            layout=LAYOUT_CIDADES,
            origem=origem_scan or ORIGEM_DESCONHECIDO,
            places=places,
            arquivos=arquivos,
            avisos=avisos,
        )

    raise ValueError(f"nenhum dataset reconhecido em: {dataset_dir}")


def iter_places(dataset_dir: Path) -> Iterator[DatasetPlace]:
    """Gera todos os lugares na ordem dos arquivos, sem deduplicar."""
    yield from scan_dataset(dataset_dir).places


def _completar(base: DatasetPlace, extra: DatasetPlace) -> DatasetPlace:
    """Copia de ``extra`` só os campos vazios de ``base`` (sem sobrescrever)."""
    mudancas = {
        campo: getattr(extra, campo)
        for campo in _CAMPOS_PREENCHIVEIS
        if not getattr(base, campo) and getattr(extra, campo)
    }
    return replace(base, **mudancas) if mudancas else base


def load_places(dataset_dir: Path) -> list[DatasetPlace]:
    """Carrega e deduplica por :func:`identity_key`, preservando a 1ª ocorrência.

    A duplicata só complementa campos vazios do registro aceito (``site``,
    ``telefone``, ``whatsapp``, ``cidade`` e ``uf``). Registros com chave vazia
    não são deduplicados.
    """
    places = scan_dataset(dataset_dir).places
    posicoes: dict[str, int] = {}
    saida: list[DatasetPlace] = []
    for place in places:
        chave = identity_key(place)
        if not chave:
            saida.append(place)
            continue
        posicao = posicoes.get(chave)
        if posicao is None:
            posicoes[chave] = len(saida)
            saida.append(place)
            continue
        saida[posicao] = _completar(saida[posicao], place)
    return saida
