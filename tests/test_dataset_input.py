"""Testes do leitor único de datasets (v1 e v2).

As fixtures são SINTÉTICAS, criadas em ``tempfile`` por este arquivo
(identificadas com o comentário ``FIXTURE``), sem depender de ``out/``.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from maps_v2.dataset import (  # noqa: E402
    LAYOUT_CIDADES,
    LAYOUT_CONSOLIDADO,
    LAYOUT_INDEX_UNICO,
    DatasetPlace,
    identity_key,
    iter_places,
    load_places,
    normalize_site,
    scan_dataset,
)
# FIXTURE: mesmas chaves do consolidado do motor v2 (fonte única: CAMPOS).
from maps_v2.consolidate import CAMPOS as CAMPOS_V2  # noqa: E402
from server.datasource import norm  # noqa: E402  (só para o teste de paridade)

# FIXTURE: mesmas 20 chaves do consolidado do batch v1.
CAMPOS_V1 = [
    "uf", "cidade", "termo", "ordem", "nome", "categoria", "nota",
    "avaliacoes", "endereco", "bairro", "telefone", "whatsapp", "site",
    "place_id", "place_id_url", "lat", "lng", "url_maps", "detalhe", "pasta",
]


# --------------------------------------------------------------------------- #
# FIXTURE: construtores de registros sintéticos
# --------------------------------------------------------------------------- #

def _place_index(pid=None, nome="Pizzaria Teste", **extra) -> dict:
    """FIXTURE: lugar no formato ``lugares[]`` de um index.json (v1 ou v2)."""
    base = {
        "ordem": 1,
        "nome": nome,
        "place_id": pid,
        "place_id_url": None,
        "url_maps": None,
        "url_detalhe": None,
        "coordenadas": {"lat": -22.9, "lng": -47.06},
        "categoria": "Pizzaria",
        "categorias": ["Pizzaria"],
        "nota": 4.6,
        "avaliacoes": 123,
        "endereco": None,
        "bairro": None,
        "telefone": None,
        "whatsapp": None,
        "site": None,
        "foto": None,
        "origem": {"lote": 1, "posicao": 0},
        "detalhe": None,
    }
    base.update(extra)
    return base


def _linha_v1(pid="0xv1:0x1", nome="Pizzaria V1", **extra) -> dict:
    """FIXTURE: linha do ``_lugares_unicos.jsonl`` do batch v1 (20 chaves)."""
    linha = {
        "uf": "SP",
        "cidade": "Campinas",
        "termo": "pizzaria",
        "ordem": 1,
        "nome": nome,
        "categoria": "Pizzaria",
        "nota": 4.5,
        "avaliacoes": 80,
        "endereco": "Rua A, 10 - Centro, Campinas - SP",
        "bairro": "Centro",
        "telefone": "(19) 3333-4444",
        "whatsapp": None,
        "site": None,
        "place_id": pid,
        "place_id_url": None,
        "lat": -22.9,
        "lng": -47.06,
        "url_maps": None,
        "detalhe": "",
        "pasta": "sp-campinas",
    }
    linha.update(extra)
    return linha


def _linha_v2(pid="0xv2:0x1", nome="Pizzaria V2", **extra) -> dict:
    """FIXTURE: linha do ``_lugares_unicos.jsonl`` do motor v2 (chaves de CAMPOS)."""
    linha = {
        "uf": "SP",
        "cidade": "Campinas",
        "cidade_principal": "Campinas",
        "termo": "pizzaria",
        "ordem": 1,
        "nome": nome,
        "categoria": "Pizzaria",
        "nota": 4.7,
        "avaliacoes": 210,
        "endereco": "Av. B, 20 - Cambuí, Campinas - SP, 13000-000",
        "bairro": "Cambuí",
        "cep": "13000-000",
        "cidade_endereco": "Campinas",
        "uf_endereco": "SP",
        "municipio_confere": True,
        "telefone": "(19) 3222-1111",
        "whatsapp": "+55 (19) 99999-8888",
        "whatsapp_url": "https://wa.me/5519999998888",
        "site": "pizzaria.com.br",
        "place_id": pid,
        "place_id_url": None,
        "lat": -22.89,
        "lng": -47.05,
        "url_maps": None,
        "detalhe": "sp-campinas/places/abc.json",
        "pasta": "sp-campinas",
        "engine": "endpoint",
        "paginas": 3,
        "saturado": True,
        "parada": "saturado",
        "consulta": 2,
        "tile": "t1",
        "dist_centro_km": 1.2,
        "longe": False,
        "cidades_origem": "Campinas",
        "categorias": "Pizzaria|Italiana",
        "foto": "https://lh3.googleusercontent.com/foto.jpg",
        "url_detalhe": "https://www.google.com/maps/search/?api=1&query=Pizzaria+V2",
    }
    linha.update(extra)
    return linha


# --------------------------------------------------------------------------- #
# Base com diretório temporário
# --------------------------------------------------------------------------- #

class DatasetTempCase(unittest.TestCase):
    """Base que cria um diretório temporário limpo por teste."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _json(self, rel: str, data) -> Path:
        path = self.dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def _jsonl(self, rel: str, rows: list[dict]) -> Path:
        path = self.dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
            encoding="utf-8",
        )
        return path

    def _texto(self, rel: str, texto: str) -> Path:
        path = self.dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(texto, encoding="utf-8")
        return path

    def _index(self, rel: str, lugares: list[dict], *, cidade="Campinas",
               estado="SP", **topo) -> Path:
        """FIXTURE: index.json com o topo comum aos layouts v1 e v2."""
        data = {
            "estado": estado,
            "cidade": cidade,
            "termo": "pizzaria",
            "consulta": f"pizzaria em {cidade}, {estado}, Brasil",
            "url_busca": "https://www.google.com/maps/search/pizzaria",
            "gerado_em": "2026-11-24T10:00:00-03:00",
            "total_lugares": len(lugares),
            "lugares": lugares,
        }
        data.update(topo)
        return self._json(rel, data)


