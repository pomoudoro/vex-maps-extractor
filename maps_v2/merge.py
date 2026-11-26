"""Merge de varias coletas por identidade de lugar (Fase 2C).

Le cada entrada com :func:`maps_v2.diff.carregar_lugares`, agrupa pela mesma
chave do ``diff.py`` e escolhe a linha base por completude, ultima ocorrencia
ou indice 1-based da entrada. Com ``preencher_vazios`` os campos vazios da
base sao completados pelas outras linhas do grupo, sem sobrescrever valores.
Cada linha final registra a procedencia em ``fontes`` (ids das entradas).
"""

from __future__ import annotations

from pathlib import Path

from . import parse as p
from .consolidate import CAMPOS, _write_csv, _write_jsonl
from .diff import _chave, carregar_lugares
from .util import atomic_write_json, now_iso


def _texto(valor) -> str:
    if valor is None:
        return ""
    return str(valor).strip()


def _vazio(valor) -> bool:
    """None, texto em branco e colecao vazia contam como vazio; 0/False nao."""
    if valor is None:
        return True
    if isinstance(valor, str):
        return not valor.strip()
    if isinstance(valor, (list, tuple, dict, set)):
        return not valor
    return False


def _preenchidos(linha: dict) -> int:
    """Campos uteis preenchidos; ``fontes`` e proveniencia e fica de fora."""
    return sum(
        1
        for campo, valor in linha.items()
        if campo != "fontes" and not _vazio(valor)
    )


def _modo(preferir, total: int) -> tuple[str, int | None]:
    """Normaliza ``preferir``: modo e indice 0-based quando for o caso."""
    if isinstance(preferir, bool):
        raise ValueError(f"preferir invalido: {preferir!r}")
    if isinstance(preferir, int):
        indice = preferir
    else:
        texto = p.norm(str(preferir))
        if texto in ("mais-completo", "mais completo", "mais_completo", "completo"):
            return "mais-completo", None
        if texto in ("ultima", "ultimo", "last"):
            return "ultima", None
        if texto.isdigit():
            indice = int(texto)
        else:
            raise ValueError(
                f"preferir invalido: {preferir!r} "
                "(use mais-completo, ultima ou o indice 1-based da entrada)"
            )
    if not 1 <= indice <= total:
        raise ValueError(f"preferir fora do intervalo 1..{total}: {preferir!r}")
    return "indice", indice - 1


def _escolher(
    ocorrencias: list[tuple[int, dict]], modo: str, indice: int | None
) -> dict:
    """Linha base do grupo conforme o modo escolhido."""
    if modo == "indice":
        for posicao, linha in ocorrencias:
            if posicao == indice:
                return linha
        # entrada preferida nao tem este lugar: cai na primeira ocorrencia
        return ocorrencias[0][1]
    if modo == "ultima":
        return ocorrencias[-1][1]
    melhor = ocorrencias[0][1]
    melhor_n = _preenchidos(melhor)
    for _posicao, linha in ocorrencias[1:]:
        preenchidos = _preenchidos(linha)
        if preenchidos > melhor_n:
            melhor, melhor_n = linha, preenchidos
    return melhor


def _ids(ocorrencias: list[tuple[int, dict]], fontes: list[str]) -> list[str]:
    """Ids das entradas do grupo, na ordem de entrada e sem repeticao."""
    ids: list[str] = []
    for posicao, _linha in ocorrencias:
        fonte = fontes[posicao]
        if fonte not in ids:
            ids.append(fonte)
    return ids


