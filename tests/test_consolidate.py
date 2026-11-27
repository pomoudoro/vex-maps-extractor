"""Testes do diff v1 x v2 da consolidacao."""

from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

from maps_v2 import consolidate as c


class TelefoneTests(unittest.TestCase):
    def test_ddi_55_ignorado(self):
        self.assertTrue(c._igual("telefone", "(19) 3642-1234", "+55 (19) 3642-1234"))
        self.assertTrue(c._igual("telefone", "(17) 99723-5928", "+55 17 99723-5928"))

    def test_numero_diferente(self):
        self.assertFalse(c._igual("telefone", "(19) 3642-1234", "+55 (19) 3642-9999"))


class ContratoConsolidadoTests(unittest.TestCase):
    def test_lugares_unicos_jsonl_tem_exatamente_os_campos(self):
        foto = "https://lh3.googleusercontent.com/foto.jpg"
        url_detalhe = (
            "https://www.google.com/maps/search/?api=1&query=Pizzaria+Teste"
            "&query_place_id=0x1:0x2&hl=pt-BR&gl=br"
        )
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            cidade_dir = out_dir / "sp-campinas"
            cidade_dir.mkdir()
            (cidade_dir / "index.json").write_text(
                json.dumps({
                    "cidade": "Campinas",
                    "estado": "SP",
                    "termo": "pizzaria",
                    "lugares": [{
                        "ordem": 1,
                        "nome": "Pizzaria Teste",
                        "place_id": "0x1:0x2",
                        "coordenadas": {"lat": -22.9, "lng": -47.06},
                        "categoria": "Pizzaria",
                        "categorias": ["Pizzaria", "Italiana"],
                        "foto": foto,
                        "url_detalhe": url_detalhe,
                    }],
                }, ensure_ascii=False),
                encoding="utf-8",
            )

            c.consolidar(out_dir, "SP", "pizzaria")

            linhas = (out_dir / "_lugares_unicos.jsonl").read_text(
                encoding="utf-8"
            ).splitlines()
            rows = [json.loads(linha) for linha in linhas if linha.strip()]

        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(set(row), set(c.CAMPOS))
        self.assertEqual(row["foto"], foto)
        self.assertEqual(row["url_detalhe"], url_detalhe)
        self.assertEqual(row["categorias"], "Pizzaria|Italiana")


def _index(out_dir: Path, pasta: str, cidade: str, estado: str | None, lugares: list[dict]) -> None:
    cidade_dir = out_dir / pasta
    cidade_dir.mkdir()
    data = {"cidade": cidade, "termo": "pizzaria", "lugares": lugares}
    if estado is not None:
        data["estado"] = estado
    (cidade_dir / "index.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8"
    )


def _place(pid: str, nome: str, uf_endereco: str, **extra) -> dict:
    place = {
        "ordem": 1,
        "nome": nome,
        "place_id": pid,
        "categoria": "Pizzaria",
        "uf_endereco": uf_endereco,
        "coordenadas": {"lat": -22.9, "lng": -43.2},
    }
    place.update(extra)
    return place


def _jsonl(path: Path) -> list[dict]:
    return [
        json.loads(linha)
        for linha in path.read_text(encoding="utf-8").splitlines()
        if linha.strip()
    ]


GEO = {
    "municipios": {
        "3550308": {"uf": "SP", "nome": "Campinas", "lat": -22.9, "lng": -47.06},
        "3303302": {"uf": "RJ", "nome": "Niterói", "lat": -22.883, "lng": -43.103},
    }
}


