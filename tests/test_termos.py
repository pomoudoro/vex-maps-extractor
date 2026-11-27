"""Testes do fan-out de termos de busca (multi-termo) do motor v2."""

from __future__ import annotations

import json
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from maps_v2 import consolidate as c
from maps_v2 import parse as p
from maps_v2 import runner as r
from maps_v2.collector import CityResult
from maps_v2.store import Store
from maps_v2.writer import save_city


def _municipio(ibge_id: int, nome: str, uf: str) -> dict:
    return {
        "id": ibge_id,
        "nome": nome,
        "microrregiao": {"mesorregiao": {"UF": {"sigla": uf}}},
    }


# `municipios*.json` sao gerados por scripts/setup_dados.py e ficam fora do Git;
# no CI eles nao existem. Os testes usam um catalogo minimo e geo vazio.
MUNICIPIOS_MIN = [
    _municipio(3509502, "Campinas", "SP"),
    _municipio(3548500, "Santos", "SP"),
    _municipio(3550308, "São Paulo", "SP"),
    _municipio(3304557, "Rio de Janeiro", "RJ"),
]

_load_json_real = r.v1.load_json
_patchers: list = []


def _load_json_teste(path):
    if Path(path).name == "municipios.json":
        return [dict(m) for m in MUNICIPIOS_MIN]
    return _load_json_real(path)


def setUpModule():
    _patchers.extend([
        patch.object(r.v1, "load_json", _load_json_teste),
        patch.object(r.geo_mod, "load_geo", lambda *a, **k: {"municipios": {}}),
    ])
    for patcher in _patchers:
        patcher.start()


def tearDownModule():
    while _patchers:
        _patchers.pop().stop()


def _jsonl(path: Path) -> list[dict]:
    return [
        json.loads(linha)
        for linha in path.read_text(encoding="utf-8").splitlines()
        if linha.strip()
    ]


def _index(out_dir: Path, pasta: str, termo: str, lugares: list[dict]) -> None:
    pasta_dir = out_dir / pasta
    pasta_dir.mkdir()
    data = {
        "estado": "SP",
        "cidade": "São Paulo",
        "termo": termo,
        "lugares": lugares,
    }
    (pasta_dir / "index.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8"
    )


def _place(pid: str) -> dict:
    return {
        "ordem": 1,
        "nome": "Pizzaria Teste",
        "place_id": pid,
        "categoria": "Pizzaria",
        "coordenadas": {"lat": -23.55, "lng": -46.63},
    }


def _result(termo: str) -> CityResult:
    return CityResult(
        cidade={"id": 3550308, "nome": "São Paulo"},
        places=[{"place_id": "a", "nome": "Pizzaria A", "ordem": 1}],
        pages=[],
        saturado=False,
        stop_reason="ultima_pagina_curta",
        errors=[],
        elapsed_s=1.0,
        requests=1,
        bytes=10,
        query=f"{termo} em São Paulo, SP, Brasil",
        finished_at="2026-11-25T10:00:00-03:00",
        termo=termo,
        uf="SP",
    )


class NormalizarTermosTests(unittest.TestCase):
    def test_normaliza_deduplica_e_preserva_primeira_grafia(self):
        self.assertEqual(
            r._normalizar_termos(" pizzaria ,Hamburgueria, pizzaria ,, "),
            ["pizzaria", "Hamburgueria"],
        )

    def test_parse_args_expoe_termos_e_termo_corrente(self):
        args = r.parse_args(["--termo", "pizzaria, Hamburgueria"])
        self.assertEqual(args.termos, ["pizzaria", "Hamburgueria"])
        self.assertEqual(args.termo, "pizzaria")

    def test_aceita_oito_termos(self):
        termos = [f"termo{i}" for i in range(8)]
        self.assertEqual(r._normalizar_termos(",".join(termos)), termos)

    def test_nove_termos_aborta(self):
        with self.assertRaises(SystemExit):
            r._normalizar_termos(",".join(f"termo{i}" for i in range(9)))

    def test_termo_longo_aborta(self):
        with self.assertRaises(SystemExit):
            r._normalizar_termos("a" * 101)

    def test_somente_virgulas_aborta(self):
        with self.assertRaises(SystemExit):
            r._normalizar_termos(" , ,, ")

    def test_tiling_com_multi_termo_aborta(self):
        with self.assertRaises(SystemExit) as ctx:
            r.parse_args(["--tiling", "--termo", "pizzaria,hamburgueria"])
        self.assertIn("tiling", str(ctx.exception))

    def test_deduplica_termos_com_mesmo_slug(self):
        self.assertEqual(r._normalizar_termos("café,cafe"), ["café"])
        self.assertEqual(r._normalizar_termos("a b,a-b"), ["a b"])


