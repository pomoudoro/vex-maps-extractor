"""Testes do merge de varias coletas por identidade de lugar (Fase 2C)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

import merge as cli
from maps_v2 import merge
from maps_v2.util import _tmp_path


def _lugar(nome="Pizzaria A", pid="p1", **extra) -> dict:
    """Linha minima: apenas nome/place_id e o que o teste precisar."""
    linha = {"nome": nome}
    if pid is not None:
        linha["place_id"] = pid
    linha.update(extra)
    return linha


def _jsonl(dir_: Path, rows: list[dict], nome="_lugares_unicos.jsonl") -> Path:
    path = dir_ / nome
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    return path


def _index(dir_: Path, pasta: str, lugares: list[dict], **topo) -> Path:
    data = {"cidade": "Campinas", "estado": "SP", "termo": "pizzaria", "lugares": lugares}
    data.update(topo)
    path = dir_ / pasta / "index.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def _coletas(tmp_path: Path, a: list[dict], b: list[dict]) -> tuple[Path, Path]:
    entrada_a = tmp_path / "coleta-a"
    entrada_b = tmp_path / "coleta-b"
    _jsonl(entrada_a, a)
    _jsonl(entrada_b, b)
    return entrada_a, entrada_b


# --------------------------------------------------------------------------- #
# mesclar: identidade e completude
# --------------------------------------------------------------------------- #

def test_mesclar_deduplica_por_place_id(tmp_path):
    entrada_a, entrada_b = _coletas(
        tmp_path,
        [_lugar("Pizzaria A", "p1"), _lugar("Pizzaria B", "p2")],
        [
            _lugar("Pizzaria A", "p1", bairro="Centro"),
            _lugar("Pizzaria C", "p3"),
        ],
    )

    resultado = merge.mesclar([entrada_a, entrada_b])

    assert [linha["place_id"] for linha in resultado["linhas"]] == ["p1", "p2", "p3"]
    assert resultado["resumo"] == {
        "linhas": 4, "unicos": 3, "duplicados": 1,
        "termos": [], "ufs": [], "fontes": 2,
    }
    p1 = resultado["linhas"][0]
    assert p1["bairro"] == "Centro"
    assert p1["fontes"] == ["coleta-a", "coleta-b"]


def test_mesclar_fallback_sem_place_id_normaliza_nome_e_endereco(tmp_path):
    entrada_a, entrada_b = _coletas(
        tmp_path,
        [_lugar("  Café São João  ", None, endereco="  Rua das Flores, 10  ",
                telefone="")],
        [_lugar("cafe sao joao", None, endereco="rua das flores, 10",
                telefone="(11) 5555-6666")],
    )

    resultado = merge.mesclar([entrada_a, entrada_b], preferir=1)

    assert resultado["resumo"]["unicos"] == 1
    assert resultado["resumo"]["duplicados"] == 1
    linha = resultado["linhas"][0]
    assert linha["nome"] == "  Café São João  "
    assert linha["endereco"] == "  Rua das Flores, 10  "
    assert linha["telefone"] == "(11) 5555-6666"


def test_preencher_vazios_completa_sem_sobrescrever(tmp_path):
    entrada_a, entrada_b = _coletas(
        tmp_path,
        [_lugar("Pizzaria A", site="https://a.com", telefone="")],
        [_lugar("Pizzaria A", site="https://b.com", telefone="(19) 3333-4444",
                endereco="Rua B, 20")],
    )

    resultado = merge.mesclar([entrada_a, entrada_b], preferir=1)

    linha = resultado["linhas"][0]
    assert linha["site"] == "https://a.com"
    assert linha["telefone"] == "(19) 3333-4444"
    assert linha["endereco"] == "Rua B, 20"


def test_sem_preencher_mantem_campos_vazios(tmp_path):
    entrada_a, entrada_b = _coletas(
        tmp_path,
        [_lugar("Pizzaria A", site="https://a.com", telefone="")],
        [_lugar("Pizzaria A", site="https://b.com", telefone="(19) 3333-4444")],
    )

    resultado = merge.mesclar(
        [entrada_a, entrada_b], preferir=1, preencher_vazios=False,
    )

    linha = resultado["linhas"][0]
    assert linha["site"] == "https://a.com"
    assert linha["telefone"] == ""
    assert resultado["preencher_vazios"] is False


def test_preferir_mais_completo_e_ultima(tmp_path):
    entrada_a, entrada_b = _coletas(
        tmp_path,
        [_lugar("A completa", categoria="Pizzaria", telefone="(19) 1111-1111")],
        [_lugar("B ultima")],
    )

    completo = merge.mesclar([entrada_a, entrada_b])
    ultima = merge.mesclar([entrada_a, entrada_b], preferir="ultima")

    assert completo["linhas"][0]["nome"] == "A completa"
    assert completo["linhas"][0]["telefone"] == "(19) 1111-1111"
    assert ultima["linhas"][0]["nome"] == "B ultima"
    # a base e a ultima, mas o telefone vazio e completado pela entrada A
    assert ultima["linhas"][0]["telefone"] == "(19) 1111-1111"


def test_preferir_por_indice_1_based(tmp_path):
    entrada_a, entrada_b = _coletas(
        tmp_path,
        [_lugar("A completa", categoria="Pizzaria", telefone="(19) 1111-1111")],
        [_lugar("B ultima")],
    )

    primeira = merge.mesclar([entrada_a, entrada_b], preferir=1)
    segunda = merge.mesclar([entrada_a, entrada_b], preferir="2")

    assert primeira["linhas"][0]["nome"] == "A completa"
    assert segunda["linhas"][0]["nome"] == "B ultima"


def test_preferir_invalido_ou_fora_do_intervalo(tmp_path):
    entrada_a, entrada_b = _coletas(
        tmp_path, [_lugar()], [_lugar("Pizzaria B", "p2")],
    )

    with pytest.raises(ValueError, match="preferir invalido"):
        merge.mesclar([entrada_a, entrada_b], preferir="aleatorio")
    with pytest.raises(ValueError, match="fora do intervalo 1..2"):
        merge.mesclar([entrada_a, entrada_b], preferir=3)


def test_mesclar_exige_duas_entradas(tmp_path):
    entrada = tmp_path / "coleta-a"
    _jsonl(entrada, [_lugar()])

    with pytest.raises(ValueError, match="ao menos 2 entradas"):
        merge.mesclar([entrada])


def test_mesclar_entrada_inexistente(tmp_path):
    entrada_a, entrada_b = _coletas(tmp_path, [_lugar()], [_lugar("B", "p2")])

    with pytest.raises(ValueError, match="diretorio nao encontrado"):
        merge.mesclar([entrada_a, tmp_path / "nao-existe"])

    assert entrada_b.is_dir()


def test_fontes_sem_repeticao_na_ordem_de_entrada(tmp_path):
    entrada_a, entrada_b = _coletas(
        tmp_path,
        [_lugar("Pizzaria A", "p1"), _lugar("Pizzaria A", "p1"), _lugar("B", "p2")],
        [_lugar("Pizzaria A", "p1")],
    )

    resultado = merge.mesclar([entrada_a, entrada_b])

    por_pid = {linha["place_id"]: linha["fontes"] for linha in resultado["linhas"]}
    assert por_pid == {"p1": ["coleta-a", "coleta-b"], "p2": ["coleta-a"]}
    assert resultado["resumo"]["linhas"] == 3


def test_resumo_termos_ufs_e_contagens(tmp_path):
    entrada_a, entrada_b = _coletas(
        tmp_path,
        [
            _lugar("A", "p1", termo="Pizzaria", uf="SP"),
            _lugar("B", "p2", termo="pizzaria", uf_endereco="sp"),
        ],
        [
            _lugar("A", "p1", termo="Hamburgueria", uf="RJ"),
            _lugar("C", "p3", termo="Açaí", uf="SP"),
        ],
    )

    resultado = merge.mesclar([entrada_a, entrada_b])

    assert resultado["resumo"] == {
        "linhas": 4,
        "unicos": 3,
        "duplicados": 1,
        "termos": ["Açaí", "Hamburgueria", "Pizzaria"],
        "ufs": ["RJ", "SP"],
        "fontes": 2,
    }
    assert [fonte["id"] for fonte in resultado["fontes"]] == [
        "coleta-a", "coleta-b",
    ]
    assert resultado["duplicados"] == [{
        "chave": "p1", "nome": "A", "linhas": 2,
        "fontes": ["coleta-a", "coleta-b"],
    }]


def test_layout_multi_termo_uf_cidade_termo(tmp_path):
    entrada_a = tmp_path / "coleta-a"
    entrada_b = tmp_path / "coleta-b"
    _index(entrada_a, "sp-campinas-pizzaria", [_lugar("A", "p1")])
    _index(
        entrada_b, "sp-campinas-hamburgueria",
        [_lugar("A", "p1"), _lugar("B", "p2")],
        termo="hamburgueria",
    )

    resultado = merge.mesclar([entrada_a, entrada_b])

    assert resultado["resumo"]["unicos"] == 2
    assert resultado["resumo"]["duplicados"] == 1
    assert resultado["resumo"]["termos"] == ["hamburgueria", "pizzaria"]
    assert resultado["resumo"]["ufs"] == ["SP"]
    p1 = next(linha for linha in resultado["linhas"] if linha["place_id"] == "p1")
    assert p1["fontes"] == ["coleta-a", "coleta-b"]


def test_mesclar_dataset_corrompido_aborta(tmp_path):
    entrada_a, _ = _coletas(tmp_path, [_lugar("A", "p1")], [_lugar("B", "p2")])
    entrada_c = tmp_path / "coleta-c"
    _index(entrada_c, "sp-campinas", [_lugar("C", "p3")])
    (entrada_c / "sp-campinas" / "index.json").write_text(
        '{"lugares": [', encoding="utf-8",
    )

    with pytest.raises(ValueError, match="dataset invalido") as ctx:
        merge.mesclar([entrada_a, entrada_c])

    assert str(entrada_c) in str(ctx.value)



# --------------------------------------------------------------------------- #
# escrever
# --------------------------------------------------------------------------- #

def _resultado_exemplo(tmp_path: Path) -> tuple[Path, dict]:
    entrada_a, entrada_b = _coletas(
        tmp_path,
        [_lugar("Pizzaria A", "p1", telefone=""), _lugar("Pizzaria B", "p2")],
        [_lugar("Pizzaria A", "p1", telefone="(19) 3333-4444")],
    )
    return entrada_a, merge.mesclar([entrada_a, entrada_b], preferir=1)


def test_escrever_grava_os_quatro_artefatos_e_rele(tmp_path):
    _, resultado = _resultado_exemplo(tmp_path)
    destino = tmp_path / "saida"

    caminhos = merge.escrever(resultado, destino)

    assert set(caminhos) == {"jsonl", "csv", "resumo", "merge"}
    for caminho in caminhos.values():
        assert caminho.is_file()
    assert {path.name for path in destino.iterdir()} == {
        "_lugares_unicos.jsonl", "_lugares_unicos.csv", "_resumo.json",
        "_merge.json",
    }

    relidos = merge.carregar_lugares(destino)
    assert relidos == resultado["linhas"]
    assert relidos[0]["fontes"] == ["coleta-a", "coleta-b"]
    assert relidos[0]["telefone"] == "(19) 3333-4444"


def test_escrever_resumo_e_merge_json(tmp_path):
    _, resultado = _resultado_exemplo(tmp_path)
    destino = tmp_path / "saida"

    caminhos = merge.escrever(resultado, destino)

    resumo = json.loads(caminhos["resumo"].read_text(encoding="utf-8"))
    assert resumo["merge"] is True
    assert resumo["linhas"] == 3
    assert resumo["unicos"] == 2
    assert resumo["duplicados"] == 1
    assert resumo["gerado_em"]

    merge_json = json.loads(caminhos["merge"].read_text(encoding="utf-8"))
    assert merge_json["versao"] == 1
    assert merge_json["preferir"] == 1
    assert merge_json["preencher_vazios"] is True
    assert merge_json["unicos"] == 2
    assert merge_json["duplicados"] == 1
    assert [entrada["id"] for entrada in merge_json["entradas"]] == [
        "coleta-a", "coleta-b",
    ]

    with caminhos["csv"].open(encoding="utf-8-sig", newline="") as fh:
        linhas = list(csv.DictReader(fh))
    assert list(linhas[0])[-1] == "fontes"
    assert linhas[0]["fontes"] == "coleta-a|coleta-b"


def test_merge_json_nao_vaza_caminho_absoluto(tmp_path):
    _, resultado = _resultado_exemplo(tmp_path)
    destino = tmp_path / "saida"

    caminhos = merge.escrever(resultado, destino)

    texto = caminhos["merge"].read_text(encoding="utf-8")
    assert "C:\\" not in texto
    assert "/" not in texto
    merge_json = json.loads(texto)
    assert [entrada["caminho"] for entrada in merge_json["entradas"]] == [
        "coleta-a", "coleta-b",
    ]


def test_escrever_recusa_destino_com_conteudo_sem_forcar(tmp_path):
    _, resultado = _resultado_exemplo(tmp_path)
    destino = tmp_path / "saida"
    destino.mkdir()
    marcador = destino / "preservar.txt"
    marcador.write_text("nao apagar", encoding="utf-8")

    with pytest.raises(ValueError, match="nao esta vazio"):
        merge.escrever(resultado, destino)

    assert marcador.read_text(encoding="utf-8") == "nao apagar"
    assert {path.name for path in destino.iterdir()} == {"preservar.txt"}


def test_escrever_forcar_sobrescreve_so_os_quatro(tmp_path):
    _, resultado = _resultado_exemplo(tmp_path)
    destino = tmp_path / "saida"
    destino.mkdir()
    outro = destino / "outro.csv"
    outro.write_text("ficar", encoding="utf-8")
    (_jsonl(destino, [_lugar("Antigo", "velho")], nome="_lugares_unicos.jsonl"))

    caminhos = merge.escrever(resultado, destino, forcar=True)

    assert outro.read_text(encoding="utf-8") == "ficar"
    assert json.loads(caminhos["merge"].read_text(encoding="utf-8"))["unicos"] == 2
    relidos = merge.carregar_lugares(destino)
    assert {linha["place_id"] for linha in relidos} == {"p1", "p2"}


def test_escrever_recusa_destino_que_nao_e_diretorio(tmp_path):
    _, resultado = _resultado_exemplo(tmp_path)
    destino = tmp_path / "arquivo.txt"
    destino.write_text("x", encoding="utf-8")

    with pytest.raises(ValueError, match="nao e um diretorio"):
        merge.escrever(resultado, destino, forcar=True)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def test_cli_grava_e_imprime_json_sem_linhas(tmp_path, capsys):
    entrada_a, entrada_b = _coletas(
        tmp_path,
        [_lugar("Pizzaria A", "p1"), _lugar("Pizzaria B", "p2")],
        [_lugar("Pizzaria A", "p1", telefone="(19) 3333-4444")],
    )
    destino = tmp_path / "saida"

    codigo = cli.main([
        "--saida", str(destino), str(entrada_a), str(entrada_b),
        "--preferir", "1", "--json",
    ])

    assert codigo == 0
    saida = json.loads(capsys.readouterr().out)
    assert "linhas" not in saida
    assert saida["resumo"]["unicos"] == 2
    assert [fonte["id"] for fonte in saida["fontes"]] == ["coleta-a", "coleta-b"]
    assert (destino / "_resumo.json").is_file()


def test_cli_erro_entrada_inexistente_exit_2(tmp_path, capsys):
    entrada_a, _ = _coletas(tmp_path, [_lugar()], [_lugar("B", "p2")])
    destino = tmp_path / "saida"

    codigo = cli.main(["--saida", str(destino), str(entrada_a), str(tmp_path / "nao-existe")])

    assert codigo == 2
    assert "ERRO:" in capsys.readouterr().err
    assert not destino.exists()


def test_cli_dataset_corrompido_exit_2_sem_artefatos(tmp_path, capsys):
    entrada_a, _ = _coletas(tmp_path, [_lugar()], [_lugar("B", "p2")])
    entrada_c = tmp_path / "coleta-c"
    _index(entrada_c, "sp-campinas", [_lugar("C", "p3")])
    (entrada_c / "sp-campinas" / "index.json").write_text("null", encoding="utf-8")
    destino = tmp_path / "saida"

    codigo = cli.main(["--saida", str(destino), str(entrada_a), str(entrada_c)])

    assert codigo == 2
    err = capsys.readouterr().err
    assert "dataset invalido" in err
    assert str(entrada_c) in err
    assert not destino.exists()



def test_cli_destino_com_conteudo_exit_2(tmp_path, capsys):
    entrada_a, entrada_b = _coletas(tmp_path, [_lugar()], [_lugar("B", "p2")])
    destino = tmp_path / "saida"
    destino.mkdir()
    marcador = destino / "preservar.txt"
    marcador.write_text("x", encoding="utf-8")

    codigo = cli.main(["--saida", str(destino), str(entrada_a), str(entrada_b)])

    assert codigo == 2
    assert "--forcar" in capsys.readouterr().err
    assert {path.name for path in destino.iterdir()} == {"preservar.txt"}


def test_cli_help_e_saida_obrigatoria():
    with pytest.raises(SystemExit) as help_ctx:
        cli.parse_args(["--help"])
    assert help_ctx.value.code == 0

    with pytest.raises(SystemExit) as saida_ctx:
        cli.parse_args(["A", "B"])
    assert saida_ctx.value.code == 2


def test_tmp_path_unico_por_chamada(tmp_path: Path):
    alvo = tmp_path / "_resumo.json"
    nomes = {_tmp_path(alvo) for _ in range(50)}

    assert len(nomes) == 50
    assert all(p.parent == tmp_path for p in nomes)
    assert all(p.name.startswith("_resumo.json.tmp.") for p in nomes)