class MultiUfTests(unittest.TestCase):
    def test_consolida_sp_e_rj_com_uf_por_pasta(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-campinas", "Campinas", "SP", [
                _place("a", "Pizzaria A", "SP"),
                _place("b", "Pizzaria Mineira", "MG"),
                _place("c", "Pizzaria Carioca", "RJ"),
            ])
            _index(out_dir, "rj-niteroi", "Niterói", "RJ", [
                _place("d", "Pizzaria B", "RJ"),
            ])

            resumo = c.consolidar(
                out_dir, "SP+RJ", "pizzaria", ufs=["SP", "RJ"]
            )
            linhas = [
                json.loads(linha)
                for linha in (out_dir / "_lugares_unicos.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if linha.strip()
            ]

        self.assertEqual(resumo["uf"], "SP+RJ")
        self.assertEqual(resumo["ufs"], ["SP", "RJ"])
        self.assertEqual(resumo["cidades"], 2)
        self.assertEqual(resumo["linhas"], 4)
        self.assertEqual(resumo["unicos"], 4)
        self.assertEqual({row["uf"] for row in linhas}, {"SP", "RJ"})
        # MG esta fora do conjunto; RJ dentro, mesmo vindo da pasta de SP
        self.assertEqual(resumo["fora_uf"], 1)
        self.assertEqual(resumo["pizzarias"], 3)

    def test_homonimos_de_ufs_diferentes_nao_se_sobrescrevem(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "pi-bom-jesus", "Bom Jesus", "PI", [
                _place("pi1", "Pizzaria Bom Jesus", "PI"),
            ])
            _index(out_dir, "rs-bom-jesus", "Bom Jesus", "RS", [
                _place("rs1", "Pizzaria Bom Jesus", "RS"),
            ])

            resumo = c.consolidar(out_dir, "PI+RS", "pizzaria", ufs=["PI", "RS"])
            linhas = [
                json.loads(linha)
                for linha in (out_dir / "_lugares_unicos.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if linha.strip()
            ]

        self.assertEqual(resumo["cidades"], 2)
        self.assertEqual(resumo["linhas"], 2)
        # mesmo nome nas duas cidades: as linhas nao podem se sobrescrever
        self.assertEqual(
            sorted((row["uf"], row["pasta"], row["nome"]) for row in linhas),
            [
                ("PI", "pi-bom-jesus", "Pizzaria Bom Jesus"),
                ("RS", "rs-bom-jesus", "Pizzaria Bom Jesus"),
            ],
        )

    def test_pasta_sem_estado_e_pulada_em_multi_uf(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sem-uf", "Campinas", None, [
                _place("a", "Pizzaria A", "SP"),
            ])
            _index(out_dir, "rj-niteroi", "Niterói", "RJ", [
                _place("b", "Pizzaria B", "RJ"),
            ])

            resumo = c.consolidar(out_dir, "SP+RJ", "pizzaria", ufs=["SP", "RJ"])

        self.assertEqual(resumo["cidades"], 1)
        self.assertEqual(resumo["linhas"], 1)
        self.assertEqual(resumo["ufs"], ["SP", "RJ"])

    def test_pasta_sem_estado_usa_uf_unica(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-campinas", "Campinas", None, [
                _place("a", "Pizzaria A", "SP"),
            ])

            resumo = c.consolidar(out_dir, "SP", "pizzaria")
            linhas = [
                json.loads(linha)
                for linha in (out_dir / "_lugares_unicos.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if linha.strip()
            ]

        self.assertEqual(resumo["ufs"], ["SP"])
        self.assertEqual([row["uf"] for row in linhas], ["SP"])


class RotuloUfsTests(unittest.TestCase):
    def test_rotulo_sp_mais_rj_sem_ufs(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-campinas", "Campinas", "SP", [
                _place("a", "Pizzaria A", "SP"),
            ])
            _index(out_dir, "rj-niteroi", "Niterói", "RJ", [
                _place("b", "Pizzaria B", "RJ"),
            ])

            resumo = c.consolidar(out_dir, "SP+RJ")
            linhas = _jsonl(out_dir / "_lugares_unicos.jsonl")

        self.assertEqual(resumo["uf"], "SP+RJ")
        self.assertEqual(resumo["ufs"], ["SP", "RJ"])
        self.assertEqual({row["uf"] for row in linhas}, {"SP", "RJ"})

    def test_rotulo_br_usa_ufs_do_resumo_anterior(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-campinas", "Campinas", "SP", [
                _place("a", "Pizzaria A", "SP"),
            ])
            _index(out_dir, "rj-niteroi", "Niterói", "RJ", [
                _place("b", "Pizzaria B", "RJ"),
            ])
            (out_dir / "_resumo.json").write_text(
                json.dumps({"ufs": ["SP", "RJ"]}), encoding="utf-8"
            )

            resumo = c.consolidar(out_dir, "BR")

        self.assertEqual(resumo["ufs"], ["SP", "RJ"])
        self.assertEqual(resumo["cidades"], 2)

    def test_rotulo_br_sem_resumo_falha(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit):
                c.consolidar(Path(tmp), "BR")


class RestricaoUfTests(unittest.TestCase):
    def test_ufs_limita_pastas_e_cidades(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-campinas", "Campinas", "SP", [
                _place("a", "Pizzaria A", "SP"),
            ])
            _index(out_dir, "rj-niteroi", "Niterói", "RJ", [
                _place("b", "Pizzaria B", "RJ"),
            ])

            so_sp = c.consolidar(out_dir, "SP", "pizzaria")
            linhas_sp = _jsonl(out_dir / "_lugares_unicos.jsonl")
            ambas = c.consolidar(out_dir, "SP+RJ", "pizzaria")

        self.assertEqual(so_sp["ufs"], ["SP"])
        self.assertEqual(so_sp["cidades"], 1)
        self.assertEqual(so_sp["fora_uf"], 0)
        self.assertEqual({row["uf"] for row in linhas_sp}, {"SP"})
        self.assertEqual(ambas["ufs"], ["SP", "RJ"])
        self.assertEqual(ambas["cidades"], 2)