# --------------------------------------------------------------------------- #
# 1. index.json único da v1
# --------------------------------------------------------------------------- #

class IndexUnicoV1Tests(DatasetTempCase):
    def test_layout_origem_e_contexto_do_topo(self):
        self._index("index.json", [
            _place_index("0x1:0x2", "Pizzaria do Zé", site="ze.com.br"),
        ])
        scan = scan_dataset(self.dir)
        self.assertEqual(scan.layout, LAYOUT_INDEX_UNICO)
        self.assertEqual(scan.origem, "v1")
        self.assertEqual(scan.avisos, [])
        self.assertEqual(scan.arquivos, [self.dir / "index.json"])
        self.assertEqual(len(scan.places), 1)
        place = scan.places[0]
        self.assertEqual(place.place_id, "0x1:0x2")
        self.assertEqual(place.nome, "Pizzaria do Zé")
        self.assertEqual(place.cidade, "Campinas")
        self.assertEqual(place.uf, "SP")
        self.assertEqual(place.site, "https://ze.com.br")
        self.assertEqual(place.categoria, "Pizzaria")
        self.assertEqual(place.origem, "v1")
        self.assertEqual(place.layout, LAYOUT_INDEX_UNICO)

    def test_uf_ausente_no_topo_vira_none(self):
        self._json("index.json", {
            "cidade": "Campinas",
            "termo": "pizzaria",
            "lugares": [_place_index("0x1:0x2", "Sem UF")],
        })
        scan = scan_dataset(self.dir)
        self.assertEqual(scan.layout, LAYOUT_INDEX_UNICO)
        self.assertIsNone(scan.places[0].uf)


# --------------------------------------------------------------------------- #
# 2. consolidado da v1 (batch)
# --------------------------------------------------------------------------- #

class ConsolidadoV1Tests(DatasetTempCase):
    def test_layout_origem_e_campos_das_20_chaves(self):
        self.assertEqual(len(CAMPOS_V1), 20)
        self.assertEqual(set(_linha_v1()), set(CAMPOS_V1))
        self._jsonl("_lugares_unicos.jsonl", [
            _linha_v1(site="a.com"),
            _linha_v1(pid="0xv1:0x2", nome="Outra Pizzaria"),
        ])
        scan = scan_dataset(self.dir)
        self.assertEqual(scan.layout, LAYOUT_CONSOLIDADO)
        self.assertEqual(scan.origem, "v1")
        self.assertEqual(scan.arquivos, [self.dir / "_lugares_unicos.jsonl"])
        self.assertEqual(
            [p.nome for p in scan.places], ["Pizzaria V1", "Outra Pizzaria"]
        )
        place = scan.places[0]
        self.assertEqual(place.place_id, "0xv1:0x1")
        self.assertEqual(place.cidade, "Campinas")
        self.assertEqual(place.uf, "SP")
        self.assertEqual(place.telefone, "(19) 3333-4444")
        self.assertEqual(place.site, "https://a.com")
        self.assertEqual(place.endereco, "Rua A, 10 - Centro, Campinas - SP")
        self.assertEqual(place.categoria, "Pizzaria")


# --------------------------------------------------------------------------- #
# 3. consolidado da v2
# --------------------------------------------------------------------------- #

