"""Testes do diff entre duas coletas por identidade de lugar (Fase 2C)."""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

import pytest

import diff as diff_cli
from maps_v2 import consolidate as cons
from maps_v2 import diff


def _linha(pid="p1", nome="Pizzaria A", **extra) -> dict:
    linha = {
        "nome": nome,
        "categoria": "Pizzaria",
        "nota": 4.5,
        "avaliacoes": 10,
        "endereco": "Rua A, 10",
        "bairro": "Centro",
        "cep": "13000-000",
        "cidade_endereco": "Campinas",
        "telefone": "(19) 3333-4444",
        "site": "https://a.com",
        "place_id": pid,
    }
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


def _csv(dir_: Path, rows: list[dict], nome="_lugares_unicos.csv") -> Path:
    path = dir_ / nome
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


def _index(dir_: Path, pasta: str, lugares: list[dict], **topo) -> Path:
    data = {
        "cidade": "Campinas",
        "estado": "SP",
        "termo": "pizzaria",
        "lugares": lugares,
    }
    data.update(topo)
    path = dir_ / pasta / "index.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def _index_texto(dir_: Path, pasta: str, texto: str) -> Path:
    path = dir_ / pasta / "index.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(texto, encoding="utf-8")
    return path


# --------------------------------------------------------------------------- #
# carregar_lugares: layouts e dedupe
# --------------------------------------------------------------------------- #

def test_carregar_prefere_lugares_unicos_jsonl(tmp_path):
    _jsonl(tmp_path, [_linha("p1")], "_lugares_unicos.jsonl")
    _jsonl(tmp_path, [_linha("p2")], "_lugares.jsonl")
    _csv(tmp_path, [_linha("p3")], "_lugares_unicos.csv")

    lugares = diff.carregar_lugares(tmp_path)

    assert [lugar["place_id"] for lugar in lugares] == ["p1"]


def test_carregar_lugares_jsonl_deduplica_por_place_id(tmp_path):
    _jsonl(tmp_path, [
        _linha("p1", telefone="(19) 1111-1111"),
        _linha("p1", telefone="(19) 2222-2222"),
        _linha("p2", "Pizzaria B"),
    ], "_lugares.jsonl")

    lugares = diff.carregar_lugares(tmp_path)

    assert len(lugares) == 2
    assert lugares[0]["telefone"] == "(19) 1111-1111"


def test_carregar_csv_deduplica_e_prefere_unicos(tmp_path):
    _csv(tmp_path, [_linha("p1"), _linha("p1"), _linha("p2", "Pizzaria B")])

    lugares = diff.carregar_lugares(tmp_path)

    assert [lugar["place_id"] for lugar in lugares] == ["p1", "p2"]


def test_carregar_pastas_index_multi_termo(tmp_path):
    # FIXTURE: pastas uf-cidade-termo, com o mesmo place em dois termos.
    _index(tmp_path, "sp-campinas-pizzaria", [_linha("p1")])
    _index(
        tmp_path, "sp-campinas-hamburgueria",
        [_linha("p1"), _linha("p2", "Hamburgueria B")],
        termo="hamburgueria",
    )

    lugares = diff.carregar_lugares(tmp_path)

    assert [lugar["place_id"] for lugar in lugares] == ["p1", "p2"]
    assert lugares[0]["cidade"] == "Campinas"
    assert lugares[0]["uf"] == "SP"
    assert lugares[1]["termo"] == "hamburgueria"
    assert lugares[1]["pasta"] == "sp-campinas-hamburgueria"


def test_carregar_index_na_raiz(tmp_path):
    _index(tmp_path, ".", [_linha("p1")], cidade="Santos", estado="SP")

    lugares = diff.carregar_lugares(tmp_path)

    assert len(lugares) == 1
    assert lugares[0]["cidade"] == "Santos"
    assert lugares[0]["uf"] == "SP"


def test_carregar_dir_inexistente_value_error(tmp_path):
    with pytest.raises(ValueError, match="diretorio nao encontrado"):
        diff.carregar_lugares(tmp_path / "nao-existe")


def test_carregar_dir_vazio_value_error(tmp_path):
    vazio = tmp_path / "vazio"
    vazio.mkdir()
    with pytest.raises(ValueError) as ctx:
        diff.carregar_lugares(vazio)
    assert "nenhum lugar encontrado" in str(ctx.value)
    assert "--consolidar" in str(ctx.value)


