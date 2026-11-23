#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testes do adaptador de consulta (Fase 6 — documentos).

As fixtures aqui são SINTÉTICAS, criadas em tmp por este arquivo (identificadas
com o comentário `FIXTURE`), para poder testar endpoints/contratos sem depender
de `out/` e sem executar o scraper. Nunca usadas como dados de apresentação.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import server.app as app_mod  # noqa: E402
from server import datasource as ds  # noqa: E402


# --------------------------------------------------------------------------- #
# FIXTURE: registros sintéticos
# --------------------------------------------------------------------------- #

def _place(
    pid, nome, *, categoria=None, nota=4.0, av=50, endereco=None, bairro=None,
    telefone=None, whatsapp=None, site=None, lat=0.0, lng=0.0, cidade="Campinas",
    uf="SP", consulta=0, dist=1.0,
):
    return {
        "ordem": 1, "nome": nome, "place_id": pid,
        "place_id_url": None,
        "url_maps": f"https://www.google.com/maps/place/?q=place_id:{pid}",
        "url_detalhe": None,
        "coordenadas": {"lat": lat, "lng": lng} if lat is not None else None,
        "categoria": categoria, "categorias": [categoria] if categoria else None,
        "nota": nota, "avaliacoes": av,
        "endereco": endereco, "bairro": bairro,
        "telefone": telefone, "whatsapp": whatsapp, "site": site, "foto": None,
        "origem": {"engine": "endpoint", "offset": 0, "posicao": 0, "lote": 1},
        "detalhe": None,
        "consulta": consulta, "dist_centro_km": dist,
        "cep": None, "cidade_endereco": None, "uf_endereco": None,
        "municipio_confere": None, "uf": uf, "cidade_coleta": cidade,
        "whatsapp_url": None,
    }


