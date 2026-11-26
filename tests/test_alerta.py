"""Testes do alerta de mudancas contra um baseline (Fase 2C)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from maps_v2 import alerta
from maps_v2 import runner as r


def _linha(pid: str, nome: str = "Pizzaria A", **extra) -> dict:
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


def _jsonl(dir_: Path, rows: list[dict]) -> None:
    dir_.mkdir(parents=True, exist_ok=True)
    (dir_ / "_lugares_unicos.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _ler_alerta(out_dir: Path) -> dict:
    return json.loads((out_dir / "_alertas.json").read_text(encoding="utf-8"))


def test_gera_alertas_json_com_shape_e_chaves_exatas(tmp_path):
    baseline = tmp_path / "coleta-açaí"
    out = tmp_path / "out"
    _jsonl(baseline, [_linha("p1")])
    _jsonl(out, [_linha("p1"), _linha("p2", "Pizzaria B")])

    resultado = alerta.gerar_alertas(baseline, out)

    texto = (out / "_alertas.json").read_text(encoding="utf-8")
    assert texto.endswith("\n")
    assert '"coleta-açaí"' in texto
    dados = json.loads(texto)
    assert dados == resultado
    assert list(dados) == [
        "baseline", "gerado_em", "minimo", "resumo", "total", "disparado",
    ]
    assert list(dados["resumo"]) == ["novos", "removidos", "alterados", "iguais"]
    assert isinstance(dados["gerado_em"], str) and dados["gerado_em"]
    assert dados["minimo"] == 1


def test_disparado_com_minimo_um(tmp_path):
    baseline = tmp_path / "baseline"
    out = tmp_path / "out"
    _jsonl(baseline, [_linha("p1")])
    _jsonl(out, [_linha("p1"), _linha("p2", "Pizzaria B")])

    dados = alerta.gerar_alertas(baseline, out, minimo=1)

    assert dados["total"] == 1
    assert dados["disparado"] is True


def test_abaixo_do_minimo_nao_dispara(tmp_path):
    baseline = tmp_path / "baseline"
    out = tmp_path / "out"
    _jsonl(baseline, [_linha("p1")])
    _jsonl(out, [_linha("p1"), _linha("p2", "Pizzaria B")])

    dados = alerta.gerar_alertas(baseline, out, minimo=2)

    assert dados["total"] == 1
    assert dados["disparado"] is False
    assert dados["minimo"] == 2


def test_total_soma_novos_e_removidos(tmp_path):
    baseline = tmp_path / "baseline"
    out = tmp_path / "out"
    _jsonl(baseline, [
        _linha("p1"),
        _linha("p2", "Pizzaria B"),
        _linha("p3", "Pizzaria C"),
    ])
    _jsonl(out, [
        _linha("p1"),
        _linha("p4", "Pizzaria D"),
        _linha("p5", "Pizzaria E"),
    ])

    dados = alerta.gerar_alertas(baseline, out)

    assert dados["resumo"] == {
        "novos": 2, "removidos": 2, "alterados": 0, "iguais": 1,
    }
    assert dados["total"] == 4
    assert dados["disparado"] is True


def test_baseline_guarda_apenas_o_nome_da_pasta(tmp_path):
    baseline = tmp_path / "antigas" / "coleta-antiga"
    out = tmp_path / "out"
    _jsonl(baseline, [_linha("p1")])
    _jsonl(out, [_linha("p1")])

    dados = alerta.gerar_alertas(baseline, out)

    assert dados["baseline"] == "coleta-antiga"
    assert str(tmp_path) not in dados["baseline"]


def test_baseline_inexistente_value_error(tmp_path):
    baseline = tmp_path / "nao-existe"
    out = tmp_path / "out"
    _jsonl(out, [_linha("p1")])

    with pytest.raises(ValueError, match="baseline nao encontrado"):
        alerta.gerar_alertas(baseline, out)


def test_alertas_json_e_sobrescrito_em_nova_chamada(tmp_path):
    baseline = tmp_path / "baseline"
    out = tmp_path / "out"
    _jsonl(baseline, [_linha("p1")])
    _jsonl(out, [_linha("p1"), _linha("p2", "Pizzaria B")])

    primeiro = alerta.gerar_alertas(baseline, out)
    assert primeiro["disparado"] is True

    _jsonl(out, [_linha("p1")])
    segundo = alerta.gerar_alertas(baseline, out)

    assert _ler_alerta(out) == segundo
    assert segundo["total"] == 0
    assert segundo["disparado"] is False


def test_multi_termo_gera_alerta_uma_vez_no_fim(tmp_path):
    baseline = tmp_path / "baseline"
    out = tmp_path / "out"
    _jsonl(baseline, [_linha("p1")])
    _jsonl(out, [_linha("p1"), _linha("p2", "Pizzaria B")])
    chamadas: list[tuple[Path, Path, int]] = []
    real = alerta.gerar_alertas

    def fake_gerar(baseline_, out_dir_, minimo=1):
        chamadas.append((Path(baseline_), Path(out_dir_), minimo))
        return real(baseline_, out_dir_, minimo)

    args = r.parse_args([
        "--uf", "SP",
        "--termo", "pizzaria,hamburgueria",
        "--out", str(out),
        "--baseline", str(baseline),
    ])
    with patch.object(alerta, "gerar_alertas", fake_gerar), \
            patch.object(r, "_run_single", lambda _args: 0), \
            patch.object(r, "_resumo_final", lambda _args, _geo: {
                "cidades": 2, "unicos": 2, "pizzarias": 2, "saturadas": 0,
            }), \
            patch.object(r.geo_mod, "load_geo", lambda *a, **k: {}):
        codigo = r._run_termos(args)

    assert codigo == 0
    assert chamadas == [(baseline, out, 1)]
    log = (out / "_log.txt").read_text(encoding="utf-8")
    assert log.count("alerta: 1 novos, 0 removidos (disparado)") == 1
