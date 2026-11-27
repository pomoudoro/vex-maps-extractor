"""Testes da selecao multi-UF do runner v2 (sem rede/Chrome)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from maps_v2 import runner as r


def municipio(cidade_id: int, nome: str, uf: str) -> dict:
    return {
        "id": cidade_id,
        "nome": nome,
        "microrregiao": {"mesorregiao": {"UF": {"sigla": uf}}},
    }


class ParseUfTests(unittest.TestCase):
    def test_default_preserva_sp(self):
        args = r.parse_args([])
        self.assertEqual(args.ufs, ["SP"])
        self.assertEqual(args.uf, "SP")

    def test_lista_normaliza_caixa_e_espaco(self):
        args = r.parse_args(["--uf", "sp, rj"])
        self.assertEqual(args.ufs, ["SP", "RJ"])
        self.assertEqual(args.uf, "SP+RJ")

    def test_all_expande_as_27_ufs_na_ordem_do_arquivo(self):
        estados = json.loads(
            (Path(r.p.BASE_DIR) / "estados.json").read_text(encoding="utf-8")
        )
        esperadas = [estado["sigla"] for estado in estados]
        args = r.parse_args(["--uf", "all"])
        self.assertEqual(args.ufs, esperadas)
        self.assertEqual(len(args.ufs), 27)
        self.assertEqual(args.uf, "BR")

    def test_uf_invalida_lista_token_e_siglas(self):
        with self.assertRaises(SystemExit) as ctx:
            r.parse_args(["--uf", "XX"])
        msg = str(ctx.exception)
        self.assertIn("XX", msg)
        self.assertIn("SP", msg)
        self.assertIn("RJ", msg)

    def test_uf_repetida_e_deduplicada(self):
        args = r.parse_args(["--uf", "SP,SP"])
        self.assertEqual(args.ufs, ["SP"])
        self.assertEqual(args.uf, "SP")

    def test_all_aceita_maiusculo(self):
        args = r.parse_args(["--uf", "ALL"])
        self.assertEqual(len(args.ufs), 27)
        self.assertEqual(args.uf, "BR")

    def test_uf_por_nome_de_estado(self):
        args = r.parse_args(["--uf", "São Paulo"])
        self.assertEqual(args.ufs, ["SP"])

    def test_uf_vazia_aborta(self):
        with self.assertRaises(SystemExit):
            r.parse_args(["--uf", ""])

    def test_27_siglas_mais_repetida_vira_br(self):
        estados = json.loads(
            (Path(r.p.BASE_DIR) / "estados.json").read_text(encoding="utf-8")
        )
        siglas = [estado["sigla"] for estado in estados]
        args = r.parse_args(["--uf", ",".join(siglas + ["SP"])])
        self.assertEqual(len(args.ufs), 27)
        self.assertEqual(args.uf, "BR")

    def test_regiao_sul_expande_na_ordem_do_arquivo(self):
        self.assertEqual(r._normalizar_ufs("sul"), ["PR", "SC", "RS"])

    def test_regiao_nordeste_expande_9_ufs(self):
        ufs = r._normalizar_ufs("nordeste")
        self.assertEqual(len(ufs), 9)
        self.assertIn("BA", ufs)
        self.assertIn("MA", ufs)

    def test_regiao_centro_oeste_aceita_formatos(self):
        esperado = ["MS", "MT", "GO", "DF"]
        for token in ("centro-oeste", "Centro Oeste", "centrooeste", "CO", "co"):
            self.assertEqual(r._normalizar_ufs(token), esperado, token)

    def test_regiao_norte_e_sudeste_por_nome_ou_sigla(self):
        self.assertEqual(r._normalizar_ufs("norte"), r._normalizar_ufs("N"))
        self.assertEqual(len(r._normalizar_ufs("norte")), 7)
        self.assertEqual(r._normalizar_ufs("sudeste"), ["MG", "ES", "RJ", "SP"])
        self.assertEqual(r._normalizar_ufs("SE"), ["SE"])
        self.assertEqual(r._normalizar_ufs("sé"), ["SE"])

    def test_regiao_em_lista_deduplica(self):
        self.assertEqual(r._normalizar_ufs("sul,SC"), ["PR", "SC", "RS"])

    def test_all_e_regiao_continuam_validos(self):
        self.assertEqual(len(r._normalizar_ufs("all")), 27)
        self.assertEqual(r._normalizar_ufs("São Paulo"), ["SP"])

    def test_token_invalido_cita_token_e_regioes(self):
        with self.assertRaises(SystemExit) as ctx:
            r._normalizar_ufs("Atlantida")
        msg = str(ctx.exception)
        self.assertIn("Atlantida", msg)
        self.assertIn("regioes", msg)


class SelecionarTests(unittest.TestCase):
    def setUp(self):
        self.municipios = [
            municipio(3, "Rio de Janeiro", "RJ"),
            municipio(1, "Campinas", "SP"),
            municipio(2, "São Paulo", "SP"),
        ]

    def test_multi_uf_ordena_pela_ordem_pedida(self):
        cidades = r._selecionar(self.municipios, ["SP", "RJ"], None)
        self.assertEqual(
            [c["nome"] for c in cidades], ["Campinas", "São Paulo", "Rio de Janeiro"]
        )

    def test_single_uf_mantem_comportamento(self):
        cidades = r._selecionar(self.municipios, ["SP"], "campinas")
        self.assertEqual([c["nome"] for c in cidades], ["Campinas"])

    def test_cidade_repetida_entre_ufs_e_ambigua(self):
        municipios = self.municipios + [municipio(4, "Campinas", "RJ")]
        with self.assertRaises(SystemExit) as ctx:
            r._selecionar(municipios, ["SP", "RJ"], "Campinas")
        msg = str(ctx.exception)
        self.assertIn("Campinas (SP)", msg)
        self.assertIn("Campinas (RJ)", msg)

    def test_uf_sem_municipio_retorna_vazio(self):
        self.assertEqual(r._selecionar(self.municipios, ["AC"], None), [])

    def test_cidade_qualificada_por_uf_seleciona_so_a_da_uf(self):
        municipios = self.municipios + [municipio(4, "Campinas", "RJ")]
        cidades = r._selecionar(municipios, ["SP", "RJ"], "Campinas (SP)")
        self.assertEqual([c["id"] for c in cidades], [1])

    def test_cidade_qualificada_sem_espaco_antes_do_parenteses(self):
        municipios = self.municipios + [municipio(4, "Campinas", "RJ")]
        cidades = r._selecionar(municipios, ["SP", "RJ"], "Campinas(RJ)")
        self.assertEqual([c["id"] for c in cidades], [4])

    def test_cidade_qualificada_inexistente_aborta(self):
        with self.assertRaises(SystemExit) as ctx:
            r._selecionar(self.municipios, ["SP", "RJ"], "Campinas (RJ)")
        msg = str(ctx.exception)
        self.assertIn("nao encontrada", msg)
        self.assertIn("Campinas (RJ)", msg)


class SeedCidadeTests(unittest.TestCase):
    def test_seed_fora_das_selecionadas_usa_catalogo(self):
        todos = [municipio(3, "Rio de Janeiro", "RJ")]
        self.assertEqual(
            r._seed_cidade([], ["SP"], "Rio de Janeiro", todos=todos),
            ("Rio de Janeiro", "RJ"),
        )

    def test_seed_prefere_cidade_selecionada(self):
        cidades = [municipio(2, "São Paulo", "SP")]
        todos = cidades + [municipio(4, "São Paulo", "RJ")]
        self.assertEqual(
            r._seed_cidade(cidades, ["SP"], "São Paulo", todos=todos),
            ("São Paulo", "SP"),
        )

    def test_seed_desconhecida_cai_na_primeira_uf(self):
        self.assertEqual(
            r._seed_cidade([], ["SP"], "Cidade Fantasma"), ("Cidade Fantasma", "SP")
        )


class RotuloUfsTests(unittest.TestCase):
    def test_lista_vazia_aborta(self):
        with self.assertRaises(SystemExit):
            r._rotulo_ufs([])


if __name__ == "__main__":
    unittest.main()


class PadroesDoTermoTests(unittest.TestCase):
    def test_extras_padrao_de_pizzaria_mantem_pizza_em(self):
        args = r.parse_args([])
        self.assertIsNone(args.extras)
        self.assertEqual(
            r.formatos_extras(args.extras, "pizzaria"),
            ["pizza em {cidade}, {uf}", "{termo} {cidade}"],
        )

    def test_extras_padrao_de_outro_termo_deriva_do_termo(self):
        formatos = r.formatos_extras(None, "farmácia")
        self.assertEqual(formatos, ["{termo} {cidade}"])
        self.assertFalse(any("pizza" in f for f in formatos))

    def test_extras_vazio_desliga_e_explicito_vence(self):
        self.assertEqual(r.formatos_extras("", "pizzaria"), [])
        self.assertEqual(r.formatos_extras("a {cidade};;b", "farmacia"), ["a {cidade}", "b"])

    def test_v1_dir_padrao_deriva_de_uf_e_termo(self):
        self.assertEqual(r.parse_args([]).v1_dir.name, "batch-SP-pizzaria")
        args = r.parse_args(["--uf", "RJ", "--termo", "farmacia"])
        self.assertEqual(args.v1_dir.name, "batch-RJ-farmacia")
        args = r.parse_args(["--v1-dir", "x/y"])
        self.assertEqual(args.v1_dir, Path("x/y"))
