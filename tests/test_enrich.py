"""Testes do orquestrador de enriquecimento, sem nenhuma rede real.

As fixtures são sintéticas: um ``index.json`` em ``tempfile`` e um fetcher de
mentira que responde por URL e conta chamadas. O DNS é sempre mockado para
que a suíte não dependa de ``dnspython`` nem toque na rede.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from maps_v2.enrich import (  # noqa: E402
    ARQUIVO_CSV,
    ARQUIVO_JSONL,
    ARQUIVO_REJEITADAS,
    ARQUIVO_RESUMO,
    _avisar,
    _ler_linhas_existentes,
    enriquecer,
    main,
    site_key,
)
from maps_v2.fetch import FetchResult  # noqa: E402

CHAVES_LINHA = {
    "place_id",
    "site",
    "site_final",
    "site_status",
    "site_titulo",
    "emails",
    "email_principal",
    "email_status",
    "telefones",
    "whatsapp",
    "redes",
    "fontes",
    "coletado_em",
    "erro",
}

HEADER_CSV = (
    "place_id,nome,cidade,uf,site,site_final,site_status,emails,"
    "email_principal,email_status,telefones,whatsapp,instagram,facebook,"
    "linkedin,tiktok,youtube,twitter,coletado_em,erro"
)


# --------------------------------------------------------------------------- #
# FIXTURE: fetcher falso e construtores
# --------------------------------------------------------------------------- #

def _chave(url: str) -> str:
    """Chave tolerante a barra final para o dicionário do fetcher falso."""
    partes = urlsplit(url)
    host = (partes.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    caminho = partes.path.rstrip("/") or "/"
    return f"{partes.scheme}://{host}{caminho}"


class FakeFetcher:
    """Fetcher de mentira: responde por URL, conta chamadas e não usa rede."""

    def __init__(self, paginas=None, *, erros=None, bloqueados=None):
        self.paginas = {_chave(url): html for url, html in (paginas or {}).items()}
        self.erros = {_chave(url): erro for url, erro in (erros or {}).items()}
        self.bloqueados = {_chave(url) for url in (bloqueados or set())}
        self.chamadas: list[str] = []
        self.visitas: list[str] = []
        self._lock = threading.Lock()

    def get(self, url: str) -> FetchResult:
        with self._lock:
            self.chamadas.append(url)
        chave = _chave(url)
        if chave in self.erros:
            return FetchResult(
                url=url,
                final_url=url,
                status=None,
                texto=None,
                content_type=None,
                erro=self.erros[chave],
                robots_bloqueado=False,
                bytes_lidos=0,
            )
        html = self.paginas.get(chave)
        if html is None:
            return FetchResult(
                url=url,
                final_url=url,
                status=404,
                texto="<html>404</html>",
                content_type="text/html",
                erro="http_404",
                robots_bloqueado=False,
                bytes_lidos=13,
            )
        return FetchResult(
            url=url,
            final_url=url,
            status=200,
            texto=html,
            content_type="text/html",
            erro=None,
            robots_bloqueado=False,
            bytes_lidos=len(html.encode("utf-8")),
        )

    def pode_visitar(self, url: str) -> bool:
        with self._lock:
            self.visitas.append(url)
        return _chave(url) not in self.bloqueados


def _html(titulo: str = "Empresa", *, email: str | None = None, redes=()) -> str:
    """FIXTURE: HTML mínimo com título, mailto e links de redes."""
    partes = [f"<html><head><title>{titulo}</title></head><body>"]
    if email:
        partes.append(f'<a href="mailto:{email}">Contato</a>')
    for rede in redes:
        partes.append(f'<a href="{rede}">Rede</a>')
    partes.append("</body></html>")
    return "".join(partes)


def _place(place_id: str, nome: str, site: str | None = None) -> dict:
    """FIXTURE: lugar no formato ``lugares[]`` de um index.json."""
    return {
        "place_id": place_id,
        "nome": nome,
        "site": site,
        "endereco": f"Rua {nome}, 1 - Centro",
    }


# --------------------------------------------------------------------------- #
# Base com dataset temporário
# --------------------------------------------------------------------------- #

class EnrichTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        # Nenhum teste pode resolver DNS de verdade.
        patcher = mock.patch("maps_v2.enrich._status_email", return_value="publicado")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _dataset(self, lugares: list[dict]) -> None:
        (self.dir / "index.json").write_text(
            json.dumps(
                {
                    "cidade": "Campinas",
                    "estado": "SP",
                    "termo": "pizzaria",
                    "lugares": lugares,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def _rodar(self, fetcher: FakeFetcher, **kwargs) -> dict:
        kwargs.setdefault("workers", 1)
        kwargs.setdefault("progresso", lambda *_: None)
        return enriquecer(self.dir, fetcher=fetcher, **kwargs)

    def _jsonl(self) -> list[dict]:
        texto = (self.dir / ARQUIVO_JSONL).read_text(encoding="utf-8")
        return [json.loads(linha) for linha in texto.splitlines() if linha.strip()]

    def _sidecar(self, linhas: list[dict]) -> None:
        (self.dir / ARQUIVO_JSONL).write_text(
            "".join(json.dumps(linha, ensure_ascii=False) + "\n" for linha in linhas),
            encoding="utf-8",
        )


# --------------------------------------------------------------------------- #
# 1-2. Sidecar e extração
# --------------------------------------------------------------------------- #

class SidecarTests(EnrichTestCase):
    def test_dataset_com_site_sem_site_e_social(self):
        self._dataset(
            [
                _place("p1", "Com Site", "https://a.com.br"),
                _place("p2", "Sem Site"),
                _place("p3", "Social", "https://instagram.com/empresa"),
            ]
        )
        fake = FakeFetcher(
            {
                "https://a.com.br": _html(
                    email="contato@a.com.br",
                    redes=(
                        "https://www.instagram.com/a",
                        "https://www.facebook.com/a",
                    ),
                )
            }
        )
        self._rodar(fake)
        linhas = self._jsonl()
        self.assertEqual([linha["place_id"] for linha in linhas], ["p1", "p3"])
        self.assertEqual(fake.chamadas, ["https://a.com.br"])

        social = linhas[1]
        self.assertIsNone(social["site_status"])
        self.assertIsNone(social["email_principal"])
        self.assertEqual(social["redes"][0]["tipo"], "instagram")
        self.assertEqual(social["redes"][0]["url"], "https://instagram.com/empresa")

    def test_mailto_emails_principal_e_fontes(self):
        self._dataset([_place("p1", "Padaria", "https://padaria.com.br")])
        fake = FakeFetcher(
            {
                "https://padaria.com.br": _html(
                    titulo="Padaria Boa Massa",
                    email="contato@padaria.com.br",
                    redes=(
                        "https://www.instagram.com/padaria",
                        "https://www.facebook.com/padaria",
                    ),
                )
            }
        )
        self._rodar(fake)
        linha = self._jsonl()[0]
        self.assertEqual(linha["emails"], ["contato@padaria.com.br"])
        self.assertEqual(linha["email_principal"], "contato@padaria.com.br")
        self.assertEqual(linha["email_status"], "publicado")
        self.assertEqual(linha["site_titulo"], "Padaria Boa Massa")
        self.assertTrue(
            any(
                fonte["campo"] == "email" and fonte["metodo"] == "mailto"
                for fonte in linha["fontes"]
            )
        )


# --------------------------------------------------------------------------- #
# 3-5. Cache, refazer e somente-sem-email
# --------------------------------------------------------------------------- #

class CacheTests(EnrichTestCase):
    def _fake_com_email(self) -> FakeFetcher:
        return FakeFetcher(
            {
                "https://cache.com.br": _html(
                    email="contato@cache.com.br",
                    redes=(
                        "https://www.instagram.com/cache",
                        "https://www.facebook.com/cache",
                    ),
                )
            }
        )

    def test_segunda_execucao_nao_chama_fetcher(self):
        self._dataset([_place("p1", "Cache", "https://cache.com.br")])
        fake = self._fake_com_email()
        self._rodar(fake)
        primeira = len(fake.chamadas)
        self.assertGreater(primeira, 0)

        resumo = self._rodar(fake)
        self.assertEqual(len(fake.chamadas), primeira)
        self.assertEqual(resumo["sites_em_cache"], 1)

    def test_refazer_forca_nova_busca(self):
        self._dataset([_place("p1", "Cache", "https://cache.com.br")])
        fake = self._fake_com_email()
        self._rodar(fake)
        primeira = len(fake.chamadas)

        self._rodar(fake, refazer=True)
        self.assertGreater(len(fake.chamadas), primeira)

    def test_somente_sem_email_pula_quem_ja_tem(self):
        self._dataset([_place("p1", "Cache", "https://cache.com.br")])
        fake = self._fake_com_email()
        self._rodar(fake)
        primeira = len(fake.chamadas)

        resumo = self._rodar(fake, somente_sem_email=True)
        self.assertEqual(len(fake.chamadas), primeira)
        self.assertEqual(self._jsonl()[0]["email_principal"], "contato@cache.com.br")
        self.assertEqual(resumo["sites_em_cache"], 1)


# --------------------------------------------------------------------------- #
# 6-8. Limites, erros e redes sociais
# --------------------------------------------------------------------------- #

class LimitesTests(EnrichTestCase):
    def test_max_sites_respeitado(self):
        self._dataset(
            [
                _place("p1", "A", "https://a.com.br"),
                _place("p2", "B", "https://b.com.br"),
                _place("p3", "C", "https://c.com.br"),
            ]
        )
        paginas = {
            f"https://{host}.com.br": _html(
                email=f"contato@{host}.com.br",
                redes=(
                    f"https://www.instagram.com/{host}",
                    f"https://www.facebook.com/{host}",
                ),
            )
            for host in ("a", "b", "c")
        }
        fake = FakeFetcher(paginas)
        resumo = self._rodar(fake, max_sites=2)
        self.assertEqual(len(self._jsonl()), 2)
        self.assertEqual(resumo["sites_processados"], 2)
        self.assertEqual(resumo["lugares_com_site"], 3)
        self.assertEqual(len(fake.chamadas), 2)

    def test_erro_de_fetch_nao_estoura(self):
        self._dataset([_place("p1", "Fora", "https://fora.com.br")])
        fake = FakeFetcher(erros={"https://fora.com.br": "dns"})
        resumo = self._rodar(fake)
        linha = self._jsonl()[0]
        self.assertEqual(linha["erro"], "dns")
        self.assertIsNone(linha["site_status"])
        self.assertEqual(linha["emails"], [])
        self.assertEqual(resumo["sites_com_erro"], 1)

    def test_site_social_nao_e_buscado(self):
        self._dataset([_place("p1", "Insta", "https://instagram.com/empresa")])
        fake = FakeFetcher()
        self._rodar(fake)
        self.assertEqual(fake.chamadas, [])
        self.assertEqual(fake.visitas, [])
        linha = self._jsonl()[0]
        self.assertEqual(linha["redes"][0]["tipo"], "instagram")
        self.assertEqual(linha["redes"][0]["handle"], "empresa")
        self.assertIsNone(linha["site_status"])


class MergeSidecarTests(EnrichTestCase):
    """``max_sites`` limita a execução, não apaga o sidecar já coletado."""

    def test_max_sites_preserva_contatos_fora_do_recorte(self):
        self._dataset(
            [
                _place("p1", "A", "https://a.com.br"),
                _place("p2", "B", "https://b.com.br"),
                _place("p3", "C", "https://c.com.br"),
            ]
        )
        antigas = {
            f"https://{host}.com.br": _html(email=f"antigo@{host}.com.br")
            for host in ("a", "b", "c")
        }
        self._rodar(FakeFetcher(antigas))
        antes = (self.dir / ARQUIVO_JSONL).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(antes), 3)

        fake = FakeFetcher(
            {
                "https://a.com.br": _html(email="novo@a.com.br"),
                "https://b.com.br": _html(email="novo@b.com.br"),
            }
        )
        resumo = self._rodar(fake, max_sites=2, refazer=True, max_paginas=1)

        depois = (self.dir / ARQUIVO_JSONL).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(depois), 3)
        self.assertEqual(
            [json.loads(linha)["place_id"] for linha in depois], ["p1", "p2", "p3"]
        )
        self.assertEqual(json.loads(depois[0])["email_principal"], "novo@a.com.br")
        self.assertEqual(json.loads(depois[1])["email_principal"], "novo@b.com.br")
        self.assertEqual(depois[2], antes[2])  # p3 fora do max_sites: byte a byte
        self.assertEqual(len(fake.chamadas), 2)
        self.assertEqual(resumo["sites_processados"], 2)

        texto_csv = (self.dir / ARQUIVO_CSV).read_text(encoding="utf-8-sig")
        linhas_csv = list(csv.DictReader(io.StringIO(texto_csv)))
        self.assertEqual(
            [linha["place_id"] for linha in linhas_csv], ["p1", "p2", "p3"]
        )
        self.assertEqual(linhas_csv[2]["nome"], "C")
        self.assertEqual(linhas_csv[2]["email_principal"], "antigo@c.com.br")

    def test_linha_malformada_no_sidecar_e_ignorada(self):
        self._dataset([_place("p1", "A", "https://a.com.br")])
        (self.dir / ARQUIVO_JSONL).write_text(
            '{"place_id": "p0", "emails": ["antigo@p0.com.br"]}\n{quebrado\n',
            encoding="utf-8",
        )
        fake = FakeFetcher({"https://a.com.br": _html(email="contato@a.com.br")})
        with contextlib.redirect_stderr(io.StringIO()) as erro:
            self._rodar(fake)
        self.assertIn("aviso", erro.getvalue())
        linhas = self._jsonl()
        self.assertEqual([linha["place_id"] for linha in linhas], ["p0", "p1"])
        self.assertEqual(linhas[0]["emails"], ["antigo@p0.com.br"])

        rejeitadas = (self.dir / ARQUIVO_REJEITADAS).read_text(encoding="utf-8")
        self.assertEqual(rejeitadas.splitlines(), ["{quebrado"])

    def test_sidecar_ilegivel_aborta_sem_sobrescrever(self):
        self._dataset([_place("p1", "A", "https://a.com.br")])
        self._sidecar([{"place_id": "p1", "emails": ["antigo@a.com.br"]}])
        caminho = self.dir / ARQUIVO_JSONL
        antes = caminho.read_bytes()
        ler_texto_original = Path.read_text

        def read_text_falho(caminho_lido, *args, **kwargs):
            if caminho_lido == caminho:
                raise PermissionError("arquivo travado")
            return ler_texto_original(caminho_lido, *args, **kwargs)

        fake = FakeFetcher({"https://a.com.br": _html(email="novo@a.com.br")})
        with mock.patch.object(Path, "read_text", read_text_falho):
            with self.assertRaises(RuntimeError) as erro:
                self._rodar(fake)

        self.assertIn("sidecar ilegível", str(erro.exception))
        self.assertEqual(caminho.read_bytes(), antes)
        self.assertFalse((self.dir / ARQUIVO_CSV).exists())

    def test_exists_falso_nao_sobrescreve_sidecar(self):
        self._dataset([_place("p1", "A", "https://a.com.br")])
        self._sidecar(
            [
                {
                    "place_id": "p1",
                    "site": "https://a.com.br",
                    "emails": ["antigo@a.com.br"],
                    "email_principal": "antigo@a.com.br",
                    "coletado_em": "2020-01-01T00:00:00-03:00",
                }
            ]
        )
        caminho = self.dir / ARQUIVO_JSONL
        exists_original = Path.exists

        def exists_falso(alvo, *args, **kwargs):
            # stat mentiroso (ACL, share de rede, antivírus) só no sidecar
            if alvo == caminho:
                return False
            return exists_original(alvo, *args, **kwargs)

        fake = FakeFetcher(erros={"https://a.com.br": "dns"})
        with mock.patch.object(Path, "exists", exists_falso):
            self._rodar(fake)

        linha = self._jsonl()[0]
        self.assertEqual(linha["emails"], ["antigo@a.com.br"])
        self.assertEqual(linha["email_principal"], "antigo@a.com.br")

    def test_sidecar_ausente_retorna_vazio(self):
        caminho = self.dir / ARQUIVO_JSONL
        ler_texto_original = Path.read_text
        chamadas: list[Path] = []

        def read_text_ausente(alvo, *args, **kwargs):
            chamadas.append(alvo)
            if alvo == caminho:
                raise FileNotFoundError(alvo)
            return ler_texto_original(alvo, *args, **kwargs)

        with mock.patch.object(Path, "read_text", read_text_ausente):
            self.assertEqual(_ler_linhas_existentes(self.dir), ([], []))
        self.assertEqual(chamadas, [caminho])

    def test_falha_na_quarentena_aborta(self):
        self._dataset([_place("p1", "A", "https://a.com.br")])
        caminho = self.dir / ARQUIVO_JSONL
        caminho.write_text(
            '{"place_id": "p0", "emails": ["antigo@p0.com.br"]}\n{quebrado\n',
            encoding="utf-8",
        )
        antes = caminho.read_bytes()
        abrir_original = Path.open

        def open_falho(caminho_aberto, *args, **kwargs):
            if caminho_aberto.name == ARQUIVO_REJEITADAS:
                raise PermissionError("disco cheio")
            return abrir_original(caminho_aberto, *args, **kwargs)

        fake = FakeFetcher({"https://a.com.br": _html(email="contato@a.com.br")})
        with mock.patch.object(Path, "open", open_falho):
            with self.assertRaises(RuntimeError) as erro:
                self._rodar(fake)

        self.assertIn("quarentena", str(erro.exception))
        self.assertEqual(caminho.read_bytes(), antes)
        self.assertFalse((self.dir / ARQUIVO_REJEITADAS).exists())


class MergeContatoTests(EnrichTestCase):
    """Falha de fetch não pode apagar o contato já coletado (merge por campo)."""

    def _linha_antiga(self, **extras) -> dict:
        linha = {
            "place_id": "p1",
            "site": "https://a.com.br",
            "site_final": "https://a.com.br",
            "site_status": 200,
            "site_titulo": "Antigo",
            "emails": ["antigo@a.com.br"],
            "email_principal": "antigo@a.com.br",
            "email_status": "publicado",
            "telefones": ["+55 11 99999-0000"],
            "whatsapp": "+55 11 99999-0000",
            "redes": [
                {"tipo": "instagram", "url": "https://instagram.com/a", "handle": "a"}
            ],
            "fontes": [],
            "coletado_em": "2020-01-01T00:00:00-03:00",
            "erro": None,
        }
        linha.update(extras)
        return linha

    def test_falha_de_fetch_preserva_contato_anterior(self):
        self._dataset([_place("p1", "A", "https://a.com.br")])
        self._sidecar([self._linha_antiga()])
        fake = FakeFetcher(erros={"https://a.com.br": "dns"})
        self._rodar(fake)

        linha = self._jsonl()[0]
        self.assertEqual(linha["email_principal"], "antigo@a.com.br")
        self.assertEqual(linha["emails"], ["antigo@a.com.br"])
        self.assertEqual(linha["email_status"], "publicado")
        self.assertEqual(linha["telefones"], ["+55 11 99999-0000"])
        self.assertEqual(linha["whatsapp"], "+55 11 99999-0000")
        self.assertEqual(linha["redes"][0]["handle"], "a")
        # estado da verificação é sempre o da checagem mais recente
        self.assertIsNone(linha["site_status"])
        self.assertEqual(linha["erro"], "dns")
        # coletado_em é do contato preservado, não da verificação
        self.assertEqual(linha["coletado_em"], "2020-01-01T00:00:00-03:00")

    def test_contato_novo_vence_quando_existe(self):
        self._dataset([_place("p1", "A", "https://a.com.br")])
        self._sidecar([self._linha_antiga()])
        fake = FakeFetcher({"https://a.com.br": _html(email="novo@a.com.br")})
        self._rodar(fake, max_paginas=1)

        linha = self._jsonl()[0]
        self.assertEqual(linha["emails"], ["novo@a.com.br"])
        self.assertEqual(linha["email_principal"], "novo@a.com.br")
        # contato novo vence por inteiro: nada do antigo sobrevive
        self.assertEqual(linha["telefones"], [])
        self.assertEqual(linha["redes"], [])
        self.assertIsNone(linha["whatsapp"])
        self.assertEqual(linha["site_status"], 200)

    def test_fontes_e_coletado_em_preservados_com_contato(self):
        self._dataset([_place("p1", "A", "https://a.com.br")])
        fontes = [{"campo": "email", "url": "https://a.com.br", "metodo": "mailto"}]
        self._sidecar(
            [
                self._linha_antiga(
                    fontes=fontes, coletado_em="2020-01-01T00:00:00-03:00"
                )
            ]
        )
        fake = FakeFetcher(erros={"https://a.com.br": "dns"})
        self._rodar(fake)

        linha = self._jsonl()[0]
        self.assertEqual(linha["fontes"], fontes)
        self.assertEqual(linha["coletado_em"], "2020-01-01T00:00:00-03:00")

    def test_nova_com_contato_vence_mesmo_apagando_categoria(self):
        self._dataset([_place("p1", "A", "https://a.com.br")])
        self._sidecar([self._linha_antiga()])
        html = (
            "<html><head><title>Empresa</title></head><body>"
            '<a href="tel:+551133334444">Telefone</a></body></html>'
        )
        self._rodar(FakeFetcher({"https://a.com.br": html}), max_paginas=1)

        linha = self._jsonl()[0]
        self.assertEqual(linha["telefones"], ["+55 (11) 3333-4444"])
        # a nova tem contato (telefone): vence por inteiro e não herda o e-mail
        self.assertEqual(linha["emails"], [])
        self.assertIsNone(linha["email_principal"])

    def test_somente_sem_email_mantem_contato_anterior(self):
        self._dataset([_place("p1", "A", "https://a.com.br")])
        self._rodar(
            FakeFetcher({"https://a.com.br": _html(email="antigo@a.com.br")}),
            max_paginas=1,
        )

        pulado = FakeFetcher()
        self._rodar(pulado, somente_sem_email=True, max_paginas=1)
        self.assertEqual(pulado.chamadas, [])
        linha = self._jsonl()[0]
        self.assertEqual(linha["email_principal"], "antigo@a.com.br")


# --------------------------------------------------------------------------- #
# 9-11. Materialização
# --------------------------------------------------------------------------- #

class MaterializacaoTests(EnrichTestCase):
    def test_csv_comeca_com_bom_e_header_esperado(self):
        self._dataset([_place("p1", "A", "https://a.com.br")])
        fake = FakeFetcher({"https://a.com.br": _html(email="contato@a.com.br")})
        self._rodar(fake)
        bruto = (self.dir / ARQUIVO_CSV).read_bytes()
        self.assertTrue(bruto.startswith(b"\xef\xbb\xbf"))
        texto = bruto.decode("utf-8-sig")
        self.assertEqual(texto.splitlines()[0], HEADER_CSV)

    def test_jsonl_valido_ordenado_e_uma_linha_por_lugar(self):
        self._dataset(
            [
                _place("p3", "C", "https://c.com.br"),
                _place("p1", "A", "https://a.com.br"),
                _place("p2", "B", "https://b.com.br"),
            ]
        )
        paginas = {
            f"https://{host}.com.br": _html(
                email=f"contato@{host}.com.br",
                redes=(
                    f"https://www.instagram.com/{host}",
                    f"https://www.facebook.com/{host}",
                ),
            )
            for host in ("a", "b", "c")
        }
        self._rodar(FakeFetcher(paginas))
        linhas = self._jsonl()
        self.assertEqual([linha["place_id"] for linha in linhas], ["p1", "p2", "p3"])
        for linha in linhas:
            self.assertEqual(set(linha), CHAVES_LINHA)

    def test_csv_preenche_lugar_preservado_fora_do_processamento(self):
        # p2 não tem site (fora de _lugares_com_site), mas segue no dataset:
        # a linha antiga do sidecar não pode sair com nome/cidade/uf vazios.
        self._dataset(
            [
                _place("p1", "A", "https://a.com.br"),
                _place("p2", "Sem Site"),
            ]
        )
        self._sidecar(
            [
                {
                    "place_id": "p2",
                    "site": None,
                    "emails": ["antigo@p2.com.br"],
                    "email_principal": "antigo@p2.com.br",
                    "coletado_em": "2020-01-01T00:00:00-03:00",
                }
            ]
        )
        self._rodar(
            FakeFetcher({"https://a.com.br": _html(email="contato@a.com.br")}),
            max_paginas=1,
        )

        texto_csv = (self.dir / ARQUIVO_CSV).read_text(encoding="utf-8-sig")
        por_pid = {linha["place_id"]: linha for linha in csv.DictReader(io.StringIO(texto_csv))}
        self.assertEqual(por_pid["p2"]["nome"], "Sem Site")
        self.assertEqual(por_pid["p2"]["cidade"], "Campinas")
        self.assertEqual(por_pid["p2"]["uf"], "SP")
        self.assertEqual(por_pid["p2"]["email_principal"], "antigo@p2.com.br")

    def test_resumo_com_contagens_coerentes(self):
        self._dataset(
            [
                _place("p1", "A", "https://a.com.br"),
                _place("p2", "B", "https://b.com.br"),
            ]
        )
        fake = FakeFetcher(
            {
                "https://a.com.br": _html(
                    email="contato@a.com.br",
                    redes=(
                        "https://www.instagram.com/a",
                        "https://www.facebook.com/a",
                    ),
                )
            },
            erros={"https://b.com.br": "dns"},
        )
        self._rodar(fake)
        resumo = json.loads((self.dir / ARQUIVO_RESUMO).read_text(encoding="utf-8"))
        self.assertEqual(resumo["dataset"], str(self.dir))
        self.assertEqual(resumo["lugares_com_site"], 2)
        self.assertEqual(resumo["sites_processados"], 2)
        self.assertEqual(resumo["sites_em_cache"], 0)
        self.assertEqual(resumo["com_email"], 1)
        self.assertEqual(resumo["com_rede"], 1)
        self.assertEqual(resumo["sites_com_erro"], 1)
        self.assertEqual(resumo["sites_sociais"], 0)
        self.assertEqual(resumo["ttl_dias"], 90)
        self.assertIn("gerado_em", resumo)


# --------------------------------------------------------------------------- #
# 12-14. Páginas de contato, dry-run e TTL
# --------------------------------------------------------------------------- #

class FluxoTests(EnrichTestCase):
    def test_pagina_de_contato_encontra_email(self):
        self._dataset([_place("p1", "Site", "https://site.com.br")])
        fake = FakeFetcher(
            {
                "https://site.com.br": _html(titulo="Home"),
                "https://site.com.br/contato": _html(
                    titulo="Contato", email="contato@site.com.br"
                ),
            }
        )
        self._rodar(fake, max_paginas=5)
        linha = self._jsonl()[0]
        self.assertIn("contato@site.com.br", linha["emails"])
        self.assertEqual(linha["email_principal"], "contato@site.com.br")
        self.assertIn("https://site.com.br/contato", fake.chamadas)

    def test_dry_run_nao_busca_nem_escreve(self):
        self._dataset([_place("p1", "A", "https://a.com.br")])
        with mock.patch(
            "maps_v2.enrich.Fetcher", side_effect=AssertionError("fetcher criado")
        ):
            saida = io.StringIO()
            with contextlib.redirect_stdout(saida):
                codigo = main(["--out", str(self.dir), "--dry-run"])
        self.assertEqual(codigo, 0)
        self.assertIn("https://a.com.br", saida.getvalue())
        for nome in (ARQUIVO_JSONL, ARQUIVO_CSV, ARQUIVO_RESUMO, "_enriquecimento.db"):
            self.assertFalse((self.dir / nome).exists(), nome)

        codigo = main(["--out", str(self.dir / "nao-existe"), "--dry-run"])
        self.assertEqual(codigo, 1)

    def test_oserror_na_materializacao_vira_erro_limpo(self):
        self._dataset([_place("p1", "A", "https://a.com.br")])
        fake = FakeFetcher({"https://a.com.br": _html(email="contato@a.com.br")})
        with mock.patch("maps_v2.enrich.Fetcher", return_value=fake):
            with mock.patch(
                "maps_v2.enrich.atomic_write_text",
                side_effect=OSError("disco cheio"),
            ):
                with contextlib.redirect_stderr(io.StringIO()) as erro:
                    codigo = main(["--out", str(self.dir), "--workers", "1"])
        self.assertEqual(codigo, 1)
        self.assertIn("erro:", erro.getvalue())
        self.assertIn("disco cheio", erro.getvalue())
        self.assertNotIn("Traceback", erro.getvalue())

    def test_ttl_expirado_refaz_a_busca(self):
        self._dataset([_place("p1", "Cache", "https://cache.com.br")])
        fake = FakeFetcher(
            {
                "https://cache.com.br": _html(
                    email="contato@cache.com.br",
                    redes=(
                        "https://www.instagram.com/cache",
                        "https://www.facebook.com/cache",
                    ),
                )
            }
        )
        self._rodar(fake)
        primeira = len(fake.chamadas)
        self._rodar(fake, ttl_dias=0)
        self.assertGreater(len(fake.chamadas), primeira)


# --------------------------------------------------------------------------- #
# 14b. Progresso no log (sem callback)
# --------------------------------------------------------------------------- #

def _linhas_progresso(saida: str) -> list[str]:
    """FIXTURE: linhas ``[feitos/total]`` impressas por ``_avisar``."""
    return [linha for linha in saida.splitlines() if linha.startswith("[")]


class ProgressoLogTests(unittest.TestCase):
    def _capturar(self, total: int, msg: str = "lugar") -> list[str]:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            for feitos in range(total + 1):
                _avisar(None, feitos, total, msg)
        return _linhas_progresso(buffer.getvalue())

    def test_progresso_total_pequeno_imprime_cada_passo(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            for feitos in range(4):
                _avisar(None, feitos, 3, "lugar")
        saida = buffer.getvalue()
        for feitos in range(4):
            self.assertIn(f"[{feitos}/3]", saida)

    def test_progresso_total_grande_nao_polui(self):
        linhas = self._capturar(100)
        self.assertEqual(len(linhas), 11)
        self.assertFalse(any(linha.startswith("[1/100]") for linha in linhas))
        self.assertTrue(linhas[-1].startswith("[100/100]"))

    def test_progresso_total_medio_nao_polui(self):
        linhas = self._capturar(19)
        self.assertEqual(len(linhas), 11)
        self.assertTrue(linhas[0].startswith("[0/19]"))
        self.assertFalse(any(linha.startswith("[1/19]") for linha in linhas))
        self.assertTrue(linhas[-1].startswith("[19/19]"))

    def test_enriquecer_emite_progresso_inicial(self):
        caso = EnrichTestCase()
        caso.setUp()
        buffer = io.StringIO()
        try:
            caso._dataset(
                [
                    _place("p1", "A", "https://a.com.br"),
                    _place("p2", "B", "https://b.com.br"),
                ]
            )
            fake = FakeFetcher(
                {
                    "https://a.com.br": _html(email="contato@a.com.br"),
                    "https://b.com.br": _html(email="contato@b.com.br"),
                }
            )
            with contextlib.redirect_stdout(buffer):
                caso._rodar(fake, progresso=None)
        finally:
            caso.doCleanups()
        linhas = _linhas_progresso(buffer.getvalue())
        self.assertTrue(linhas)
        self.assertTrue(linhas[0].startswith("[0/2]"))
        self.assertTrue(linhas[-1].startswith("[2/2]"))


# --------------------------------------------------------------------------- #
# 15. Normalização da chave de site
# --------------------------------------------------------------------------- #

class SiteKeyTests(unittest.TestCase):
    def test_normaliza_esquema_host_query_e_barra(self):
        self.assertEqual(
            site_key("HTTPS://WWW.Exemplo.com.br/Contato/?utm=1#x"),
            "https://exemplo.com.br/Contato",
        )
        self.assertEqual(site_key("https://exemplo.com.br/"), "https://exemplo.com.br")
        self.assertEqual(site_key("http://exemplo.com.br"), "http://exemplo.com.br")


if __name__ == "__main__":
    unittest.main()