class OutDirEPathsTests(unittest.TestCase):
    def test_default_single_inalterado(self):
        args = r.parse_args(["--termo", "pizzaria"])
        self.assertEqual(r._out_dir_padrao(args).name, "batch-SP-pizzaria-v2")

    def test_default_multi_usa_mais_entre_slugs(self):
        args = r.parse_args(["--termo", "pizzaria,hamburgueria", "--uf", "SP,RJ"])
        self.assertEqual(
            r._out_dir_padrao(args).name, "batch-SP+RJ-pizzaria+hamburgueria-v2"
        )

    def test_checkpoint_por_termo(self):
        args = r.parse_args(["--termo", "pizzaria,hamburgueria"])
        args.termo_sufixo = "hamburgueria"
        db, js = r._progresso_paths(args, Path("out/x"))
        self.assertEqual(db.name, "_progresso-hamburgueria.db")
        self.assertEqual(js.name, "_progresso-hamburgueria.json")
        del args.termo_sufixo
        db, js = r._progresso_paths(args, Path("out/x"))
        self.assertEqual(db.name, "_progresso.db")
        self.assertEqual(js.name, "_progresso.json")


class SlugCidadeTests(unittest.TestCase):
    def test_sufixo_multi_uf(self):
        self.assertEqual(
            p.slug_cidade("São Paulo", "SP", True, "Pizzaria"), "sp-sao-paulo-pizzaria"
        )

    def test_sem_sufixo_inalterado(self):
        self.assertEqual(p.slug_cidade("São Paulo", "SP", True), "sp-sao-paulo")
        self.assertEqual(p.slug_cidade("São Paulo", "SP"), "sao-paulo")

    def test_uf_unica_sem_prefixo(self):
        self.assertEqual(
            p.slug_cidade("São Paulo", "SP", False, "Pizzaria"), "sao-paulo-pizzaria"
        )