def test_comparar_dir_inexistente_value_error(tmp_path):
    valido = tmp_path / "valido"
    _jsonl(valido, [_linha("p1")])
    with pytest.raises(ValueError, match="diretorio nao encontrado"):
        diff.comparar(tmp_path / "nao-existe", valido)


# --------------------------------------------------------------------------- #
# dataset corrompido: nunca lido como vazio
# --------------------------------------------------------------------------- #

def test_index_truncado_aborta_setor_em_vez_de_remover_tudo(tmp_path):
    # FIXTURE do reviewer: Campinas truncada + Santos valida no lado "antes".
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _index(antes, "sp-santos", [_linha("p2", "Pizzaria Santos")])
    _index_texto(antes, "sp-campinas", '{"cidade": "Campinas", "lugares": [')
    _index(depois, "sp-santos", [_linha("p2", "Pizzaria Santos")])
    _index(depois, "sp-campinas", [_linha("p1", "Pizzaria Campinas")])

    with pytest.raises(diff.DatasetInvalido) as ctx:
        diff.comparar(antes, depois)

    msg = str(ctx.value)
    assert isinstance(ctx.value, ValueError)
    assert msg.startswith("dataset invalido: ")
    assert str(antes) in msg
    assert "sp-campinas/index.json" in msg


@pytest.mark.parametrize("texto,fragmento", [
    ("[]", "esperado objeto JSON"),
    ("null", "esperado objeto JSON"),
    ('{"lugares": {"x": 1}}', "lugares deve ser lista"),
    ('{"lugares": ["x"]}', "lugares[0] deve ser objeto"),
])
def test_index_invalido_value_error(tmp_path, texto, fragmento):
    dataset = tmp_path / "dataset"
    _index_texto(dataset, "sp-campinas", texto)

    with pytest.raises(diff.DatasetInvalido) as ctx:
        diff.carregar_lugares(dataset)

    msg = str(ctx.value)
    assert "dataset invalido" in msg
    assert str(dataset) in msg
    assert fragmento in msg


def test_jsonl_invalido_aborta_com_arquivo_e_linha(tmp_path):
    dataset = tmp_path / "dataset"
    path = dataset / "_lugares_unicos.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(
        '{"place_id": "p1", "nome": "A"}\n{ isto nao e json\n',
        encoding="utf-8",
    )

    with pytest.raises(diff.DatasetInvalido) as ctx:
        diff.carregar_lugares(dataset)

    msg = str(ctx.value)
    assert "dataset invalido" in msg
    assert "_lugares_unicos.jsonl:2" in msg


def test_jsonl_linha_nao_objeto_aborta(tmp_path):
    dataset = tmp_path / "dataset"
    path = dataset / "_lugares_unicos.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text('["nao", "objeto"]\n', encoding="utf-8")

    with pytest.raises(diff.DatasetInvalido) as ctx:
        diff.carregar_lugares(dataset)

    assert "_lugares_unicos.jsonl:1: esperado objeto JSON" in str(ctx.value)


def test_jsonl_utf8_invalido_aborta_sem_substituicao(tmp_path):
    dataset = tmp_path / "dataset"
    path = dataset / "_lugares_unicos.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(b'{"place_id": "p1", "nome": "A"}\n{"nome": "\xff"}\n')

    with pytest.raises(diff.DatasetInvalido) as ctx:
        diff.carregar_lugares(dataset)

    msg = str(ctx.value)
    assert "_lugares_unicos.jsonl" in msg
    assert "UTF-8 invalido" in msg
    assert "\ufffd" not in msg


def test_index_utf8_invalido_aborta_sem_substituicao(tmp_path):
    dataset = tmp_path / "dataset"
    path = dataset / "sp-campinas" / "index.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(b'{"cidade": "Campinas", "lugares": [{"nome": "\xff"}]}')

    with pytest.raises(diff.DatasetInvalido) as ctx:
        diff.carregar_lugares(dataset)

    msg = str(ctx.value)
    assert "sp-campinas/index.json" in msg
    assert "JSON invalido" in msg
    assert "\ufffd" not in msg