@pytest.fixture()
def out_dir(tmp_path: Path) -> Path:
    """FIXTURE: dois datasets — v1 (index.json na raiz) e v2 (consolidado."""
    out = tmp_path / "out"
    out.mkdir()

    # ---- dataset v1: index.json root + run.json --------------------------- #
    v1 = out / "DF-brasilia-fix"
    v1.mkdir()
    (v1 / "index.json").write_text(json.dumps({
        "estado": "DF", "cidade": "Brasília", "termo": "advocacia",
        "consulta": "advocacia em Brasília, DF, Brasil",
        "gerado_em": "2026-10-29T22:24:43-03:00", "total_lugares": 2,
        "lugares": [
            _place("0xa:0x1", "Advocacia Silva", categoria="Advogado", nota=4.9, av=106,
                   endereco="SCS 1 - Asa Norte, Brasília - DF, 70000-000",
                   bairro="Asa Norte", telefone="(61) 99999-0000",
                   lat=-15.79, lng=-47.88, cidade="Brasília", uf="DF"),
            _place("0xa:0x2", "Escritório Sem Tudo", categoria="Advogado", nota=None, av=None,
                   telefone=None, site=None, lat=None, lng=None,
                   cidade="Brasília", uf="DF"),
        ],
    }, ensure_ascii=False), encoding="utf-8")
    (v1 / "run.json").write_text(json.dumps(
        {"estado": "DF", "cidade": "Brasília", "termo": "advocacia"},
        ensure_ascii=False), encoding="utf-8")

    # ---- dataset v2 consolidado: dedupe por place + consolidado + resumo --- #
    batch = out / "batch-SP-pizzaria-fix-v2"
    camp = batch / "campinas"
    sumare = batch / "sumare"
    camp.mkdir(parents=True)
    sumare.mkdir()
    (camp / "index.json").write_text(json.dumps({
        "estado": "SP", "cidade": "Campinas", "termo": "pizzaria",
        "engine": "endpoint", "paginas": 3, "saturado": False,
        "parada": "ultima_pagina_curta",
        "lugares": [
            _place("0xb:0x1", "Pizzaria Bella", categoria="Pizzaria", nota=4.5, av=80,
                   endereco="Rua A - Centro, Campinas - SP, 13000-000",
                   bairro="Centro", telefone="(19) 3000-0000",
                   site="https://bella.example.com", lat=-22.90, lng=-47.06),
            _place("0xb:0x2", "Pizzaria Sem Telefone", categoria="Pizzaria", nota=3.9, av=12,
                   telefone=None, site=None, lat=-22.91, lng=-47.05, bairro="Cambuí"),
        ],
    }, ensure_ascii=False), encoding="utf-8")
    (sumare / "index.json").write_text(json.dumps({
        "estado": "SP", "cidade": "Sumaré", "termo": "pizzaria",
        "engine": "endpoint", "paginas": 1, "saturado": False, "parada": "pagina_vazia",
        "lugares": [
            # mesmo place já visto em Campinas (ocorrência em outra cidade),
            # sem o campo cidade_endereco preenchido
            {**_place("0xb:0x1", "Pizzaria Bella", categoria="Pizzaria",
                      nota=4.5, av=80, endereco="Rua A - Centro, Campinas - SP, 13000-000",
                      telefone="(19) 3000-0000", site="https://bella.example.com",
                      lat=-22.90, lng=-47.06),
             "cidade_coleta": "Sumaré"},
            _place("0xb:0x3", "OnlyPizza Sem Contato", categoria="Pizzaria",
                   nota=None, av=None, site=None, telefone=None, whatsapp=None,
                   lat=-22.8223, lng=-47.2664, cidade="Sumaré", dist=2.5),
        ],
    }, ensure_ascii=False), encoding="utf-8")
    (batch / "_lugares_unicos.jsonl").write_text(
        json.dumps({
            "uf": "SP", "cidade": "Campinas", "cidade_principal": "Campinas",
            "termo": "pizzaria", "ordem": 1, "nome": "Pizzaria Bella",
            "categoria": "Pizzaria", "nota": 4.5, "avaliacoes": 80,
            "endereco": "Rua A - Centro, Campinas - SP, 13000-000", "bairro": "Centro",
            "cep": "13000-000", "cidade_endereco": "Campinas", "uf_endereco": "SP",
            "municipio_confere": True, "telefone": "+55 (19) 3000-0000",
            "whatsapp": None, "whatsapp_url": None,
            "site": "https://bella.example.com", "place_id": "0xb:0x1",
            "place_id_url": None, "lat": -22.90, "lng": -47.06,
            "url_maps": "https://www.google.com/maps/place/?q=place_id:0xb:0x1",
            "detalhe": "", "pasta": "campinas", "engine": "endpoint", "paginas": 3,
            "saturado": False, "parada": "ultima_pagina_curta", "consulta": 0,
            "tile": "", "dist_centro_km": 1.2, "longe": False,
            "cidades_origem": "Campinas, Sumaré",
        }, ensure_ascii=False) + "\n" +
        json.dumps({
            "uf": "SP", "cidade": "Sumaré", "cidade_principal": "Sumaré",
            "termo": "pizzaria", "ordem": 2, "nome": "OnlyPizza Sem Contato",
            "categoria": "Pizzaria", "nota": None, "avaliacoes": None,
            "endereco": None, "bairro": None, "cep": None,
            "cidade_endereco": None, "uf_endereco": "SP", "municipio_confere": None,
            "telefone": None, "whatsapp": None, "whatsapp_url": None, "site": None,
            "place_id": "0xb:0x3", "place_id_url": None,
            "lat": -22.8223, "lng": -47.2664, "url_maps": None, "detalhe": "",
            "pasta": "sumare", "engine": "endpoint", "paginas": 1,
            "saturado": False, "parada": "pagina_vazia", "consulta": 0, "tile": "",
            "dist_centro_km": 2.5, "longe": False, "cidades_origem": "Sumaré",
        }, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (batch / "_resumo.json").write_text(json.dumps({
        "gerado_em": "2026-10-29T23:00:00-03:00", "uf": "SP", "termo": "pizzaria",
        "cidades": 2, "linhas": 3, "unicos": 2, "pizzarias": 2,
        "duplicados_entre_cidades": 1, "saturadas": 0, "sem_resultados": 1,
        "por_consulta": {"0": 2}, "longe": 0, "fora_uf": 0,
        "cobertura": {"nome": {"n": 2, "pct": 100.0}},
        "metricas": {"requisicoes": 4, "erros": 0, "p50_ms": 800.0,
                     "p95_ms": 1500.0, "media_ms": 900.0},
    }, ensure_ascii=False), encoding="utf-8")
    return out


@pytest.fixture()
def client(out_dir: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("MAPS_OUT_DIR", str(out_dir))
    app_mod._repo.cache_clear()
    return TestClient(app_mod.app)


# --------------------------------------------------------------------------- #
# Carga e normalização
# --------------------------------------------------------------------------- #

def test_v1_normaliza_campos(out_dir: Path):
    repos = ds.DatasetRepository(out_dir)
    cache = repos.registros_de("DF-brasilia-fix")
    assert cache.info.tipo == "v1"
    assert cache.info.consolidado is False
    recs = cache.por_id
    sem_tudo = recs["0xa:0x2"]
    assert sem_tudo["lat"] is None and sem_tudo["has_coordenadas"] is False
    assert sem_tudo["has_site"] is False and sem_tudo["has_telefone"] is False
    com_tudo = recs["0xa:0x1"]
    assert com_tudo["has_coordenadas"] is True and com_tudo["lat"] == -15.79
    assert com_tudo["cidade_principal"] == "Brasília"
    assert com_tudo["origem"]["engine"] == "dom"


def test_v2_consolidado_é_a_fonte(out_dir: Path):
    repos = ds.DatasetRepository(out_dir)
    cache = repos.registros_de("batch-SP-pizzaria-fix-v2")
    assert cache.info.consolidado is True
    ids = {r["place_id"] for r in cache.records}
    assert ids == {"0xb:0x1", "0xb:0x3"}  # 0xb:0x2 não está no consolidado
    rec = cache.por_id["0xb:0x1"]
    assert rec["telefone"] == "+55 (19) 3000-0000"  # vindo do consolidado
    assert rec["cidades_origem"] == ["Campinas", "Sumaré"]


def test_v2_sem_consolidado_faz_dedupe_na_leitura(out_dir: Path):
    repos = ds.DatasetRepository(out_dir)
    batch = out_dir / "batch-SP-pizzaria-fix-v2"
    # FIXTURE: mesmo dataset, mas "sem" _lugares_unicos.jsonl (fonte = index por cidade)
    info = ds.DatasetInfo(
        id="batch-SP-pizzaria-fix-v2", path=batch, tipo="v2", consolidado=False,
        fonte=None,
        arquivos=sorted([batch / "campinas" / "index.json",
                         batch / "sumare" / "index.json"]),
        resumo={},
    )
    cache = repos._carregar(info)
    # 4 ocorrências (0xb:0x1 x2, 0xb:0x2, 0xb:0x3) → 3 registros únicos
    assert len(cache.records) == 3
    assert {"0xb:0x1", "0xb:0x2", "0xb:0x3"} == {r["place_id"] for r in cache.records}
    rec = cache.por_id["0xb:0x1"]
    # a ocorrência mais completa (bairro preenchido) vence no dedupe
    assert rec["has_site"] is True and rec["bairro"] == "Centro"
    assert set(rec["cidades_origem"]) == {"Campinas", "Sumaré"}


def test_cache_invalida_por_mtime(out_dir: Path):
    repos = ds.DatasetRepository(out_dir, check_interval=0)
    assert len(repos.registros_de("DF-brasilia-fix").records) == 2
    fonte = out_dir / "DF-brasilia-fix" / "index.json"
    data = json.loads(fonte.read_text(encoding="utf-8"))
    data["lugares"].append(_place("0xa:0x3", "Advocacia Nova", lat=None, lng=None,
                                  cidade="Brasília", uf="DF"))
    fonte.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert len(repos.registros_de("DF-brasilia-fix").records) == 3


# --------------------------------------------------------------------------- #
# API: busca, filtros, ordenação, paginação
# --------------------------------------------------------------------------- #

def test_busca_texto_sem_acento(client: TestClient):
    r = client.get("/api/datasets/DF-brasilia-fix/places?q=advocacia").json()
    assert r["total"] == 1 and r["itens"][0]["nome"] == "Advocacia Silva"
    r2 = client.get("/api/datasets/DF-brasilia-fix/places?q=advocacia silva").json()
    assert r2["total"] == 1  # múltiplos tokens = AND


def test_filtros_combinados(client: TestClient):
    r = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places"
                   "?has_site=sim&nota_min=4&av_min=10").json()
    assert r["total"] == 1
    assert r["itens"][0]["placeId"] == "0xb:0x1"


def test_filtro_de_nota_exclui_registros_sem_nota(client: TestClient):
    nomes = {i["nome"] for i in client.get(
        "/api/datasets/DF-brasilia-fix/places?nota_min=4").json()["itens"]}
    assert "Escritório Sem Tudo" not in nomes


def test_presenca_sem_telefone(client: TestClient):
    r = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places?has_telefone=nao").json()
    assert r["total"] == 1 and r["itens"][0]["placeId"] == "0xb:0x3"


def test_categoria_multipla_e_ou(client: TestClient):
    r = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places"
                   "?categoria=Pizzaria&categoria=Advogado").json()
    assert r["total"] == 2  # OR dentro do grupo
    assert client.get("/api/datasets/DF-brasilia-fix/places?categoria=Pizzaria"
                      ).json()["total"] == 0


def test_bbox_filtra_e_reflete_total(client: TestClient):
    bbox = "-47.10,-22.95,-47.02,-22.88"  # cobre só Campinas, não Sumaré
    r = client.get(f"/api/datasets/batch-SP-pizzaria-fix-v2/places"
                   f"?bbox={bbox}").json()
    ids = {i["placeId"] for i in r["itens"]}
    assert "0xb:0x1" in ids and "0xb:0x3" not in ids
    assert r["total"] == 1
    marks = client.get(f"/api/datasets/batch-SP-pizzaria-fix-v2/marks?bbox={bbox}").json()
    assert marks["exibidos"] == 1


def test_ordenar_por_nota_null_no_fim(client: TestClient):
    r = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places?ordenar=nota").json()
    notas = [i["nota"] for i in r["itens"]]
    # desc: 4.5, 3.9 (0xb:0x2 do index), null por último
    assert notas[-1] is None and notas[0] == max(n for n in notas if n is not None)
    r2 = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places?ordenar=nota&dir=asc").json()
    notas2 = [i["nota"] for i in r2["itens"]]
    assert notas2[-1] is None and notas2[0] == min(n for n in notas2 if n is not None)


def test_ordenar_relevancia(client: TestClient):
    r = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places"
                   "?q=pizzaria&ordenar=relevancia").json()
    assert r["itens"][0]["nome"].startswith("Pizzaria")


