#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testes do adaptador de consulta (Fase 6 — documentos).

As fixtures aqui são SINTÉTICAS, criadas em tmp por este arquivo (identificadas
com o comentário `FIXTURE`), para poder testar endpoints/contratos sem depender
de `out/` e sem executar o scraper. Nunca usadas como dados de apresentação.
"""

from __future__ import annotations

import csv
import io
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import server.app as app_mod  # noqa: E402
from server import datasource as ds  # noqa: E402
from server import query  # noqa: E402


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
        "termos": ["pizzaria", "hamburgueria"],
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


@pytest.fixture()
def out_multi_uf(tmp_path: Path) -> Path:
    """FIXTURE: dataset v2 com um lugar em SP e outro em RJ (filtro multi-UF)."""
    out = tmp_path / "out_multi_uf"
    out.mkdir()
    batch = out / "batch-SP+RJ-servicos-fix-v2"
    sp = batch / "sp-campinas"
    rj = batch / "rj-niteroi"
    sp.mkdir(parents=True)
    rj.mkdir()
    (sp / "index.json").write_text(json.dumps({
        "estado": "SP", "cidade": "Campinas", "termo": "servicos",
        "lugares": [_place("0xd:0x1", "Empresa SP", categoria="Serviço",
                           lat=-22.90, lng=-47.06, cidade="Campinas", uf="SP")],
    }, ensure_ascii=False), encoding="utf-8")
    (rj / "index.json").write_text(json.dumps({
        "estado": "RJ", "cidade": "Niterói", "termo": "servicos",
        "lugares": [_place("0xd:0x2", "Empresa RJ", categoria="Serviço",
                           lat=-22.88, lng=-43.10, cidade="Niterói", uf="RJ")],
    }, ensure_ascii=False), encoding="utf-8")
    return out


@pytest.fixture()
def client_multi_uf(out_multi_uf: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("MAPS_OUT_DIR", str(out_multi_uf))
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


def test_estado_repetido_em_places(client_multi_uf: TestClient):
    r = client_multi_uf.get(
        "/api/datasets/batch-SP+RJ-servicos-fix-v2/places?estado=SP&estado=RJ"
    ).json()
    assert r["total"] == 2
    assert {i["nome"] for i in r["itens"]} == {"Empresa SP", "Empresa RJ"}


def test_estado_unico_continua_funcionando(client_multi_uf: TestClient):
    r = client_multi_uf.get(
        "/api/datasets/batch-SP+RJ-servicos-fix-v2/places?estado=SP"
    ).json()
    assert r["total"] == 1
    assert [i["nome"] for i in r["itens"]] == ["Empresa SP"]


def test_estado_vazio_nao_filtra(client_multi_uf: TestClient):
    r = client_multi_uf.get(
        "/api/datasets/batch-SP+RJ-servicos-fix-v2/places?estado="
    ).json()
    assert r["total"] == 2


def test_estado_repetido_em_marks(client_multi_uf: TestClient):
    marks = client_multi_uf.get(
        "/api/datasets/batch-SP+RJ-servicos-fix-v2/marks?estado=SP&estado=RJ"
    ).json()
    assert marks["total"] == 2 and marks["exibidos"] == 2


def test_estado_repetido_em_export(client_multi_uf: TestClient):
    r = client_multi_uf.get(
        "/api/datasets/batch-SP+RJ-servicos-fix-v2/export?estado=SP&estado=RJ&formato=jsonl"
    )
    objs = [json.loads(linha) for linha in r.text.splitlines() if linha]
    assert {o["placeId"] for o in objs} == {"0xd:0x1", "0xd:0x2"}
    r_sp = client_multi_uf.get(
        "/api/datasets/batch-SP+RJ-servicos-fix-v2/export?estado=SP&formato=jsonl"
    )
    objs_sp = [json.loads(linha) for linha in r_sp.text.splitlines() if linha]
    assert [o["placeId"] for o in objs_sp] == ["0xd:0x1"]


def test_filters_estados_normaliza_uf():
    recs = [{"uf": "SP"}, {"uf": "rj"}, {"uf": "MG"}]
    assert len(query.aplicar_filtros(recs, query.Filters(estados=["sp", "rj"]))) == 2
    assert query.Filters(estados=["sp"]).vazio() is False
    assert query.Filters().vazio() is True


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
    try:
        c = TestClient(app_mod.app)

        exato = c.get("/api/municipios?q=brasilia").json()
        assert exato["itens"][0]["nome"] == "Brasília"
        prefixo = c.get("/api/municipios?q=sao").json()
        assert any(x["nome"] == "São Paulo" for x in prefixo["itens"])
        vazio = c.get("/api/municipios?q=xyz").json()
        assert vazio["itens"] == []

        # uf aceita CSV, sem diferenciar maiúsculas: dois estados, um estado e
        # CSV com UF fora do fixture.
        dois = c.get("/api/municipios?q=a&uf=df,sp").json()
        assert len(dois["itens"]) == 2
        assert {x["uf"] for x in dois["itens"]} == {"DF", "SP"}
        so_sp = c.get("/api/municipios?q=a&uf=SP").json()
        assert [x["uf"] for x in so_sp["itens"]] == ["SP"]
        sp_rj = c.get("/api/municipios?q=a&uf=SP,RJ").json()
        assert [x["uf"] for x in sp_rj["itens"]] == ["SP"]
    finally:
        app_mod._municipios.cache_clear()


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


def test_dataset_expoe_termos(client: TestClient):
    d = client.get("/api/datasets/batch-SP-pizzaria-fix-v2").json()
    assert d["termos"] == ["pizzaria", "hamburgueria"]

    antigo = client.get("/api/datasets/DF-brasilia-fix").json()
    assert antigo["termos"] == []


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


# --------------------------------------------------------------------------- #
# API: exportação da visão filtrada (CSV/JSONL/GeoJSON/XLSX)
# --------------------------------------------------------------------------- #

COLUNAS_EXPORT = [
    "nome", "categoria", "telefone", "whatsapp", "site", "endereco", "bairro",
    "cidade", "uf", "nota", "avaliacoes", "email_principal", "instagram",
    "facebook", "linkedin", "site_status", "contato_score", "place_id", "lat",
    "lng", "url_maps",
]


def _csv(texto: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(texto)))


def test_export_csv_paridade_com_places(client: TestClient):
    total = client.get(
        "/api/datasets/batch-SP-pizzaria-fix-v2/places?has_site=sim"
    ).json()["total"]
    r = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/export?has_site=sim")
    assert r.status_code == 200
    assert total == 1
    assert len(_csv(r.text)) - 1 == total


def test_export_csv_bom_e_header(client: TestClient):
    r = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/export")
    assert r.content.startswith(b"\xef\xbb\xbf")
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    linhas = _csv(r.text)
    assert linhas[0] == ["\ufeff" + COLUNAS_EXPORT[0]] + COLUNAS_EXPORT[1:]
    assert len(linhas) - 1 == 2


def test_export_csv_protege_formula(client: TestClient, out_dir: Path):
    fonte = out_dir / "DF-brasilia-fix" / "index.json"
    data = json.loads(fonte.read_text(encoding="utf-8"))
    data["lugares"][0]["nome"] = "=1+1"
    fonte.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    app_mod._repo.cache_clear()  # FIXTURE alterada: recarrega o repositório
    c = TestClient(app_mod.app)

    linhas = _csv(c.get("/api/datasets/DF-brasilia-fix/export?colunas=nome").text)
    assert linhas[0] == ["\ufeffnome"]
    assert "'=1+1" in [linha[0] for linha in linhas[1:]]


def test_export_colunas_respeita_ordem(client: TestClient):
    r = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/export?colunas=nome,site")
    linhas = _csv(r.text)
    assert linhas[0] == ["\ufeffnome", "site"]
    assert all(len(linha) == 2 for linha in linhas)

    itens = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places").json()["itens"]
    assert len(linhas) - 1 == len(itens)
    assert linhas[1] == [itens[0]["nome"], itens[0]["site"] or ""]


def test_export_jsonl_uma_linha_por_registro(client: TestClient):
    total = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places").json()["total"]
    r = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/export?formato=jsonl")
    assert r.headers["content-type"] == "application/x-ndjson"
    linhas = [linha for linha in r.text.splitlines() if linha]
    assert len(linhas) == total == 2
    objs = [json.loads(linha) for linha in linhas]
    assert {o["placeId"] for o in objs} == {"0xb:0x1", "0xb:0x3"}


def test_export_geojson_pula_sem_coordenadas(client: TestClient):
    r = client.get("/api/datasets/DF-brasilia-fix/export?formato=geojson")
    assert r.headers["content-type"] == "application/geo+json"
    body = r.json()
    assert body["type"] == "FeatureCollection"
    # v1 tem 2 registros; só 1 tem coordenadas
    assert len(body["features"]) == 1
    feat = body["features"][0]
    assert feat["type"] == "Feature"
    assert feat["geometry"] == {"type": "Point", "coordinates": [-47.88, -15.79]}
    assert feat["properties"]["placeId"] == "0xa:0x1"
    assert "lat" not in feat["properties"] and "lng" not in feat["properties"]


def test_export_formato_invalido(client: TestClient):
    r = client.get("/api/datasets/DF-brasilia-fix/export?formato=xml")
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "param_invalid"


def test_export_content_disposition(client: TestClient):
    for formato, extensao in (
        ("csv", "csv"), ("jsonl", "jsonl"), ("geojson", "geojson"), ("xlsx", "xlsx")
    ):
        r = client.get(f"/api/datasets/batch-SP-pizzaria-fix-v2/export?formato={formato}")
        cd = r.headers["content-disposition"]
        assert cd.startswith("attachment;")
        assert "batch-SP-pizzaria-fix-v2" in cd
        assert cd.endswith(f'.{extensao}"')


XLSX_MEMBROS = {
    "[Content_Types].xml", "_rels/.rels", "xl/workbook.xml",
    "xl/_rels/workbook.xml.rels", "xl/worksheets/sheet1.xml",
}
XLSX_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _t(texto: str) -> str:
    """Célula de texto XLSX (espaços nas pontas preservados)."""
    return f'<t xml:space="preserve">{texto}</t>'


def _xlsx_sheet(conteudo: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
        assert set(z.namelist()) == XLSX_MEMBROS
        membros = {nome: z.read(nome) for nome in XLSX_MEMBROS}
    # os 5 membros precisam ser XML bem formado (senão o Excel pede reparo)
    for dados in membros.values():
        ET.fromstring(dados)
    return membros["xl/worksheets/sheet1.xml"].decode("utf-8")


def test_export_xlsx_basico(client: TestClient):
    total = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places").json()["total"]
    r = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/export?formato=xlsx")
    assert r.status_code == 200
    assert r.headers["content-type"] == XLSX_CT
    assert r.content.startswith(b"PK")
    sheet = _xlsx_sheet(r.content)
    assert sheet.count("<row ") == total + 1  # header + uma linha por registro
    for coluna in COLUNAS_EXPORT:
        assert _t(coluna) in sheet
    assert _t("Pizzaria Bella") in sheet
    assert _t("OnlyPizza Sem Contato") in sheet
    assert '<c r="J2"><v>4.5</v></c>' in sheet  # nota numérica, não string


def test_export_xlsx_colunas_e_celula_vazia(client: TestClient):
    r = client.get(
        "/api/datasets/batch-SP-pizzaria-fix-v2/export?formato=xlsx&colunas=nome,telefone"
    )
    sheet = _xlsx_sheet(r.content)
    assert (
        f'<row r="1"><c r="A1" t="inlineStr"><is>{_t("nome")}</is></c>'
        f'<c r="B1" t="inlineStr"><is>{_t("telefone")}</is></c></row>'
    ) in sheet
    assert _t("categoria") not in sheet
    assert '<c r="B3"/>' in sheet  # OnlyPizza sem telefone (nulls por último)


def test_export_xlsx_sem_formula(client: TestClient, out_dir: Path):
    fonte = out_dir / "DF-brasilia-fix" / "index.json"
    data = json.loads(fonte.read_text(encoding="utf-8"))
    data["lugares"][0]["nome"] = "=1+1"
    fonte.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    app_mod._repo.cache_clear()  # FIXTURE alterada: recarrega o repositório
    c = TestClient(app_mod.app)

    r = c.get("/api/datasets/DF-brasilia-fix/export?formato=xlsx&colunas=nome")
    sheet = _xlsx_sheet(r.content)
    assert _t("=1+1") in sheet
    assert "<f>" not in sheet


def test_export_xlsx_colunas_vazio_usa_padrao(client: TestClient):
    r = client.get(
        "/api/datasets/batch-SP-pizzaria-fix-v2/export?formato=xlsx&colunas="
    )
    sheet = _xlsx_sheet(r.content)
    assert _t("nome") in sheet
    assert _t("url_maps") in sheet


def test_export_xlsx_coluna_desconhecida(client: TestClient):
    total = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places").json()["total"]
    r = client.get(
        "/api/datasets/batch-SP-pizzaria-fix-v2/export"
        "?formato=xlsx&colunas=nome,inexistente"
    )
    sheet = _xlsx_sheet(r.content)
    assert sheet.count("<row ") == total + 1
    assert (
        f'<row r="1"><c r="A1" t="inlineStr"><is>{_t("nome")}</is></c>'
        f'<c r="B1" t="inlineStr"><is>{_t("inexistente")}</is></c></row>'
    ) in sheet
    for numero in range(2, total + 2):  # coluna desconhecida: célula vazia
        assert f'<c r="B{numero}"/>' in sheet


def test_export_jsonl_ignora_colunas(client: TestClient):
    total = client.get("/api/datasets/batch-SP-pizzaria-fix-v2/places").json()["total"]
    r = client.get(
        "/api/datasets/batch-SP-pizzaria-fix-v2/export?formato=jsonl&colunas=nome"
    )
    linhas = [linha for linha in r.text.splitlines() if linha]
    assert len(linhas) == total == 2
    for linha in linhas:
        obj = json.loads(linha)
        assert "nome" in obj
        assert "placeId" in obj  # colunas não restringe o JSONL


def test_xml_texto_float_nao_finito_vira_texto():
    for valor, texto in (
        (float("nan"), "nan"),
        (float("inf"), "inf"),
        (float("-inf"), "-inf"),
    ):
        tipo, interno = app_mod._xml_texto(valor)
        assert tipo == "inlineStr"  # nan/inf numérico faz o Excel pedir reparo
        assert "<v>" not in interno
        assert _t(texto) in interno
    # finitos seguem numéricos; bool continua texto (antes de int)
    assert app_mod._xml_texto(4.5) == ("", "<v>4.5</v>")
    assert app_mod._xml_texto(True)[0] == "inlineStr"


def test_export_formato_pdf_invalido(client: TestClient):
    r = client.get("/api/datasets/DF-brasilia-fix/export?formato=pdf")
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "param_invalid"


def test_export_csv_colunas_regressao(client: TestClient):
    linhas = _csv(
        client.get(
            "/api/datasets/batch-SP-pizzaria-fix-v2/export?colunas=nome,telefone"
        ).text
    )
    assert linhas[0] == ["\ufeffnome", "telefone"]
    assert len(linhas) - 1 == 2


# --------------------------------------------------------------------------- #
# FIXTURE: sidecar `_contatos.jsonl` (merge em memória, dataset intacto)
# --------------------------------------------------------------------------- #

def _contato(place_id: str, **campos) -> dict:
    base = {
        "place_id": place_id, "site": None, "site_final": None,
        "site_status": None, "site_titulo": None, "emails": [],
        "email_principal": None, "email_status": None, "telefones": [],
        "whatsapp": None, "redes": [], "fontes": [], "coletado_em": None,
        "erro": None,
    }
    base.update(campos)
    return base


def _jsonl(path: Path, rows: list) -> None:
    linhas = [r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)
              for r in rows]
    path.write_text("\n".join(linhas) + "\n", encoding="utf-8")


@pytest.fixture()
def out_contatos(tmp_path: Path) -> Path:
    """FIXTURE: sidecar nos três layouts (v1, v2 por cidade e consolidado)."""
    out = tmp_path / "out_contatos"
    out.mkdir()

    # ---- v1: index.json na raiz + sidecar -------------------------------- #
    v1 = out / "DF-contatos-fix"
    v1.mkdir()
    (v1 / "index.json").write_text(json.dumps({
        "estado": "DF", "cidade": "Brasília", "termo": "consultoria",
        "gerado_em": "2026-11-01T09:00:00-03:00",
        "lugares": [
            _place("0xc:0x1", "Empresa Completa", categoria="Consultoria",
                   nota=4.6, av=30, endereco="SQS 1 - Asa Sul, Brasília - DF",
                   bairro="Asa Sul", telefone="(61) 9999-0001",
                   whatsapp="(61) 98888-0001",
                   site="https://completa.example.com", lat=-15.80, lng=-47.90,
                   cidade="Brasília", uf="DF"),
            _place("0xc:0x2", "Empresa So Email", categoria="Consultoria",
                   nota=3.5, av=10, site=None, telefone=None, lat=-15.81,
                   lng=-47.91, cidade="Brasília", uf="DF"),
            _place("0xc:0x3", "Empresa Site Morto", categoria="Consultoria",
                   nota=None, av=None, site="https://morta.example.com",
                   telefone=None, lat=-15.82, lng=-47.92,
                   cidade="Brasília", uf="DF"),
            _place("0xc:0x4", "Empresa Sem Contato", categoria="Consultoria",
                   nota=5.0, av=100, site=None, telefone=None, lat=-15.83,
                   lng=-47.93, cidade="Brasília", uf="DF"),
        ],
    }, ensure_ascii=False), encoding="utf-8")
    _jsonl(v1 / "_contatos.jsonl", [
        _contato(
            "0xc:0x1", site="https://completa.example.com",
            site_final="https://www.completa.example.com/", site_status=200,
            site_titulo="Empresa Completa",
            emails=["contato@completa.example.com"],
            email_principal="contato@completa.example.com", email_status="mx_ok",
            telefones=["+55 61 9999-0001"], whatsapp="+55 61 9999-0001",
            redes=[
                {"tipo": "instagram", "url": "https://instagram.com/completa",
                 "handle": "completa"},
                {"tipo": "facebook", "url": "https://facebook.com/completa",
                 "handle": "completa"},
                {"tipo": "linkedin",
                 "url": "https://linkedin.com/company/completa",
                 "handle": "completa"},
            ],
            fontes=[{"campo": "email",
                     "url": "https://completa.example.com/contato",
                     "metodo": "mailto"}],
            coletado_em="2026-11-01T10:00:00-03:00",
        ),
        _contato(
            "0xc:0x2", emails=["vendas@soemail.example.com"],
            email_principal="vendas@soemail.example.com",
            email_status="publicado",
            redes=[{"tipo": "instagram", "url": "https://instagram.com/soemail",
                    "handle": "soemail"}],
            coletado_em="2026-11-02T10:00:00-03:00", erro="site fora do ar",
        ),
        _contato("0xc:0x3", site="https://morta.example.com", site_status=404,
                 coletado_em="2026-11-03T10:00:00-03:00"),
        "{linha malformada",
        {"site_status": 200},  # sem place_id: ignorada
    ])

    # ---- v2 sem consolidado: index por cidade + sidecar ------------------- #
    v2 = out / "SP-contatos-v2-fix"
    camp = v2 / "campinas"
    camp.mkdir(parents=True)
    (camp / "index.json").write_text(json.dumps({
        "estado": "SP", "cidade": "Campinas", "termo": "padaria",
        "engine": "endpoint",
        "lugares": [
            _place("0xd:0x1", "Padaria V2", categoria="Padaria", nota=4.2, av=25,
                   telefone=None, site="https://padaria.example.com",
                   lat=-22.90, lng=-47.06, cidade="Campinas", uf="SP"),
        ],
    }, ensure_ascii=False), encoding="utf-8")
    _jsonl(v2 / "_contatos.jsonl", [
        _contato("0xd:0x1", emails=["contato@padaria.example.com"],
                 email_principal="contato@padaria.example.com",
                 email_status="mx_ok", site_status=200,
                 coletado_em="2026-11-05T10:00:00-03:00"),
    ])

    # ---- v2 consolidado: _lugares_unicos.jsonl + sidecar ------------------ #
    cons = out / "SP-contatos-cons-fix"
    cidade = cons / "sumare"
    cidade.mkdir(parents=True)
    (cidade / "index.json").write_text(json.dumps({
        "estado": "SP", "cidade": "Sumaré", "termo": "padaria",
        "engine": "endpoint", "paginas": 1, "saturado": False,
        "parada": "pagina_vazia",
        "lugares": [
            _place("0xe:0x1", "Padaria Consolidada", categoria="Padaria",
                   nota=4.8, av=60, site=None, telefone=None, lat=-22.82,
                   lng=-47.26, cidade="Sumaré", uf="SP"),
        ],
    }, ensure_ascii=False), encoding="utf-8")
    _jsonl(cons / "_lugares_unicos.jsonl", [{
        "uf": "SP", "cidade": "Sumaré", "cidade_principal": "Sumaré",
        "termo": "padaria", "nome": "Padaria Consolidada", "categoria": "Padaria",
        "nota": 4.8, "avaliacoes": 60, "endereco": None, "bairro": None,
        "cep": None, "cidade_endereco": None, "uf_endereco": "SP",
        "municipio_confere": None, "telefone": None, "whatsapp": None,
        "whatsapp_url": None, "site": None, "place_id": "0xe:0x1",
        "place_id_url": None, "lat": -22.82, "lng": -47.26, "url_maps": None,
        "detalhe": "", "pasta": "sumare", "engine": "endpoint", "paginas": 1,
        "saturado": False, "parada": "pagina_vazia", "consulta": 0, "tile": "",
        "dist_centro_km": None, "cidades_origem": "Sumaré",
    }])
    _jsonl(cons / "_contatos.jsonl", [
        _contato("0xe:0x1", emails=["contato@cons.example.com"],
                 email_principal="contato@cons.example.com",
                 coletado_em="2026-11-06T10:00:00-03:00"),
    ])
    return out


@pytest.fixture()
def client_contatos(out_contatos: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("MAPS_OUT_DIR", str(out_contatos))
    app_mod._repo.cache_clear()
    return TestClient(app_mod.app)


# --------------------------------------------------------------------------- #
# Contatos: merge, cache, filtros, facetas, ordenação e exportação
# --------------------------------------------------------------------------- #

def test_merge_por_place_id_popula_contatos(out_contatos: Path):
    repos = ds.DatasetRepository(out_contatos)
    cache = repos.registros_de("DF-contatos-fix")
    rec = cache.por_id["0xc:0x1"]
    assert rec["emails"] == ["contato@completa.example.com"]
    assert rec["email_principal"] == "contato@completa.example.com"
    assert rec["email_status"] == "mx_ok"
    assert rec["telefones"] == ["+55 61 9999-0001"]
    assert [r["tipo"] for r in rec["redes"]] == ["instagram", "facebook", "linkedin"]
    assert rec["instagram"] == "https://instagram.com/completa"
    assert rec["facebook"] == "https://facebook.com/completa"
    assert rec["linkedin"] == "https://linkedin.com/company/completa"
    assert rec.get("tiktok") is None
    assert rec["site_status"] == 200
    assert rec["site_final"] == "https://www.completa.example.com/"
    assert rec["site_titulo"] == "Empresa Completa"
    assert rec["fontes"][0]["metodo"] == "mailto"
    assert rec["enriquecido_em"] == "2026-11-01T10:00:00-03:00"
    assert rec["contato_score"] == 100
    # whatsapp já existente no dataset não é sobrescrito pelo sidecar
    assert rec["whatsapp"] == "(61) 98888-0001"
    # lugar fora do sidecar não recebe merge nem score
    sem = cache.por_id["0xc:0x4"]
    assert "emails" not in sem and "contato_score" not in sem


def test_sidecar_entra_em_arquivos_de_todos_os_layouts(out_contatos: Path):
    infos = {i.id: i for i in ds.descobrir_datasets(out_contatos)}
    for dataset_id in ("DF-contatos-fix", "SP-contatos-v2-fix",
                       "SP-contatos-cons-fix"):
        assert any(p.name == "_contatos.jsonl" for p in infos[dataset_id].arquivos)
    repos = ds.DatasetRepository(out_contatos)
    v2 = repos.registros_de("SP-contatos-v2-fix").por_id["0xd:0x1"]
    cons = repos.registros_de("SP-contatos-cons-fix").por_id["0xe:0x1"]
    assert v2["email_principal"] == "contato@padaria.example.com"
    assert cons["email_principal"] == "contato@cons.example.com"


def test_sidecar_invalida_cache_por_mtime(out_contatos: Path):
    repos = ds.DatasetRepository(out_contatos, check_interval=0)
    assert repos.registros_de("DF-contatos-fix").por_id["0xc:0x4"].get(
        "contato_score") is None
    sidecar = out_contatos / "DF-contatos-fix" / "_contatos.jsonl"
    with sidecar.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(_contato(
            "0xc:0x4", emails=["novo@exemplo.com"],
            email_principal="novo@exemplo.com",
            coletado_em="2026-11-04T10:00:00-03:00",
        ), ensure_ascii=False) + "\n")
    rec = repos.registros_de("DF-contatos-fix").por_id["0xc:0x4"]
    assert rec["email_principal"] == "novo@exemplo.com"
    assert rec["contato_score"] == 50  # 35 e-mail + 10 nota + 5 avaliações


def test_sidecar_linha_malformada_ignorada(out_contatos: Path):
    cache = ds.DatasetRepository(out_contatos).registros_de("DF-contatos-fix")
    assert len(cache.records) == 4
    # a linha inválida e a linha sem place_id não geram merge
    assert sum(1 for r in cache.records if "contato_score" in r) == 3


def test_filtro_has_email(client_contatos: TestClient):
    base = "/api/datasets/DF-contatos-fix/places?has_email="
    sim = client_contatos.get(base + "sim").json()
    nao = client_contatos.get(base + "nao").json()
    assert {i["placeId"] for i in sim["itens"]} == {"0xc:0x1", "0xc:0x2"}
    assert {i["placeId"] for i in nao["itens"]} == {"0xc:0x3", "0xc:0x4"}


def test_filtro_has_social(client_contatos: TestClient):
    base = "/api/datasets/DF-contatos-fix/places?has_social="
    sim = client_contatos.get(base + "sim").json()
    nao = client_contatos.get(base + "nao").json()
    assert {i["placeId"] for i in sim["itens"]} == {"0xc:0x1", "0xc:0x2"}
    assert {i["placeId"] for i in nao["itens"]} == {"0xc:0x3", "0xc:0x4"}


def test_filtro_site_status(client_contatos: TestClient):
    base = "/api/datasets/DF-contatos-fix/places?site_status="
    ativo = client_contatos.get(base + "ativo").json()
    parado = client_contatos.get(base + "parado").json()
    erro = client_contatos.get(base + "erro").json()
    assert {i["placeId"] for i in ativo["itens"]} == {"0xc:0x1"}
    assert {i["placeId"] for i in parado["itens"]} == {"0xc:0x3"}
    assert {i["placeId"] for i in erro["itens"]} == {"0xc:0x2"}


def test_filtro_contato_score_min(client_contatos: TestClient):
    base = "/api/datasets/DF-contatos-fix/places?contato_score_min="
    assert {i["placeId"] for i in
            client_contatos.get(base + "40").json()["itens"]} == {"0xc:0x1", "0xc:0x2"}
    assert {i["placeId"] for i in
            client_contatos.get(base + "41").json()["itens"]} == {"0xc:0x1"}
    # score 0 entra; quem não foi enriquecido (score null) fica de fora
    assert {i["placeId"] for i in
            client_contatos.get(base + "0").json()["itens"]} == {
                "0xc:0x1", "0xc:0x2", "0xc:0x3"}


def test_parametros_de_contato_invalidos(client_contatos: TestClient):
    base = "/api/datasets/DF-contatos-fix/places?"
    assert client_contatos.get(base + "has_email=talvez").status_code == 422
    assert client_contatos.get(base + "has_social=talvez").status_code == 422
    assert client_contatos.get(base + "site_status=caiu").status_code == 422
    assert client_contatos.get(base + "contato_score_min=101").status_code == 422


def test_facetas_de_contato(client_contatos: TestClient):
    f = client_contatos.get("/api/datasets/DF-contatos-fix/facets").json()
    assert f["comEmail"] == 2 and f["semEmail"] == 2
    assert f["comSocial"] == 2 and f["comInstagram"] == 2
    assert f["sitesMortos"] == 2


def test_ordenar_por_contato_score(client_contatos: TestClient):
    base = "/api/datasets/DF-contatos-fix/places?ordenar=contato_score"
    desc = [i["placeId"] for i in
            client_contatos.get(base + "&dir=desc").json()["itens"]]
    asc = [i["placeId"] for i in
           client_contatos.get(base + "&dir=asc").json()["itens"]]
    assert desc == ["0xc:0x1", "0xc:0x2", "0xc:0x3", "0xc:0x4"]  # null no fim
    assert asc == ["0xc:0x3", "0xc:0x2", "0xc:0x1", "0xc:0x4"]


def test_export_csv_coluna_email_respeita_filtro(client_contatos: TestClient):
    r = client_contatos.get(
        "/api/datasets/DF-contatos-fix/export?has_email=sim"
        "&colunas=nome,email_principal,contato_score")
    linhas = _csv(r.text)
    assert linhas[0] == ["\ufeffnome", "email_principal", "contato_score"]
    assert len(linhas) - 1 == 2
    assert {linha[1] for linha in linhas[1:]} == {
        "contato@completa.example.com", "vendas@soemail.example.com"}


def test_export_preset_inclui_contatos(client_contatos: TestClient):
    header = _csv(client_contatos.get(
        "/api/datasets/DF-contatos-fix/export?has_email=sim").text)[0]
    for coluna in ("email_principal", "instagram", "facebook", "linkedin",
                   "site_status", "contato_score"):
        assert coluna in header


def test_dataset_meta_de_contatos(client_contatos: TestClient):
    d = client_contatos.get("/api/datasets/DF-contatos-fix").json()
    assert d["enriquecido"] is True
    assert d["enriquecidoEm"] == "2026-11-03T10:00:00-03:00"
    assert d["comEmail"] == 2 and d["semEmail"] == 2
    assert d["comSocial"] == 2 and d["comInstagram"] == 2
    assert d["sitesMortos"] == 2
    assert d["scoreMedio"] == 46.7


def test_dataset_sem_sidecar_continua_igual(client: TestClient):
    itens = client.get("/api/datasets/DF-brasilia-fix/places").json()["itens"]
    assert itens and all(i["emailPrincipal"] is None and i["contatoScore"] is None
                         for i in itens)
    d = client.get("/api/datasets/DF-brasilia-fix").json()
    assert d["enriquecido"] is False and d["enriquecidoEm"] is None
    assert d["comEmail"] == 0 and d["semEmail"] == d["total"]
    assert d["comSocial"] == 0 and d["comInstagram"] == 0
    assert d["sitesMortos"] == 0 and d["scoreMedio"] is None
    f = client.get("/api/datasets/DF-brasilia-fix/facets").json()
    assert f["comEmail"] == 0 and f["comSocial"] == 0 and f["sitesMortos"] == 0


# --------------------------------------------------------------------------- #
# Descoberta de runs v2 em _runs/<job_id> (consolidado na raiz do run)
# --------------------------------------------------------------------------- #

def test_descobrir_dataset_run_v2_na_raiz(tmp_path: Path):
    out = tmp_path / "out"
    run = out / "_runs" / "job1"
    (run / "sp-campinas").mkdir(parents=True)
    (run / "sp-campinas" / "index.json").write_text('{"lugares": []}', encoding="utf-8")
    (run / "_resumo.json").write_text("{}", encoding="utf-8")
    (run / "_lugares_unicos.jsonl").write_text('{"nome": "A"}\n', encoding="utf-8")

    infos = {i.id: i for i in ds.descobrir_datasets(out)}
    assert "job1" in infos
    assert "sp-campinas" not in infos
    assert infos["job1"].tipo == "v2"
    assert infos["job1"].consolidado is True


def test_descobrir_dataset_run_v2_resumo_sem_subpasta(tmp_path: Path):
    out = tmp_path / "out"
    run = out / "_runs" / "job3"
    run.mkdir(parents=True)
    (run / "_resumo.json").write_text("{}", encoding="utf-8")
    (run / "_lugares_unicos.jsonl").write_text('{"nome": "A"}\n', encoding="utf-8")

    infos = {i.id: i for i in ds.descobrir_datasets(out)}
    assert "job3" in infos
    assert infos["job3"].tipo == "v2"
    assert infos["job3"].fonte.name == "_lugares_unicos.jsonl"


def test_descobrir_dataset_run_resumo_e_index_na_raiz(tmp_path: Path):
    out = tmp_path / "out"
    run = out / "_runs" / "job4"
    run.mkdir(parents=True)
    (run / "_resumo.json").write_text("{}", encoding="utf-8")
    (run / "index.json").write_text('{"lugares": []}', encoding="utf-8")

    infos = {i.id: i for i in ds.descobrir_datasets(out)}
    assert "job4" in infos
    assert infos["job4"].tipo == "v2"


def test_descobrir_dataset_run_v1_no_filho(tmp_path: Path):
    out = tmp_path / "out"
    filho = out / "_runs" / "job2" / "DF-brasilia"
    filho.mkdir(parents=True)
    (filho / "index.json").write_text('{"lugares": []}', encoding="utf-8")

    infos = {i.id: i for i in ds.descobrir_datasets(out)}
    assert "DF-brasilia" in infos
    assert infos["DF-brasilia"].tipo == "v1"
    assert "job2" not in infos


# --------------------------------------------------------------------------- #
# Dados corrompidos: listagem tolerante e detalhe 422
# --------------------------------------------------------------------------- #

def _dataset_corrompido(out: Path, ident: str, index_texto: str,
                        resumo: dict | None = None) -> Path:
    pasta = out / ident / "sp-campinas"
    pasta.mkdir(parents=True)
    (pasta / "index.json").write_text(index_texto, encoding="utf-8")
    if resumo is not None:
        (out / ident / "_resumo.json").write_text(
            json.dumps(resumo, ensure_ascii=False), encoding="utf-8",
        )
    return out / ident


@pytest.mark.parametrize("index_texto", [
    '{"cidade": "Campinas", "lugares": {"0x1": "dict"}}',
    '{"cidade": "Campinas", "lugares": "texto"}',
    '{"cidade": "Campinas", "lugares": 7}',
    '{"cidade": "Campinas"}',
    '{"cidade": "Campinas", "lugares": [',
])
def test_listagem_tolera_dataset_corrompido(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, index_texto: str,
):
    out = tmp_path / "out"
    out.mkdir()
    _dataset_corrompido(
        out, "ruim-v2", index_texto,
        resumo={"metricas": ["nao", "e", "dict"]},
    )
    monkeypatch.setenv("MAPS_OUT_DIR", str(out))
    app_mod._repo.cache_clear()
    client = TestClient(app_mod.app)

    listagem = client.get("/api/datasets")
    assert listagem.status_code == 200, listagem.text
    por_id = {d["id"]: d for d in listagem.json()}
    assert "ruim-v2" in por_id
    assert por_id["ruim-v2"]["total"] == 0
    assert por_id["ruim-v2"]["metricas"] is None
    assert str(out) not in listagem.text

    detalhe = client.get("/api/datasets/ruim-v2")
    assert detalhe.status_code == 422, detalhe.text
    detail = detalhe.json()["detail"]
    assert detail["code"] == "dataset_invalido"
    assert "ruim-v2" in detail["msg"]
    assert "sp-campinas/index.json" in detail["msg"]
    assert str(out) not in detalhe.text


def test_listagem_e_detalhe_toleram_metricas_invalidas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    out = tmp_path / "out"
    out.mkdir()
    _dataset_corrompido(
        out, "bom-v2",
        '{"cidade": "Campinas", "lugares": []}',
        resumo={"metricas": "nao-e-dict"},
    )
    monkeypatch.setenv("MAPS_OUT_DIR", str(out))
    app_mod._repo.cache_clear()
    client = TestClient(app_mod.app)

    listagem = client.get("/api/datasets")
    assert listagem.status_code == 200, listagem.text
    assert listagem.json()[0]["metricas"] is None

    detalhe = client.get("/api/datasets/bom-v2")
    assert detalhe.status_code == 200, detalhe.text
    assert detalhe.json()["metricas"] is None


def test_detalhe_jsonl_consolidado_invalido_422(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    out = tmp_path / "out"
    out.mkdir()
    pasta = out / "ruim-jsonl"
    pasta.mkdir()
    (pasta / "_lugares_unicos.jsonl").write_text(
        '{"place_id": "0x1", "nome": "Pizzaria A"}\n{nao e json\n',
        encoding="utf-8",
    )
    cidade = pasta / "sp-campinas"
    cidade.mkdir()
    (cidade / "index.json").write_text(
        json.dumps({"cidade": "Campinas", "lugares": [
            {"place_id": "0x9", "nome": "Fallback nunca lido"},
        ]}),
        encoding="utf-8",
    )
    monkeypatch.setenv("MAPS_OUT_DIR", str(out))
    app_mod._repo.cache_clear()
    client = TestClient(app_mod.app)

    listagem = client.get("/api/datasets")
    assert listagem.status_code == 200, listagem.text

    detalhe = client.get("/api/datasets/ruim-jsonl")
    assert detalhe.status_code == 422, detalhe.text
    detail = detalhe.json()["detail"]
    assert detail["code"] == "dataset_invalido"
    assert "ruim-jsonl" in detail["msg"]
    assert "_lugares_unicos.jsonl:2" in detail["msg"]
    assert str(out) not in detalhe.text


def test_detalhe_jsonl_consolidado_vazio_200_sem_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    out = tmp_path / "out"
    out.mkdir()
    pasta = out / "vazio-jsonl"
    pasta.mkdir()
    (pasta / "_lugares_unicos.jsonl").write_text("", encoding="utf-8")
    cidade = pasta / "sp-campinas"
    cidade.mkdir()
    (cidade / "index.json").write_text(
        json.dumps({"cidade": "Campinas", "lugares": [
            {"place_id": "0x9", "nome": "Fallback nunca lido"},
        ]}),
        encoding="utf-8",
    )
    monkeypatch.setenv("MAPS_OUT_DIR", str(out))
    app_mod._repo.cache_clear()
    client = TestClient(app_mod.app)

    detalhe = client.get("/api/datasets/vazio-jsonl")
    assert detalhe.status_code == 200, detalhe.text
    assert detalhe.json()["total"] == 0

    places = client.get("/api/datasets/vazio-jsonl/places")
    assert places.status_code == 200, places.text
    assert places.json()["total"] == 0


def test_dataset_meta_tolera_iterdir_indisponivel(tmp_path: Path):
    info = ds.DatasetInfo(
        id="sumiu-v2", path=tmp_path / "sumiu", tipo="v2",
        consolidado=False, fonte=None,
        arquivos=[tmp_path / "sumiu" / "_resumo.json"],
        resumo={"metricas": ["invalido"]},
    )
    cache = ds.DatasetCache(info=info, mtime_key=info.mtime_key(), records=[])

    meta = ds.DatasetRepository(tmp_path).dataset_meta(info, cache)

    assert meta["cidades"] == 0
    assert meta["metricas"] is None


# --------------------------------------------------------------------------- #
# Coordenadas que não servem para o mapa (centro do Brasil, fora do país)
# --------------------------------------------------------------------------- #

def test_coordenada_confiavel():
    from server.datasource import coordenada_confiavel

    assert coordenada_confiavel(-22.9, -47.06)              # Campinas
    assert not coordenada_confiavel(-14.4095, -51.3169)     # centro do Brasil (sem endereço)
    assert not coordenada_confiavel(35.99, -18.83)          # Atlântico
    assert not coordenada_confiavel(None, -47.0)


def test_preparar_descarta_coordenada_do_centro_do_brasil():
    from server.datasource import _preparar

    rec = _preparar({"nome": "Atende em área", "lat": -14.4095, "lng": -51.3169})
    assert rec["lat"] is None and rec["lng"] is None
    assert rec["has_coordenadas"] is False
    ok = _preparar({"nome": "Loja", "lat": -22.9, "lng": -47.06})
    assert ok["has_coordenadas"] is True


def test_enquadramento_ignora_poucos_pontos_distantes():
    from server.datasource import enquadramento

    # 200 pontos em Campinas + 5 distantes (2,4%, como na coleta real de pet shops)
    lats = [-22.9 - i * 0.001 for i in range(200)] + [-1.0, -27.0, -23.4, -14.4, -20.4]
    lngs = [-47.0 - i * 0.001 for i in range(200)] + [-48.0, -48.6, -51.9, -51.3, -50.0]
    caixa = enquadramento(lats, lngs)
    assert caixa["maxLat"] < -22.8 and caixa["minLat"] > -23.2   # os distantes não puxam o zoom
    assert caixa["minLng"] > -47.3
    assert enquadramento([], []) is None
    pequena = enquadramento([-23.0, -1.0], [-46.0, -48.0])  # < 50 pontos: caixa exata
    assert pequena == {"minLng": -48.0, "minLat": -23.0, "maxLng": -46.0, "maxLat": -1.0}