def test_jsonl_existente_vazio_carrega_zero_sem_fallback(tmp_path):
    (tmp_path / "_lugares_unicos.jsonl").write_text("", encoding="utf-8")
    _jsonl(tmp_path, [_linha("p2", "Pizzaria B")], "_lugares.jsonl")
    _csv(tmp_path, [_linha("p3", "Pizzaria C")])
    _index(tmp_path, "sp-campinas", [_linha("p4", "Pizzaria D")])

    assert diff.carregar_lugares(tmp_path) == []


def test_nome_numerico_nao_estoura_type_error(tmp_path):
    dataset = tmp_path / "dataset"
    _jsonl(dataset, [{"nome": 123, "endereco": None, "place_id": "  "}])

    lugares = diff.carregar_lugares(dataset)

    assert diff._chave(lugares[0]) == "123|"


def test_nome_nao_textual_aborta_com_erro_claro(tmp_path):
    dataset = tmp_path / "dataset"
    _jsonl(dataset, [{"nome": ["Pizzaria"]}])

    with pytest.raises(diff.DatasetInvalido) as ctx:
        diff.carregar_lugares(dataset)

    assert "campo 'nome' invalido" in str(ctx.value)
    assert "list" in str(ctx.value)



# --------------------------------------------------------------------------- #
# comparar
# --------------------------------------------------------------------------- #

def test_comparar_resumo_e_listas(tmp_path):
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _jsonl(antes, [
        _linha("p1", "Pizzaria A"),
        _linha("p2", "Pizzaria B"),
        _linha("p3", "Pizzaria D"),
    ])
    _jsonl(depois, [
        _linha("p1", "Pizzaria A"),
        _linha("p2", "Pizzaria B", telefone="(19) 9999-9999"),
        _linha("p4", "Pizzaria C"),
    ])

    resultado = diff.comparar(antes, depois)

    assert resultado["antes"] == {"caminho": str(antes), "total": 3}
    assert resultado["depois"] == {"caminho": str(depois), "total": 3}
    assert resultado["resumo"] == {
        "novos": 1, "removidos": 1, "alterados": 1, "iguais": 1,
    }
    assert resultado["novos"][0]["nome"] == "Pizzaria C"
    assert resultado["novos"][0]["place_id"] == "p4"
    assert resultado["removidos"][0]["nome"] == "Pizzaria D"
    assert resultado["alterados"][0]["chave"] == "p2"
    assert resultado["alterados"][0]["campos"] == {
        "telefone": {"antes": "(19) 3333-4444", "depois": "(19) 9999-9999"},
    }


def test_place_id_igual_com_telefone_alterado(tmp_path):
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _jsonl(antes, [_linha("mesmo-pid", telefone="(19) 3333-4444")])
    _jsonl(depois, [_linha("mesmo-pid", telefone="(19) 4444-5555")])

    resultado = diff.comparar(antes, depois)

    assert resultado["resumo"] == {
        "novos": 0, "removidos": 0, "alterados": 1, "iguais": 0,
    }
    assert resultado["alterados"][0]["chave"] == "mesmo-pid"
    assert list(resultado["alterados"][0]["campos"]) == ["telefone"]


def test_fallback_sem_place_id_normaliza_nome_e_endereco(tmp_path):
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _jsonl(antes, [
        _linha(None, "  Café São João  ", endereco="  Rua das Flores, 10  "),
    ])
    _jsonl(depois, [
        _linha(None, "cafe sao joao", endereco="rua das flores, 10",
              telefone="(11) 5555-6666"),
    ])

    resultado = diff.comparar(antes, depois)

    assert resultado["resumo"] == {
        "novos": 0, "removidos": 0, "alterados": 1, "iguais": 0,
    }
    assert resultado["alterados"][0]["chave"] == "cafe sao joao|rua das flores, 10"
    # A chave normalizada e a mesma; nome/endereco crus tambem mudaram.
    assert set(resultado["alterados"][0]["campos"]) == {
        "nome", "endereco", "telefone",
    }


def test_orfaos_sem_identidade_nunca_viram_alterado(tmp_path):
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _jsonl(antes, [
        _linha(None, "", endereco=None, telefone="(19) 1111-1111"),
        _linha(None, "", endereco=None, telefone="(19) 2222-2222"),
    ])
    _jsonl(depois, [
        _linha(None, "", endereco=None, telefone="(19) 9999-9999"),
    ])

    resultado = diff.comparar(antes, depois)

    assert resultado["resumo"] == {
        "novos": 1, "removidos": 2, "alterados": 0, "iguais": 0,
    }