class ConsolidadoV2Tests(DatasetTempCase):
    def test_layout_origem(self):
        self.assertEqual(set(_linha_v2()), set(CAMPOS_V2))
        self._jsonl("_lugares_unicos.jsonl", [_linha_v2()])
        scan = scan_dataset(self.dir)
        self.assertEqual(scan.layout, LAYOUT_CONSOLIDADO)
        self.assertEqual(scan.origem, "v2")
        place = scan.places[0]
        self.assertEqual(place.cidade, "Campinas")
        self.assertEqual(place.uf, "SP")
        self.assertEqual(place.whatsapp, "+55 (19) 99999-8888")
        self.assertEqual(place.site, "https://pizzaria.com.br")
        self.assertEqual(place.origem, "v2")


# --------------------------------------------------------------------------- #
# 4. v2 sem consolidar (uma pasta por cidade)
# --------------------------------------------------------------------------- #

class CidadesV2Tests(DatasetTempCase):
    def test_duas_pastas_de_cidade(self):
        self._index(
            "campinas/index.json",
            [_place_index("0xc:0x1", "C1")],
            cidade="Campinas",
            engine="endpoint",
        )
        self._index(
            "sorocaba/index.json",
            [_place_index("0xs:0x1", "S1")],
            cidade="Sorocaba",
            engine="endpoint",
        )
        scan = scan_dataset(self.dir)
        self.assertEqual(scan.layout, LAYOUT_CIDADES)
        self.assertEqual(scan.origem, "v2")
        self.assertEqual([p.nome for p in scan.places], ["C1", "S1"])
        self.assertEqual(
            [p.cidade for p in scan.places], ["Campinas", "Sorocaba"]
        )
        self.assertEqual([p.uf for p in scan.places], ["SP", "SP"])
        self.assertEqual(len(scan.arquivos), 2)


# --------------------------------------------------------------------------- #
# 5. dedupe entre pastas de cidade
# --------------------------------------------------------------------------- #

class DedupeTests(DatasetTempCase):
    def test_mesmo_place_id_entre_pastas(self):
        self._index(
            "campinas/index.json",
            [_place_index("0xdup:0x1", "Duplicada")],
            cidade="Campinas",
            engine="endpoint",
        )
        self._index(
            "sorocaba/index.json",
            [_place_index("0xdup:0x1", "Duplicada", site="//cdn.x.com/foto")],
            cidade="Sorocaba",
            engine="endpoint",
        )
        self.assertEqual(len(scan_dataset(self.dir).places), 2)
        places = load_places(self.dir)
        self.assertEqual(len(places), 1)
        self.assertEqual(places[0].cidade, "Campinas")
        self.assertEqual(places[0].site, "https://cdn.x.com/foto")


# --------------------------------------------------------------------------- #
# 6. identidade sem place_id
# --------------------------------------------------------------------------- #

class IdentidadeFallbackTests(DatasetTempCase):
    def test_acento_caixa_e_espaco(self):
        self._index(
            "campinas/index.json",
            [
                _place_index(
                    None, "  Café São João  ",
                    endereco="  Rua das Flores, 10  ",
                ),
                _place_index(
                    None, "cafe sao joao",
                    endereco="rua das flores, 10",
                ),
            ],
            engine="endpoint",
        )
        scan = scan_dataset(self.dir)
        self.assertEqual(len(scan.places), 2)
        self.assertEqual(
            identity_key(scan.places[0]), identity_key(scan.places[1])
        )
        self.assertEqual(len(load_places(self.dir)), 1)


# --------------------------------------------------------------------------- #
# 7. paridade com a normalização do servidor
# --------------------------------------------------------------------------- #

class ParidadeNormTests(unittest.TestCase):
    def test_identity_key_igual_ao_norm_do_servidor(self):
        dificeis = [
            "São Paulo",
            "SÃO PAULO",
            "sao paulo",
            "  São   Paulo  ",
            "Ação & Cia",
            "çãõ",
            "Café  com   espaços",
            "Açaí",
            "Rua  XV  de  Novembro",
            "  Maceió  ",
        ]
        for nome in dificeis:
            for endereco in dificeis:
                place = DatasetPlace(
                    place_id=None,
                    nome=nome,
                    site=None,
                    cidade=None,
                    uf=None,
                    telefone=None,
                    whatsapp=None,
                    endereco=endereco,
                    categoria=None,
                    origem="v1",
                    layout=LAYOUT_INDEX_UNICO,
                    registro={},
                )
                self.assertEqual(
                    identity_key(place),
                    f"{norm(nome)}|{norm(endereco)}",
                    msg=f"nome={nome!r} endereco={endereco!r}",
                )


# --------------------------------------------------------------------------- #
# 8. normalize_site
# --------------------------------------------------------------------------- #

