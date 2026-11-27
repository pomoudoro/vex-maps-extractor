"""Diff entre duas coletas por identidade de lugar (Fase 2C).

Le um ``out_dir`` em qualquer layout (consolidado, CSV, pastas de cidade ou
``index.json`` na raiz), deduplica pela mesma chave do ``consolidate.py`` e
compara os campos do contrato. Nada e escrito sem um destino explicito.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from . import parse as p
from .consolidate import _write_csv
from .util import atomic_write_text, read_json

# Ordem fixa dos campos comparados; o restante da linha (coordenadas, ordem,
# termo, uf_endereco...) fica de fora para nao gerar ruido entre coletas.
CAMPOS_COMPARADOS = [
    "nome", "categoria", "nota", "avaliacoes", "endereco", "bairro", "cep",
    "cidade_endereco", "telefone", "site",
]

CAMPOS_CSV = ["tipo", "chave", "nome", "campo", "antes", "depois"]


class DatasetInvalido(ValueError):
    """Dataset corrompido (index.json/JSONL invalido), nunca lido como vazio."""


def _rotulo(path: Path, dataset: Path) -> str:
    """Caminho do arquivo relativo ao dataset (para a mensagem de erro)."""
    try:
        return path.relative_to(dataset).as_posix()
    except ValueError:
        return path.name


def _invalido(dataset: Path, motivo: str) -> DatasetInvalido:
    return DatasetInvalido(f"dataset invalido: {dataset}: {motivo}")


def _ler_index(path: Path, dataset: Path) -> dict:
    """``index.json`` estrito: objeto com ``lugares`` lista de objetos."""
    rotulo = _rotulo(path, dataset)
    try:
        data = read_json(path)
    except ValueError as exc:  # JSONDecodeError/UnicodeDecodeError
        raise _invalido(dataset, f"{rotulo}: JSON invalido: {exc}") from exc
    if not isinstance(data, dict):
        raise _invalido(dataset, f"{rotulo}: esperado objeto JSON")
    lugares = data.get("lugares")
    if not isinstance(lugares, list):
        raise _invalido(dataset, f"{rotulo}: lugares deve ser lista")
    for posicao, place in enumerate(lugares):
        if not isinstance(place, dict):
            raise _invalido(
                dataset, f"{rotulo}: lugares[{posicao}] deve ser objeto"
            )
    return data


def _carregar_indexes(dir_: Path) -> list[tuple[Path, dict]]:
    """``index.json`` de cada subpasta, validado; corrompido aborta a carga."""
    cidades: list[tuple[Path, dict]] = []
    for pasta in sorted(x for x in dir_.iterdir() if x.is_dir()):
        indice = pasta / "index.json"
        if indice.is_file():
            cidades.append((pasta, _ler_index(indice, dir_)))
    return cidades


def _ler_jsonl(path: Path, dataset: Path) -> list[dict]:
    """JSONL estrito: linha vazia e ignorada; invalida aborta com arquivo:linha."""
    linhas: list[dict] = []
    try:
        with path.open("r", encoding="utf-8-sig") as fh:
            for numero, linha in enumerate(fh, 1):
                texto = linha.strip()
                if not texto:
                    continue
                try:
                    row = json.loads(texto)
                except json.JSONDecodeError as exc:
                    raise _invalido(
                        dataset,
                        f"{_rotulo(path, dataset)}:{numero}: JSON invalido: {exc.msg}",
                    ) from exc
                if not isinstance(row, dict):
                    raise _invalido(
                        dataset,
                        f"{_rotulo(path, dataset)}:{numero}: esperado objeto JSON",
                    )
                linhas.append(row)
    except UnicodeDecodeError as exc:
        # errors='strict': bytes invalidos abortam em vez de virar U+FFFD e
        # ainda parsear uma linha adulterada.
        raise _invalido(
            dataset,
            f"{_rotulo(path, dataset)}: UTF-8 invalido: {exc.reason}",
        ) from exc
    return linhas


def _ler_csv(path: Path) -> list[dict]:
    """CSV no formato do consolidado (UTF-8 com BOM)."""
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return [
            dict(row) for row in csv.DictReader(fh)
            if any(valor not in (None, "") for valor in row.values())
        ]


def _campo(linha: dict, campo: str) -> str:
    """Valor textual do campo; numero vira texto, colecao e erro claro."""
    valor = linha.get(campo)
    if valor is None:
        return ""
    if isinstance(valor, str):
        return valor
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return str(valor)
    raise ValueError(
        f"campo {campo!r} invalido: esperado texto, veio {type(valor).__name__}"
    )


def _chave(linha: dict) -> str:
    """Identidade do lugar: ``place_id`` ou ``nome|endereco`` normalizados.

    Mesma regra do dedupe do ``consolidate.py`` e de
    ``server.datasource._chave_sem_pid``; a normalizacao reaproveita
    :func:`maps_v2.parse.norm` (sem acento, casefold, strip).
    """
    place_id = _campo(linha, "place_id").strip()
    nome = p.norm(_campo(linha, "nome"))
    endereco = p.norm(_campo(linha, "endereco"))
    if place_id:
        return place_id
    if not nome and not endereco:
        return ""
    return f"{nome}|{endereco}"


def _dedupe_linhas(linhas: list[dict], dataset: Path) -> list[dict]:
    """Deduplica pela chave, preservando a primeira ocorrencia."""
    vistos: set[str] = set()
    unicos: list[dict] = []
    for posicao, linha in enumerate(linhas, 1):
        try:
            chave = _chave(linha)
        except ValueError as exc:
            raise _invalido(dataset, f"linha {posicao}: {exc}") from exc
        if chave:
            if chave in vistos:
                continue
            vistos.add(chave)
        unicos.append(linha)
    return unicos


def _linha_de_index(place: dict, pasta: str, data: dict) -> dict:
    """Lugar de um ``index.json`` + contexto do topo (cidade/UF/termo/pasta)."""
    linha = dict(place)
    categorias = place.get("categorias")
    if not linha.get("categoria") and isinstance(categorias, list):
        for categoria in categorias:
            if str(categoria or "").strip():
                linha["categoria"] = categoria
                break
    contexto = {
        "cidade": data.get("cidade") or pasta,
        "uf": data.get("estado"),
        "termo": data.get("termo"),
        "pasta": pasta,
    }
    for campo, valor in contexto.items():
        if not linha.get(campo):
            linha[campo] = valor
    return linha


def carregar_lugares(dir_: Path) -> list[dict]:
    """Le um out_dir em qualquer layout e devolve linhas deduplicadas.

    Preferencia: ``_lugares_unicos.jsonl``, ``_lugares.jsonl``,
    ``_lugares_unicos.csv``, ``_lugares.csv``, pastas de nivel 1 com
    ``index.json`` e, por fim, o proprio ``dir_`` com ``index.json``.
    """
    dir_ = Path(dir_)
    if not dir_.is_dir():
        raise ValueError(f"diretorio nao encontrado: {dir_}")

    for nome in ("_lugares_unicos.jsonl", "_lugares.jsonl"):
        path = dir_ / nome
        if path.is_file():
            # JSONL existente e vazio = 0 lugares; nunca cai para CSV/index
            # antigos em silencio.
            return _dedupe_linhas(_ler_jsonl(path, dir_), dir_)

    for nome in ("_lugares_unicos.csv", "_lugares.csv"):
        path = dir_ / nome
        if path.is_file():
            linhas = _ler_csv(path)
            if linhas:
                return _dedupe_linhas(linhas, dir_)

    linhas: list[dict] = []
    for pasta, data in _carregar_indexes(dir_):
        for place in data["lugares"]:
            linhas.append(_linha_de_index(place, pasta.name, data))
    if linhas:
        return _dedupe_linhas(linhas, dir_)

    indice = dir_ / "index.json"
    if indice.is_file():
        data = _ler_index(indice, dir_)
        for place in data["lugares"]:
            linhas.append(_linha_de_index(place, dir_.name, data))
        if linhas:
            return _dedupe_linhas(linhas, dir_)

    raise ValueError(
        f"nenhum lugar encontrado em {dir_}; "
        "rode --consolidar ou aponte um out_dir de coleta"
    )


def _texto(valor) -> str:
    if valor is None:
        return ""
    return str(valor).strip()


def _numero(valor):
    """Valor numerico quando possivel; senao o texto normalizado."""
    texto = _texto(valor)
    if not texto:
        return ""
    try:
        return float(texto.replace(",", "."))
    except ValueError:
        return texto


def _comparavel(campo: str, valor):
    """Normaliza para comparar: None/'' iguais, strip e numeros por valor."""
    if campo in ("nota", "avaliacoes"):
        return _numero(valor)
    return _texto(valor)


def _campos_alterados(antes: dict, depois: dict) -> dict:
    campos = {}
    for campo in CAMPOS_COMPARADOS:
        valor_antes = antes.get(campo)
        valor_depois = depois.get(campo)
        if _comparavel(campo, valor_antes) != _comparavel(campo, valor_depois):
            campos[campo] = {"antes": valor_antes, "depois": valor_depois}
    return campos


def _nome(linha: dict) -> str:
    return _texto(linha.get("nome"))


def _indice(linhas: list[dict], lado: str) -> dict[str, dict]:
    """Indice por chave; linha sem identidade recebe chave sintetica do lado.

    A chave inclui o lado (antes/depois) para nunca parear orfaos por posicao:
    um orfao sem pid/nome/endereco vira novo ou removido, nunca alterado.
    """
    indice: dict[str, dict] = {}
    for posicao, linha in enumerate(linhas):
        chave = _chave(linha) or f"~{lado}:{posicao}"
        indice.setdefault(chave, linha)
    return indice


def comparar(antes: Path, depois: Path) -> dict:
    """Compara dois out_dir por identidade de lugar."""
    antes = Path(antes)
    depois = Path(depois)
    linhas_antes = carregar_lugares(antes)
    linhas_depois = carregar_lugares(depois)
    indice_antes = _indice(linhas_antes, "antes")
    indice_depois = _indice(linhas_depois, "depois")

    novos = [
        linha for chave, linha in indice_depois.items()
        if chave not in indice_antes
    ]
    removidos = [
        linha for chave, linha in indice_antes.items()
        if chave not in indice_depois
    ]
    alterados = []
    iguais = 0
    for chave, linha_antes in indice_antes.items():
        linha_depois = indice_depois.get(chave)
        if linha_depois is None:
            continue
        campos = _campos_alterados(linha_antes, linha_depois)
        if campos:
            alterados.append({
                "chave": chave,
                "nome": _nome(linha_depois) or _nome(linha_antes),
                "campos": campos,
            })
        else:
            iguais += 1

    novos.sort(key=lambda linha: (_nome(linha).casefold(), _chave(linha)))
    removidos.sort(key=lambda linha: (_nome(linha).casefold(), _chave(linha)))
    alterados.sort(key=lambda item: (item["nome"].casefold(), item["chave"]))

    return {
        "antes": {"caminho": str(antes), "total": len(linhas_antes)},
        "depois": {"caminho": str(depois), "total": len(linhas_depois)},
        "resumo": {
            "novos": len(novos),
            "removidos": len(removidos),
            "alterados": len(alterados),
            "iguais": iguais,
        },
        "novos": novos,
        "removidos": removidos,
        "alterados": alterados,
    }


def _valor_csv(valor) -> str:
    if valor is None:
        return ""
    return str(valor)


def escrever(diff: dict, destino: Path) -> tuple[Path, Path]:
    """Grava ``_diff.json`` e ``_diff.csv`` em destino; devolve os dois caminhos."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    json_path = destino / "_diff.json"
    csv_path = destino / "_diff.csv"

    atomic_write_text(
        json_path,
        json.dumps(diff, ensure_ascii=False, indent=2, default=str) + "\n",
    )

    linhas = []
    for linha in diff.get("novos") or []:
        linhas.append({
            "tipo": "novo", "chave": _chave(linha), "nome": _nome(linha),
            "campo": "", "antes": "", "depois": "",
        })
    for linha in diff.get("removidos") or []:
        linhas.append({
            "tipo": "removido", "chave": _chave(linha), "nome": _nome(linha),
            "campo": "", "antes": "", "depois": "",
        })
    for item in diff.get("alterados") or []:
        campos = item.get("campos") or {}
        ordem = [campo for campo in CAMPOS_COMPARADOS if campo in campos]
        ordem += [campo for campo in campos if campo not in CAMPOS_COMPARADOS]
        for campo in ordem:
            valores = campos[campo]
            linhas.append({
                "tipo": "alterado", "chave": item.get("chave") or "",
                "nome": item.get("nome") or "", "campo": campo,
                "antes": _valor_csv(valores.get("antes")),
                "depois": _valor_csv(valores.get("depois")),
            })

    _write_csv(csv_path, CAMPOS_CSV, linhas)
    return json_path, csv_path