def test_consolidado_e_fonte_com_acentos_fecham_contagens(tmp_path):
    fonte = tmp_path / "fonte"
    _index(fonte, "sp-campinas", [
        _linha("", "Café São João", endereco="Rua das Flores, 10"),
        _linha("", "cafe sao joao", endereco="RUA DAS FLORES, 10"),
    ])
    consolidado = tmp_path / "consolidado"
    shutil.copytree(fonte, consolidado)
    cons.consolidar(consolidado, "SP", "pizzaria")

    resultado = diff.comparar(consolidado, fonte)

    assert resultado["antes"]["total"] == 1
    assert resultado["depois"]["total"] == 1
    assert resultado["resumo"] == {
        "novos": 0, "removidos": 0, "alterados": 0, "iguais": 1,
    }


def test_consolidado_e_fonte_com_orfaos_fecham_contagens(tmp_path):
    fonte = tmp_path / "fonte"
    _index(fonte, "sp-campinas", [
        _linha("", "", endereco=None, telefone="(19) 1111-1111"),
        _linha("", "", endereco=None, telefone="(19) 2222-2222"),
    ])
    consolidado = tmp_path / "consolidado"
    shutil.copytree(fonte, consolidado)
    cons.consolidar(consolidado, "SP", "pizzaria")

    resultado = diff.comparar(consolidado, fonte)

    assert resultado["antes"]["total"] == 2
    assert resultado["depois"]["total"] == 2
    assert resultado["resumo"] == {
        "novos": 2, "removidos": 2, "alterados": 0, "iguais": 0,
    }


def test_numeros_e_vazios_sao_iguais(tmp_path):
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _jsonl(antes, [_linha(avaliacoes=5, nota=4.5, site=None, cep="")])
    _jsonl(depois, [_linha(avaliacoes="5", nota="4.5", site="", cep=None)])

    resultado = diff.comparar(antes, depois)

    assert resultado["resumo"] == {
        "novos": 0, "removidos": 0, "alterados": 0, "iguais": 1,
    }
    assert resultado["alterados"] == []


def test_campos_ignorados_nao_geram_alteracao(tmp_path):
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _jsonl(antes, [_linha()])
    _jsonl(depois, [_linha(
        coordenadas={"lat": -23.1, "lng": -46.5},
        ordem=99, termo="hamburgueria", uf_endereco="RJ",
    )])

    resultado = diff.comparar(antes, depois)

    assert resultado["resumo"] == {
        "novos": 0, "removidos": 0, "alterados": 0, "iguais": 1,
    }


def test_ordenacao_estavel(tmp_path):
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _jsonl(antes, [_linha("base", "Base", telefone="(19) 0000-0000")])
    _jsonl(depois, [
        _linha("base", "Base", telefone="(19) 1111-1111"),
        _linha("z", "Zebra"),
        _linha("a", "abacaxi"),
        _linha("b", "Abacaxi"),
        _linha("same-z", "Mesmo"),
        _linha("same-a", "Mesmo"),
    ])

    resultado = diff.comparar(antes, depois)

    assert [linha["nome"] for linha in resultado["novos"]][:3] == [
        "abacaxi", "Abacaxi", "Mesmo",
    ]
    assert [linha["place_id"] for linha in resultado["novos"]][2:4] == [
        "same-a", "same-z",
    ]
    assert [linha["nome"] for linha in resultado["novos"]][-1] == "Zebra"
    assert [item["nome"] for item in resultado["alterados"]] == ["Base"]


def test_contrato_do_json(tmp_path):
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _jsonl(antes, [_linha("p1")])
    _jsonl(depois, [_linha("p1")])

    resultado = diff.comparar(antes, depois)

    assert set(resultado) == {
        "antes", "depois", "resumo", "novos", "removidos", "alterados",
    }
    assert set(resultado["antes"]) == {"caminho", "total"}
    assert set(resultado["depois"]) == {"caminho", "total"}
    assert set(resultado["resumo"]) == {
        "novos", "removidos", "alterados", "iguais",
    }
    assert all(isinstance(valor, int) for valor in resultado["resumo"].values())


# --------------------------------------------------------------------------- #
# escrever
# --------------------------------------------------------------------------- #