def test_paginacao_consistente(client: TestClient):
    r1 = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places"
                    "?ordenar=nome&dir=asc&page=1&page_size=1").json()
    r2 = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places"
                    "?ordenar=nome&dir=asc&page=2&page_size=1").json()
    assert r1["total"] == 2 and r2["pages"] == 2
    assert r1["itens"] != r2["itens"]


def test_registros_sem_coordenadas_permanecem_na_lista(client: TestClient):
    r = client.get("/api/datasets/DF-brasilia-fix/places").json()
    nomes = {i["nome"] for i in r["itens"]}
    assert "Escritório Sem Tudo" in nomes
    assert all(i["hasCoordenadas"] is False
               for i in r["itens"] if i["nome"] == "Escritório Sem Tudo")


def test_municipio_aceita_repetido_uma_vez(client: TestClient):
    r = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places?municipio=Campinas").json()
    ids = [i["placeId"] for i in r["itens"]]
    assert ids.count("0xb:0x1") == 1


def test_parametros_invalidos(client: TestClient):
    assert client.get("/api/datasets/DF-brasilia-fix/places?has_site=x").status_code == 422
    assert client.get("/api/datasets/DF-brasilia-fix/places?ordenar=cafe").status_code == 422
    assert client.get("/api/datasets/DF-brasilia-fix/places?page=0").status_code == 422
    assert client.get("/api/datasets/DF-brasilia-fix/places?page_size=999").status_code == 422
    assert client.get("/api/datasets/DF-brasilia-fix/places?bbox=1,2,3").status_code == 422