class MunicipioEnderecoTests(unittest.TestCase):
    def test_cidade_endereco_resolvida_pela_uf_do_endereco(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-campinas", "Campinas", "SP", [
                _place(
                    "a", "Pizzaria A", "RJ",
                    cidade_endereco="Niterói",
                    coordenadas={"lat": -22.9, "lng": -47.06},
                ),
            ])

            c.consolidar(out_dir, "SP", "pizzaria", geo=GEO)
            row = _jsonl(out_dir / "_lugares_unicos.jsonl")[0]

        self.assertEqual(row["uf"], "SP")
        self.assertEqual(row["cidade_principal"], "Niterói")

    def test_dedupe_mantem_endereco_fora_da_cidade_da_busca(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-campinas", "Campinas", "SP", [
                _place(
                    "a", "Pizzaria A", "RJ",
                    cidade_endereco="Niterói",
                    coordenadas={"lat": -22.9, "lng": -47.06},
                ),
            ])
            _index(out_dir, "rj-niteroi", "Niterói", "RJ", [
                _place(
                    "a", "Pizzaria A", "RJ",
                    cidade_endereco="Niterói",
                    coordenadas={"lat": -22.883, "lng": -43.103},
                ),
            ])

            resumo = c.consolidar(out_dir, "SP+RJ", "pizzaria", geo=GEO)
            linhas = _jsonl(out_dir / "_lugares_unicos.jsonl")

        self.assertEqual(resumo["linhas"], 2)
        self.assertEqual(len(linhas), 1)
        self.assertEqual(linhas[0]["cidade_principal"], "Niterói")


class IdentidadeDedupeTests(unittest.TestCase):
    def test_orfaos_com_acento_e_caixa_viram_um_unico(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-campinas", "Campinas", "SP", [
                _place("", "Café São João", "SP", endereco="Rua das Flores, 10"),
                _place("", "cafe sao joao", "SP", endereco="RUA DAS FLORES, 10"),
            ])

            resumo = c.consolidar(out_dir, "SP", "pizzaria")
            linhas = _jsonl(out_dir / "_lugares_unicos.jsonl")

        self.assertEqual(resumo["linhas"], 2)
        self.assertEqual(resumo["unicos"], 1)
        self.assertEqual(len(linhas), 1)

    def test_orfaos_sem_nome_endereco_nao_colapsam(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-campinas", "Campinas", "SP", [
                _place("", "", "SP"),
                _place("", "", "SP"),
            ])

            resumo = c.consolidar(out_dir, "SP", "pizzaria")
            linhas = _jsonl(out_dir / "_lugares_unicos.jsonl")

        self.assertEqual(resumo["linhas"], 2)
        self.assertEqual(resumo["unicos"], 2)
        self.assertEqual(len(linhas), 2)


class DiffParcialTests(unittest.TestCase):
    def _diff(self, unicos, v1, buscadas, buscas_v1):
        with tempfile.TemporaryDirectory() as tmp:
            res = c._diff_v1_v2(unicos, v1, Path(tmp), buscadas, buscas_v1)
            with (Path(tmp) / "_diff-v1-v2.csv").open(encoding="utf-8-sig") as fh:
                return res, list(csv.DictReader(fh))

    def test_cidade_nao_buscada_nao_vira_removido(self):
        # v2 buscou so Santos e achou 1 place com endereco em Cubatao
        unicos = [{"place_id": "a", "nome": "A", "cidade": "Santos", "cidade_principal": "Cubatão"}]
        v1 = {
            "a": {"place_id": "a", "nome": "A", "cidade": "Cubatão"},
            "b": {"place_id": "b", "nome": "B", "cidade": "Cubatão"},
        }
        buscas_v1 = {"a": {"santos", "cubatao"}, "b": {"cubatao"}}
        res, linhas = self._diff(unicos, v1, {"santos"}, buscas_v1)
        self.assertEqual(res["por_status"], {"mantido": 1})
        self.assertEqual([x["place_id"] for x in linhas], ["a"])

    def test_removido_real_na_cidade_buscada(self):
        v1 = {"x": {"place_id": "x", "nome": "X", "cidade": "Santos"}}
        res, _ = self._diff([], v1, {"santos"}, {"x": {"santos"}})
        self.assertEqual(res["por_status"], {"removido": 1})