def _diff_exemplo(tmp_path: Path) -> dict:
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _jsonl(antes, [
        _linha("p1", "Pizzaria A"),
        _linha("p2", "Pizzaria B"),
        _linha("p3", "Pizzaria D"),
    ])
    _jsonl(depois, [
        _linha("p1", "Pizzaria A", nota=4.9),
        _linha("p2", "Pizzaria B", telefone="(19) 9999-9999"),
        _linha("p4", "Açaí C"),
    ])
    return diff.comparar(antes, depois)


def test_escrever_grava_json_com_newline_final(tmp_path):
    resultado = _diff_exemplo(tmp_path)
    destino = tmp_path / "saida"

    json_path, csv_path = diff.escrever(resultado, destino)

    assert json_path == destino / "_diff.json"
    assert csv_path == destino / "_diff.csv"
    texto = json_path.read_text(encoding="utf-8")
    assert texto.endswith("\n")
    assert "Açaí C" in texto
    assert json.loads(texto) == resultado


def test_escrever_grava_csv_com_cabecalho_e_linhas(tmp_path):
    resultado = _diff_exemplo(tmp_path)
    destino = tmp_path / "saida"

    _, csv_path = diff.escrever(resultado, destino)

    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        linhas = list(csv.DictReader(fh))
    assert list(linhas[0]) == [
        "tipo", "chave", "nome", "campo", "antes", "depois",
    ]

    novos = [linha for linha in linhas if linha["tipo"] == "novo"]
    removidos = [linha for linha in linhas if linha["tipo"] == "removido"]
    alterados = [linha for linha in linhas if linha["tipo"] == "alterado"]
    assert len(novos) == 1 and novos[0]["chave"] == "p4"
    assert novos[0]["campo"] == novos[0]["antes"] == novos[0]["depois"] == ""
    assert len(removidos) == 1 and removidos[0]["chave"] == "p3"
    assert [(linha["chave"], linha["campo"]) for linha in alterados] == [
        ("p1", "nota"), ("p2", "telefone"),
    ]
    assert alterados[0]["antes"] == "4.5"
    assert alterados[0]["depois"] == "4.9"


def test_escrever_cria_destino_aninhado(tmp_path):
    resultado = _diff_exemplo(tmp_path)

    json_path, csv_path = diff.escrever(resultado, tmp_path / "a" / "b")

    assert json_path.is_file()
    assert csv_path.is_file()


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def test_cli_dataset_corrompido_exit_2_sem_artefatos(tmp_path, capsys):
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _index_texto(antes, "sp-campinas", '{"lugares": [')
    _index(depois, "sp-campinas", [_linha("p1")])
    destino = tmp_path / "saida"

    codigo = diff_cli.main([
        "--antes", str(antes), "--depois", str(depois), "--saida", str(destino),
    ])

    assert codigo == 2
    err = capsys.readouterr().err
    assert "dataset invalido" in err
    assert str(antes) in err
    assert "sp-campinas/index.json" in err
    assert not destino.exists()
    assert not (destino / "_diff.json").exists()
    assert not (destino / "_diff.csv").exists()


def test_cli_index_utf8_invalido_exit_2(tmp_path, capsys):
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _index(antes, "sp-campinas", [_linha("p1")])
    path = depois / "sp-campinas" / "index.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(b'{"cidade": "Campinas", "lugares": [{"nome": "\xff"}]}')
    destino = tmp_path / "saida"

    codigo = diff_cli.main([
        "--antes", str(antes), "--depois", str(depois), "--saida", str(destino),
    ])

    assert codigo == 2
    err = capsys.readouterr().err
    assert "dataset invalido" in err
    assert "sp-campinas/index.json" in err
    assert "JSON invalido" in err
    assert "\ufffd" not in err
    assert not destino.exists()


def test_cli_valida_os_dois_lados_antes_de_escrever(tmp_path, capsys):
    antes = tmp_path / "antes"
    depois = tmp_path / "depois"
    _index(antes, "sp-campinas", [_linha("p1")])
    _index_texto(depois, "sp-campinas", "[]")
    destino = tmp_path / "saida"

    codigo = diff_cli.main([
        "--antes", str(antes), "--depois", str(depois), "--saida", str(destino),
    ])

    assert codigo == 2
    err = capsys.readouterr().err
    assert "dataset invalido" in err
    assert str(depois) in err
    assert not destino.exists()