def mesclar(
    entradas: list[Path],
    *,
    preferir: str = "mais-completo",
    preencher_vazios: bool = True,
) -> dict:
    """Mescla duas ou mais coletas por identidade de lugar.

    ``preferir`` aceita ``"mais-completo"`` (mais campos preenchidos, empate
    pela ordem), ``"ultima"`` ou o indice 1-based da entrada. Devolve
    ``linhas`` (unicas e ordenadas por nome/chave), ``resumo``, ``fontes`` e
    ``duplicados`` (grupos com mais de uma ocorrencia), alem dos parametros
    usados para o ``_merge.json``.
    """
    caminhos = [Path(entrada) for entrada in entradas]
    if len(caminhos) < 2:
        raise ValueError("mesclar exige ao menos 2 entradas")

    ids = [caminho.name or caminho.resolve().name for caminho in caminhos]
    vistos_ids: set[str] = set()
    for id_ in ids:
        if id_ in vistos_ids:
            raise ValueError(f"entradas com o mesmo nome (id): {id_}")
        vistos_ids.add(id_)

    modo, indice = _modo(preferir, len(caminhos))

    fontes: list[dict] = []
    grupos: dict[str, list[tuple[int, dict]]] = {}
    termos: list[str] = []
    ufs: list[str] = []
    vistos_termos: set[str] = set()
    vistos_ufs: set[str] = set()
    total = 0

    for posicao, (caminho, id_) in enumerate(zip(caminhos, ids)):
        linhas = carregar_lugares(caminho)
        fontes.append({
            "id": id_,
            # como em _alertas.json, so o nome da pasta (nunca caminho absoluto)
            "caminho": id_,
            "linhas": len(linhas),
        })
        total += len(linhas)
        for ordem, linha in enumerate(linhas):
            chave = _chave(linha) or f"~{posicao}:{ordem}"
            grupos.setdefault(chave, []).append((posicao, linha))

            termo = _texto(linha.get("termo"))
            if termo:
                marca = p.norm(termo)
                if marca not in vistos_termos:
                    vistos_termos.add(marca)
                    termos.append(termo)

            uf = _texto(linha.get("uf") or linha.get("uf_endereco")).upper()
            if uf and uf not in vistos_ufs:
                vistos_ufs.add(uf)
                ufs.append(uf)

    linhas_mescladas: list[dict] = []
    duplicados: list[dict] = []
    for chave, ocorrencias in grupos.items():
        base = _escolher(ocorrencias, modo, indice)
        linha = dict(base)
        if preencher_vazios:
            for _posicao, outra in ocorrencias:
                if outra is base:
                    continue
                for campo, valor in outra.items():
                    if campo == "fontes":
                        continue
                    if _vazio(linha.get(campo)) and not _vazio(valor):
                        linha[campo] = valor
        linha["fontes"] = _ids(ocorrencias, ids)
        linhas_mescladas.append(linha)
        if len(ocorrencias) > 1:
            duplicados.append({
                "chave": chave,
                "nome": _texto(linha.get("nome")),
                "linhas": len(ocorrencias),
                "fontes": linha["fontes"],
            })

    linhas_mescladas.sort(
        key=lambda linha: (_texto(linha.get("nome")).casefold(), _chave(linha))
    )
    duplicados.sort(key=lambda item: (item["nome"].casefold(), item["chave"]))

    resumo = {
        "linhas": total,
        "unicos": len(linhas_mescladas),
        "duplicados": total - len(linhas_mescladas),
        "termos": sorted(termos, key=str.casefold),
        "ufs": sorted(ufs),
        "fontes": len(fontes),
    }
    return {
        "linhas": linhas_mescladas,
        "resumo": resumo,
        "fontes": fontes,
        "duplicados": duplicados,
        "preferir": preferir,
        "preencher_vazios": bool(preencher_vazios),
    }


def _linha_csv(linha: dict) -> dict:
    """Copia da linha com ``fontes`` no formato ``A|B`` do CSV."""
    row = dict(linha)
    fontes = row.get("fontes")
    if isinstance(fontes, (list, tuple, set)):
        row["fontes"] = "|".join(str(fonte) for fonte in fontes)
    elif fontes is None:
        row["fontes"] = ""
    else:
        row["fontes"] = str(fontes)
    return row


def escrever(resultado: dict, destino: Path, *, forcar: bool = False) -> dict:
    """Grava o layout do consolidado em ``destino`` e devolve os caminhos.

    Sem ``forcar``, recusa destino com conteudo. Com ``forcar``, sobrescreve
    apenas os quatro arquivos do merge e preserva o restante do diretorio.
    """
    destino = Path(destino)
    if destino.exists() and not destino.is_dir():
        raise ValueError(f"destino nao e um diretorio: {destino}")
    if not forcar and destino.is_dir() and any(destino.iterdir()):
        raise ValueError(
            f"destino ja existe e nao esta vazio: {destino} (use --forcar)"
        )
    destino.mkdir(parents=True, exist_ok=True)

    linhas = [dict(linha) for linha in resultado.get("linhas") or []]
    jsonl_path = destino / "_lugares_unicos.jsonl"
    csv_path = destino / "_lugares_unicos.csv"
    resumo_path = destino / "_resumo.json"
    merge_path = destino / "_merge.json"

    _write_jsonl(jsonl_path, linhas)
    _write_csv(
        csv_path,
        [*CAMPOS, "fontes"],
        [_linha_csv(linha) for linha in linhas],
    )

    carimbo = now_iso()
    resumo = dict(resultado.get("resumo") or {})
    resumo.pop("gerado_em", None)
    resumo = {"gerado_em": carimbo, "merge": True, **resumo}

    merge = {
        "entradas": resultado.get("fontes") or [],
        "preferir": resultado.get("preferir", "mais-completo"),
        "preencher_vazios": bool(resultado.get("preencher_vazios", True)),
        "duplicados": resumo.get("duplicados", 0),
        "unicos": resumo.get("unicos", len(linhas)),
        "gerado_em": carimbo,
        "versao": 1,
    }
    atomic_write_json(resumo_path, resumo, indent=2)
    atomic_write_json(merge_path, merge, indent=2)

    return {
        "jsonl": jsonl_path,
        "csv": csv_path,
        "resumo": resumo_path,
        "merge": merge_path,
    }