# --------------------------------------------------------------------------- #
# API: facetas, detalhe, marks, municípios, erros
# --------------------------------------------------------------------------- #

def test_facetas(client: TestClient):
    f = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/facets").json()
    assert f["total"] == 2
    assert f["categorias"][0] == {"valor": "Pizzaria", "n": 2}
    assert f["municipios"][0]["n"] >= 1
    # nota: só o consolidado tem nota (4.5) e avaliações (80)
    assert f["nota"] == {"min": 4.5, "max": 4.5, "com": 1}
    assert f["avaliacoes"]["com"] == 1 and f["avaliacoes"]["min"] == 80
    assert f["comSite"] == 1 and f["semSite"] == 1
    assert f["comCoordenadas"] == 2 and f["semCoordenadas"] == 0


def test_facetas_dataset_v1(client: TestClient):
    f = client.get("/api/datasets/DF-brasilia-fix/facets").json()
    assert f["total"] == 2
    assert f["estados"][0]["valor"] == "DF"
    assert f["avaliacoes"]["com"] == 1  # 1 registro tem avaliações
    assert f["comTelefone"] == 1 and f["semTelefone"] == 1
    assert f["comSite"] == 0 and f["semSite"] == 2


def test_detalhe_completo(client: TestClient):
    r = client.get("/api/datasets/DF-brasilia-fix/places/0xa:0x2")
    assert r.status_code == 200
    body = r.json()
    assert body["datasetId"] == "DF-brasilia-fix"
    place = body["place"]
    assert place["lat"] is None and place["hasCoordenadas"] is False
    assert place["nome"] == "Escritório Sem Tudo"