if __name__ == "__main__":
    unittest.main()


def _index_termo(out_dir: Path, pasta: str, termo: str, lugares: list[dict]) -> None:
    cidade_dir = out_dir / pasta
    cidade_dir.mkdir()
    data = {"cidade": "Campinas", "estado": "SP", "termo": termo, "lugares": lugares}
    (cidade_dir / "index.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8"
    )


class FiltroPorTermoTests(unittest.TestCase):
    def test_chaves_filtro(self):
        self.assertEqual(c.chaves_filtro("pizzaria"), ["pizza"])
        self.assertEqual(c.chaves_filtro("Pizza delivery"), ["pizza"])
        self.assertEqual(c.chaves_filtro("Farmácia"), ["farmacia"])
        self.assertEqual(c.chaves_filtro("clínica veterinária"), ["clinica", "veterinaria"])
        self.assertEqual(c.chaves_filtro("loja de roupas"), ["loja", "roupas"])
        self.assertEqual(c.chaves_filtro(""), [])

    def test_farmacia_grava_filtrados_e_nada_com_pizza(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index_termo(out_dir, "sp-campinas", "farmacia", [
                _place("a", "Drogaria Sao Paulo", "SP", categoria="Farmácia"),
                _place("b", "Farmacia Popular", "SP", categoria="Drogaria"),
                _place("c", "Perfumaria X", "SP", categoria="Perfumaria"),
                _place("d", "Farmacia Mineira", "MG", categoria="Farmácia"),
            ])
            resumo = c.consolidar(out_dir, "SP", "farmacia", geo=GEO)
            nomes = sorted(x.name for x in out_dir.iterdir())
            filtrados = _jsonl(out_dir / "_filtrados.jsonl")
            with (out_dir / "_filtrados.csv").open(encoding="utf-8-sig", newline="") as fh:
                csv_rows = list(csv.DictReader(fh))
            resumo_disco = json.loads((out_dir / "_resumo.json").read_text(encoding="utf-8"))

        self.assertFalse([n for n in nomes if "pizza" in n.lower()], nomes)
        self.assertEqual(sorted(x["place_id"] for x in filtrados), ["a", "b"])
        self.assertEqual(len(csv_rows), 2)
        self.assertEqual(resumo["filtrados"], 2)
        self.assertEqual(resumo["filtro"], ["farmacia"])
        self.assertEqual(resumo["fora_uf"], 1)
        self.assertNotIn("pizzarias", resumo)
        self.assertNotIn("pizza", json.dumps(resumo_disco).lower())

    def test_pizzaria_mantem_pizzarias_para_compatibilidade(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index_termo(out_dir, "sp-campinas", "pizzaria", [
                _place("a", "Pizzaria A", "SP"),
                _place("b", "Pizza Hut", "SP", categoria="Restaurante"),
                _place("c", "Bar do Ze", "SP", categoria="Bar"),
                _place("d", "Pizzaria Mineira", "MG"),
            ])
            resumo = c.consolidar(out_dir, "SP", "pizzaria", geo=GEO)
            pizzarias = _jsonl(out_dir / "_pizzarias.jsonl")
            filtrados = _jsonl(out_dir / "_filtrados.jsonl")
            self.assertTrue((out_dir / "_pizzarias.csv").exists())

        self.assertEqual(sorted(x["place_id"] for x in pizzarias), ["a", "b"])
        self.assertEqual(filtrados, pizzarias)
        self.assertEqual(resumo["pizzarias"], 2)
        self.assertEqual(resumo["filtrados"], 2)
        self.assertEqual(resumo["filtro"], ["pizza"])

    def test_multi_termo_filtra_cada_termo(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index_termo(out_dir, "sp-campinas", "pizzaria", [
                _place("a", "Pizzaria A", "SP"),
            ])
            _index_termo(out_dir, "sp-campinas-hamburgueria", "hamburgueria", [
                _place("b", "Burger B", "SP", categoria="Hamburgueria"),
                _place("c", "Padaria C", "SP", categoria="Padaria"),
            ])
            resumo = c.consolidar(
                out_dir, "SP", "pizzaria+hamburgueria", geo=GEO,
                termos=["pizzaria", "hamburgueria"],
            )
            filtrados = _jsonl(out_dir / "_filtrados.jsonl")
            pizzarias = _jsonl(out_dir / "_pizzarias.jsonl")

        self.assertEqual(sorted(x["place_id"] for x in filtrados), ["a", "b"])
        self.assertEqual([x["place_id"] for x in pizzarias], ["a"])
        self.assertEqual(resumo["filtro"], ["pizza", "hamburgueria"])