class SaveCitySufixoTests(unittest.TestCase):
    def test_pasta_sufixada_e_index_com_termo(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            meta = save_city(
                out_dir, _result("pizzaria"), prefixar_uf=True, sufixo="pizzaria"
            )
            index = json.loads(
                (out_dir / "sp-sao-paulo-pizzaria" / "index.json").read_text(
                    encoding="utf-8"
                )
            )

        self.assertEqual(meta["pasta"], "sp-sao-paulo-pizzaria")
        self.assertEqual(index["termo"], "pizzaria")
        self.assertEqual(index["cidade"], "São Paulo")


class ConsolidarMultiTermoTests(unittest.TestCase):
    def test_dedupe_entre_termos_e_resumo_com_termos(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-sao-paulo-pizzaria", "pizzaria", [_place("a")])
            _index(out_dir, "sp-sao-paulo-hamburgueria", "hamburgueria", [_place("a")])

            resumo = c.consolidar(
                out_dir,
                "SP",
                "pizzaria+hamburgueria",
                ufs=["SP"],
                termos=["pizzaria", "hamburgueria"],
            )
            unicos = _jsonl(out_dir / "_lugares_unicos.jsonl")
            ocorrencias = _jsonl(out_dir / "_lugares.jsonl")
            salvo = json.loads(
                (out_dir / "_resumo.json").read_text(encoding="utf-8")
            )

        self.assertEqual(resumo["linhas"], 2)
        self.assertEqual(resumo["unicos"], 1)
        self.assertEqual(len(unicos), 1)
        self.assertEqual(
            {row["termo"] for row in ocorrencias}, {"pizzaria", "hamburgueria"}
        )
        self.assertIn(unicos[0]["termo"], {"pizzaria", "hamburgueria"})
        self.assertEqual(salvo["termo"], "pizzaria+hamburgueria")
        self.assertEqual(salvo["termos"], ["pizzaria", "hamburgueria"])

    def test_termos_filtra_pastas_de_outro_termo(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-sao-paulo-pizzaria", "pizzaria", [_place("a")])
            _index(out_dir, "sp-sao-paulo-padaria", "padaria", [_place("b")])

            resumo = c.consolidar(
                out_dir,
                "SP",
                "pizzaria+hamburgueria",
                ufs=["SP"],
                termos=["pizzaria", "hamburgueria"],
            )

        self.assertEqual(resumo["linhas"], 1)
        self.assertEqual(resumo["unicos"], 1)

    def test_rotulo_com_mais_sem_termos_deriva_lista(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-sao-paulo-pizzaria", "pizzaria", [_place("a")])
            _index(out_dir, "sp-sao-paulo-hamburgueria", "hamburgueria", [_place("a")])

            resumo = c.consolidar(out_dir, "SP", "pizzaria+hamburgueria", ufs=["SP"])

        self.assertEqual(resumo["termos"], ["pizzaria", "hamburgueria"])
        self.assertEqual(resumo["linhas"], 2)
        self.assertEqual(resumo["unicos"], 1)

    def test_termo_real_com_mais_nao_deriva(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-sao-paulo-cpp", "C++", [_place("a")])

            resumo = c.consolidar(out_dir, "SP", "C++")
            salvo = json.loads(
                (out_dir / "_resumo.json").read_text(encoding="utf-8")
            )

        self.assertEqual(resumo["linhas"], 1)
        self.assertEqual(resumo["unicos"], 1)
        self.assertEqual(resumo["termos"], ["C++"])
        self.assertEqual(salvo["termos"], ["C++"])

    def test_termo_real_pizza_mais_sushi_nao_deriva(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            _index(out_dir, "sp-sao-paulo-pizza-sushi", "pizza+sushi", [_place("a")])

            resumo = c.consolidar(out_dir, "SP", "pizza+sushi")

        self.assertEqual(resumo["linhas"], 1)
        self.assertEqual(resumo["unicos"], 1)
        self.assertEqual(resumo["termos"], ["pizza+sushi"])


class OrquestracaoTests(unittest.TestCase):
    def _executar(self, argv, extra_patches=None, codigos=None):
        chamadas: list[tuple[str, str | None]] = []
        resumos: list[tuple[str, list[str], Path]] = []
        exportados: list[tuple[Path, str | None]] = []

        def fake_run(args):
            chamadas.append((args.termo, getattr(args, "termo_sufixo", None)))
            return (codigos or {}).get(args.termo, 0)

        def fake_resumo(args, geo):
            resumos.append((args.termo, list(args.termos), Path(args.out)))
            return {"cidades": 2, "unicos": 1, "pizzarias": 1, "saturadas": 0}

        def fake_export(out_dir, args=None):
            exportados.append((Path(out_dir), getattr(args, "termo_sufixo", None)))

        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            for patcher in (
                patch.object(r, "_run_single", fake_run),
                patch.object(r, "_run_multi", fake_run),
                patch.object(r, "_resumo_final", fake_resumo),
                patch.object(r, "_export_final", fake_export),
                patch.object(r.geo_mod, "load_geo", lambda *a, **k: {"municipios": {}}),
            ):
                stack.enter_context(patcher)
            for patcher in extra_patches or []:
                stack.enter_context(patcher)
            codigo = r.main([*argv, "--out", tmp])
            out_dir = Path(tmp)

        return codigo, out_dir, chamadas, resumos, exportados

    def test_dois_termos_duas_passadas_uma_consolidacao(self):
        codigo, out_dir, chamadas, resumos, exportados = self._executar(
            ["--termo", "pizzaria,hamburgueria"]
        )

        self.assertEqual(codigo, 0)
        self.assertEqual([c[0] for c in chamadas], ["pizzaria", "hamburgueria"])
        self.assertEqual([c[1] for c in chamadas], ["pizzaria", "hamburgueria"])
        self.assertEqual(len(resumos), 1)
        self.assertEqual(resumos[0][0], "pizzaria+hamburgueria")
        self.assertEqual(resumos[0][1], ["pizzaria", "hamburgueria"])
        self.assertEqual(resumos[0][2], out_dir)
        self.assertEqual([e[1] for e in exportados], ["pizzaria", "hamburgueria"])

    def test_termo_unico_mantem_caminho_single(self):
        codigo, _, chamadas, _, _ = self._executar(
            ["--termo", "pizzaria"],
            extra_patches=[
                patch.object(
                    r, "_run_termos", side_effect=AssertionError("nao deveria fan-out")
                )
            ],
        )

        self.assertEqual(codigo, 0)
        self.assertEqual(len(chamadas), 1)
        self.assertEqual(chamadas[0][0], "pizzaria")
        self.assertIsNone(chamadas[0][1])

    def test_consolidar_exporta_cada_termo_e_consolida_uma_vez(self):
        codigo, _, chamadas, resumos, exportados = self._executar(
            ["--termo", "pizzaria,hamburgueria", "--consolidar"]
        )

        self.assertEqual(codigo, 0)
        self.assertEqual(chamadas, [])
        self.assertEqual([e[1] for e in exportados], ["pizzaria", "hamburgueria"])
        self.assertEqual(len(resumos), 1)
        self.assertEqual(resumos[0][0], "pizzaria+hamburgueria")

    def test_termo_sem_pendencias_nao_abre_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = r.parse_args(
                [
                    "--uf", "SP",
                    "--termo", "pizzaria,hamburgueria",
                    "--limite", "1",
                    "--out", tmp,
                ]
            )
            args.termo = "pizzaria"
            args.termo_sufixo = "pizzaria"
            args.pular_sem_pendentes = True
            _, out_dir, store, _ = r._preparar(args)
            store.conn.execute("UPDATE cidades SET status='ok'")
            store.conn.commit()
            store.close()

            with patch.object(
                r, "Worker", side_effect=AssertionError("nao deveria abrir Chrome")
            ):
                codigo = r._run_single(args)

        self.assertEqual(codigo, 0)
        self.assertEqual(out_dir, Path(tmp))

    def test_aborta_fan_out_em_42(self):
        codigo, _, chamadas, resumos, exportados = self._executar(
            ["--termo", "pizzaria,hamburgueria"], codigos={"pizzaria": 42}
        )

        self.assertEqual(codigo, 42)
        self.assertEqual([c[0] for c in chamadas], ["pizzaria"])
        self.assertEqual(len(resumos), 1)
        self.assertEqual(resumos[0][0], "pizzaria+hamburgueria")
        self.assertEqual([e[1] for e in exportados], ["pizzaria"])

    def test_aborta_fan_out_em_130(self):
        codigo, _, chamadas, resumos, _ = self._executar(
            ["--termo", "pizzaria,hamburgueria"], codigos={"pizzaria": 130}
        )

        self.assertEqual(codigo, 130)
        self.assertEqual([c[0] for c in chamadas], ["pizzaria"])
        self.assertEqual(len(resumos), 1)

    def test_workers_dois_usa_multi_em_cada_termo(self):
        multi: list[str] = []
        single: list[str] = []

        def fake_multi(args):
            multi.append(args.termo)
            return 0

        def fake_single(args):
            single.append(args.termo)
            return 0

        codigo, _, _, _, _ = self._executar(
            ["--termo", "pizzaria,hamburgueria", "--workers", "2"],
            extra_patches=[
                patch.object(r, "_run_multi", fake_multi),
                patch.object(r, "_run_single", fake_single),
            ],
        )

        self.assertEqual(codigo, 0)
        self.assertEqual(multi, ["pizzaria", "hamburgueria"])
        self.assertEqual(single, [])

    def test_consolidar_nao_cria_checkpoint_de_termo(self):
        with tempfile.TemporaryDirectory() as tmp:
            codigo = r.main(
                [
                    "--uf", "SP",
                    "--termo", "pizzaria,hamburgueria",
                    "--consolidar",
                    "--out", tmp,
                ]
            )

            self.assertEqual(codigo, 0)
            self.assertEqual(list(Path(tmp).glob("_progresso*.db")), [])
            self.assertEqual(list(Path(tmp).glob("_progresso*.json")), [])


class PrepararMultiTermoTests(unittest.TestCase):
    def test_limite_e_por_termo(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = r.parse_args(
                [
                    "--uf", "SP",
                    "--termo", "pizzaria,hamburgueria",
                    "--limite", "1",
                    "--out", tmp,
                ]
            )
            for termo in args.termos:
                args.termo = termo
                args.termo_sufixo = p.slug(termo)
                cidades, _, store, _ = r._preparar(args)
                try:
                    self.assertEqual(len(cidades), 1)
                    total = store.conn.execute(
                        "SELECT COUNT(*) FROM cidades"
                    ).fetchone()[0]
                    self.assertEqual(total, 1)
                finally:
                    store.close()

            self.assertTrue((Path(tmp) / "_progresso-pizzaria.db").exists())
            self.assertTrue((Path(tmp) / "_progresso-hamburgueria.db").exists())

    def test_refazer_multi_termo_reseta_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = r.parse_args(
                [
                    "--uf", "SP",
                    "--termo", "pizzaria,hamburgueria",
                    "--limite", "1",
                    "--out", tmp,
                ]
            )
            args.termo = "pizzaria"
            args.termo_sufixo = "pizzaria"
            _, _, store, _ = r._preparar(args)
            store.conn.execute("UPDATE cidades SET status='ok'")
            store.conn.commit()
            store.close()

            args.refazer = True
            _, _, store, _ = r._preparar(args)
            try:
                self.assertEqual(
                    store.conn.execute(
                        "SELECT COUNT(*) FROM cidades WHERE status='ok'"
                    ).fetchone()[0],
                    0,
                )
                self.assertEqual(store.pending_count(), 1)
            finally:
                store.close()


class TemPendentesTests(unittest.TestCase):
    def test_store_vazio_nao_pula(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "_progresso.db")
            try:
                self.assertTrue(store.tem_pendentes())
            finally:
                store.close()

    def test_seedado_pendente_e_depois_finalizado(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "_progresso.db")
            try:
                store.seed([{"id": 1, "nome": "A"}])
                self.assertTrue(store.tem_pendentes())
                row = store.claim("w1")
                store.finish(row["id"], "w1", "ok")
                self.assertFalse(store.tem_pendentes())
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