def test_detalhe_404(client: TestClient):
    r = client.get("/api/datasets/DF-brasilia-fix/places/0xnao:existe")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "not_found"


def test_marks_so_com_coordenadas(client: TestClient):
    marks = client.get("/api/datasets/DF-brasilia-fix/marks").json()
    assert marks["exibidos"] == 1 and marks["total"] == 1
    assert all(p["lat"] is not None and p["lng"] is not None for p in marks["pontos"])
    assert marks["cap"] >= 1


def test_municipios_autocomplete(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    geo = tmp_path / "municipios_geo.json"
    geo.write_text(json.dumps({"municipios": {
        "5300108": {"id": 5300108, "nome": "Brasília", "uf": "DF", "lat": -15.78,
                    "lng": -47.91, "raio_km": 25.0},
        "3550308": {"id": 3550308, "nome": "São Paulo", "uf": "SP", "lat": -23.55,
                    "lng": -46.63, "raio_km": 12.0},
    }}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(app_mod, "MUNICIPIOS_GEO", geo)
    app_mod._municipios.cache_clear()
    c = TestClient(app_mod.app)

    exato = c.get("/api/municipios?q=brasilia").json()
    assert exato["itens"][0]["nome"] == "Brasília"
    prefixo = c.get("/api/municipios?q=sao").json()
    assert any(x["nome"] == "São Paulo" for x in prefixo["itens"])
    vazio = c.get("/api/municipios?q=xyz").json()
    assert vazio["itens"] == []


def test_dataset_desconhecido(client: TestClient):
    r = client.get("/api/datasets/nao-existe/places")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "dataset_not_found"


def test_health_e_datasets(client: TestClient):
    body = client.get("/api/health").json()
    assert body["ok"] is True and body["datasets"] == 2
    listing = client.get("/api/datasets").json()
    ids = [d["id"] for d in listing]
    assert len(ids) == 2
    by_id = {d["id"]: d for d in listing}
    assert by_id["batch-SP-pizzaria-fix-v2"]["consolidado"] is True
    assert by_id["batch-SP-pizzaria-fix-v2"]["uf"] == "SP"
    assert by_id["batch-SP-pizzaria-fix-v2"]["metricas"]["requisicoes"] == 4
    assert by_id["DF-brasilia-fix"]["tipo"] == "v1"
    assert by_id["DF-brasilia-fix"]["uf"] == "DF"
    assert by_id["DF-brasilia-fix"]["termo"] == "advocacia"


def test_catalogo_segmentos(client: TestClient):
    import json
    from pathlib import Path
    r = client.get("/api/catalogo")
    assert r.status_code == 200
    data = r.json()
    assert set(data.keys()) == {"profissionais", "estabelecimentos"}
    # compara com lista.json real
    real = json.loads((Path(__file__).resolve().parents[2] / "lista.json").read_text(encoding="utf-8"))
    assert data == real
    total = sum(len(v) for g in data.values() for v in g.values())
    assert total == 2945