class NormalizeSiteTests(unittest.TestCase):
    def test_casos(self):
        self.assertEqual(normalize_site("empresa.com.br"), "https://empresa.com.br")
        self.assertEqual(normalize_site("//cdn.x.com"), "https://cdn.x.com")
        self.assertIsNone(normalize_site("javascript:void(0)"))
        self.assertIsNone(normalize_site("  "))
        self.assertEqual(normalize_site("http://a.b"), "http://a.b")
        self.assertIsNone(normalize_site("mailto:contato@x.com"))
        self.assertIsNone(normalize_site("tel:+5511999998888"))
        self.assertEqual(normalize_site("  https://a.b/c  "), "https://a.b/c")
        self.assertIsNone(normalize_site(None))


# --------------------------------------------------------------------------- #
# 9. tolerância a arquivos ruins
# --------------------------------------------------------------------------- #

class ToleranciaTests(DatasetTempCase):
    def test_jobs_e_runs_ignorados(self):
        self._index(
            "_jobs/abc/index.json",
            [_place_index("0xj:0x1", "Job")],
            engine="endpoint",
        )
        self._index(
            "_runs/run1/cidade/index.json",
            [_place_index("0xr:0x1", "Run")],
            engine="endpoint",
        )
        self._index(
            "sorocaba/index.json",
            [_place_index("0xs:0x1", "Boa")],
            cidade="Sorocaba",
            engine="endpoint",
        )
        scan = scan_dataset(self.dir)
        self.assertEqual([p.nome for p in scan.places], ["Boa"])
        self.assertEqual(scan.arquivos, [self.dir / "sorocaba" / "index.json"])

    def test_json_malformado_gera_aviso_e_nao_interrompe(self):
        self._texto("campinas/index.json", "{ isto nao e json")
        self._index(
            "sorocaba/index.json",
            [_place_index("0xs:0x1", "Boa")],
            cidade="Sorocaba",
            engine="endpoint",
        )
        scan = scan_dataset(self.dir)
        self.assertEqual(scan.layout, LAYOUT_CIDADES)
        self.assertEqual(len(scan.places), 1)
        self.assertEqual(len(scan.avisos), 1)
        self.assertIn("ignorado", scan.avisos[0])
        self.assertIn("campinas", scan.avisos[0])

    def test_linha_jsonl_invalida_gera_aviso(self):
        path = self._jsonl("_lugares_unicos.jsonl", [_linha_v1()])
        with path.open("a", encoding="utf-8") as fh:
            fh.write("{quebrada\n")
        scan = scan_dataset(self.dir)
        self.assertEqual(scan.layout, LAYOUT_CONSOLIDADO)
        self.assertEqual(len(scan.places), 1)
        self.assertTrue(any("linha 2" in aviso for aviso in scan.avisos))


# --------------------------------------------------------------------------- #
# 10. diretório vazio/inexistente
# --------------------------------------------------------------------------- #

class ErrosTests(DatasetTempCase):
    def test_diretorio_vazio_value_error(self):
        with self.assertRaises(ValueError) as ctx:
            scan_dataset(self.dir)
        self.assertIn(str(self.dir), str(ctx.exception))

    def test_diretorio_inexistente_file_not_found(self):
        with self.assertRaises(FileNotFoundError) as ctx:
            scan_dataset(self.dir / "nao-existe")
        self.assertIn("nao-existe", str(ctx.exception))


# --------------------------------------------------------------------------- #
# 11. iter_places x load_places
# --------------------------------------------------------------------------- #

class IterVsLoadTests(DatasetTempCase):
    def test_iter_mantem_duplicatas_load_deduplica_e_preenche(self):
        self._index("index.json", [
            _place_index("0xd:0x1", "Igual"),
            _place_index("0xd:0x1", "Igual", telefone="(11) 1111-1111"),
        ])
        self.assertEqual(len(list(iter_places(self.dir))), 2)
        places = load_places(self.dir)
        self.assertEqual(len(places), 1)
        self.assertEqual(places[0].telefone, "(11) 1111-1111")


# --------------------------------------------------------------------------- #
# 12. ordem determinística dos arquivos
# --------------------------------------------------------------------------- #

class OrdemArquivosTests(DatasetTempCase):
    def test_ordem_deterministica(self):
        for nome, cidade in (
            ("c_cidade", "C"),
            ("a_cidade", "A"),
            ("b_cidade", "B"),
        ):
            self._index(
                f"{nome}/index.json",
                [_place_index(f"0x{nome}:0x1", f"Lugar {cidade}")],
                cidade=cidade,
                engine="endpoint",
            )
        scan = scan_dataset(self.dir)
        self.assertEqual(
            [p.parent.name for p in scan.arquivos],
            ["a_cidade", "b_cidade", "c_cidade"],
        )
        self.assertEqual(
            [p.nome for p in scan.places], ["Lugar A", "Lugar B", "Lugar C"]
        )


if __name__ == "__main__":
    unittest.main()
