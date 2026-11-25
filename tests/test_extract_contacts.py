"""Testes da extração determinística de contatos de HTML público."""

from __future__ import annotations

import unittest
from pathlib import Path

from maps_v2.extract_contacts import (
    canonical_social,
    decode_cfemail,
    email_valido,
    extract_from_html,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "enrich"
PAGE = "https://www.padariaboa.com.br/contato"


def carregar(nome: str) -> str:
    return (FIXTURES / nome).read_text(encoding="utf-8")


class EmailTests(unittest.TestCase):
    def test_mailto_simples_e_com_subject(self):
        contato = extract_from_html(carregar("mailto.html"), PAGE)
        self.assertIn("contato@padariaboa.com.br", contato.emails)
        self.assertIn("orcamento@padariaboa.com.br", contato.emails)
        self.assertEqual(contato.emails.count("contato@padariaboa.com.br"), 1)

    def test_mailto_com_percent_40(self):
        contato = extract_from_html(carregar("mailto.html"), PAGE)
        self.assertIn("vendas@padariaboa.com.br", contato.emails)

    def test_jsonld_organization(self):
        contato = extract_from_html(carregar("jsonld.html"), "https://boamassa.com.br/")
        self.assertIn("contato@boamassa.com.br", contato.emails)
        self.assertIn("+55 (11) 98888-7777", contato.telefones)
        tipos = {rede["tipo"] for rede in contato.redes}
        self.assertEqual(tipos, {"instagram", "facebook"})

    def test_jsonld_graph(self):
        contato = extract_from_html(carregar("jsonld.html"), "https://boamassa.com.br/")
        self.assertIn("sac@boamassa.com.br", contato.emails)
        self.assertIn("+55 (11) 3333-4444", contato.telefones)
        self.assertTrue(any("@graph" in doc for doc in contato.jsonld))

    def test_cfemail_decodifica(self):
        contato = extract_from_html(carregar("cfemail.html"), "https://cfprotegido.com.br/")
        self.assertIn("contato@cfprotegido.com.br", contato.emails)
        self.assertTrue(
            any(fonte["campo"] == "email" and fonte["metodo"] == "cfemail" for fonte in contato.fontes)
        )

    def test_ofuscacao(self):
        contato = extract_from_html(carregar("ofuscado.html"), "https://ofuscado.com.br/")
        for email in (
            "contato@ofuscado.com.br",
            "suporte@ofuscado.com.br",
            "vendas@ofuscado.com.br",
            "atendimento@ofuscado.com.br",
        ):
            self.assertIn(email, contato.emails)

    def test_email_em_texto_visivel(self):
        contato = extract_from_html(carregar("lixo.html"), "https://lojalegal.com.br/")
        self.assertIn("valido@lojalegal.com.br", contato.emails)
        self.assertTrue(
            any(fonte["campo"] == "email" and fonte["metodo"] == "texto" for fonte in contato.fontes)
        )

    def test_filtro_de_lixo(self):
        contato = extract_from_html(carregar("lixo.html"), "https://lojalegal.com.br/")
        self.assertEqual(contato.emails, ["valido@lojalegal.com.br"])
        for lixo in ("noreply", "no-reply", "sentry", "@2x", "example.com", "wixpress"):
            self.assertFalse(any(lixo in email.lower() for email in contato.emails))

    def test_ranking_dominio_do_site_vence_gmail(self):
        contato = extract_from_html(carregar("mailto.html"), PAGE)
        self.assertIn("padariaboa@gmail.com", contato.emails)
        self.assertEqual(contato.email_principal, "contato@padariaboa.com.br")

    def test_deduplicacao_case_insensitive(self):
        html = (
            '<a href="mailto:Contato@Site.com.br">a</a>'
            "<p>contato@site.com.br</p>"
        )
        contato = extract_from_html(html, "https://site.com.br/")
        self.assertEqual(contato.emails, ["Contato@Site.com.br"])

    def test_email_valido(self):
        self.assertTrue(email_valido("contato@loja.com.br"))
        self.assertFalse(email_valido("noreply@loja.com.br"))
        self.assertFalse(email_valido("logo@2x.png"))
        self.assertFalse(email_valido("a1b2c3d4e5f6a7b8c9d0@loja.com.br"))

    def test_email_valido_rejeita_lixo_conhecido(self):
        for email in (
            "contato@example.com",
            "sentry@o123.ingest.sentry.io",
            "vendas@wixpress.com",
            "teste@domain.com",
            "email@email.com",
            "seuemail@loja.com.br",
            "noreply@loja.com.br",
            "no-reply@loja.com.br",
            "logo@2x.png",
            "foto@loja.jpg",
            "a1b2c3d4e5f6a7b8@loja.com.br",
        ):
            with self.subTest(email=email):
                self.assertFalse(email_valido(email))

    def test_ranking_provedor_gratuito_vence_outro_dominio(self):
        html = (
            '<a href="mailto:contato@outro.com.br">x</a>'
            '<a href="mailto:loja@gmail.com">y</a>'
        )
        contato = extract_from_html(html, "https://site.com.br/")
        self.assertEqual(contato.email_principal, "loja@gmail.com")

    def test_ranking_empate_mantem_primeiro(self):
        html = (
            '<a href="mailto:primeiro@a.com.br">x</a>'
            '<a href="mailto:segundo@b.com.br">y</a>'
        )
        contato = extract_from_html(html, "https://site.com.br/")
        self.assertEqual(contato.email_principal, "primeiro@a.com.br")

    def test_site_host_define_ranking(self):
        html = (
            '<a href="mailto:contato@outro.com.br">x</a>'
            '<a href="mailto:contato@loja.com.br">y</a>'
        )
        contato = extract_from_html(
            html, "https://pagina-externa.com/", site_host="loja.com.br"
        )
        self.assertEqual(contato.email_principal, "contato@loja.com.br")

    def test_jsonld_registra_fontes(self):
        contato = extract_from_html(carregar("jsonld.html"), "https://boamassa.com.br/")
        campos = {(fonte["campo"], fonte["metodo"]) for fonte in contato.fontes}
        self.assertIn(("email", "jsonld"), campos)
        self.assertIn(("telefone", "jsonld"), campos)


class RedeTests(unittest.TestCase):
    def test_redes_detectadas_com_handle(self):
        contato = extract_from_html(carregar("social_share.html"), "https://lojaboa.com.br/")
        handles = {(rede["tipo"], rede["handle"]) for rede in contato.redes}
        self.assertIn(("instagram", "lojaboa"), handles)
        self.assertIn(("facebook", "lojaboa"), handles)
        self.assertIn(("linkedin", "loja-boa"), handles)
        self.assertIn(("tiktok", "lojaboa"), handles)
        self.assertIn(("twitter", "lojaboa"), handles)
        self.assertIn(("youtube", "lojaboa"), handles)

    def test_links_de_compartilhamento_ignorados(self):
        contato = extract_from_html(carregar("social_share.html"), "https://lojaboa.com.br/")
        urls = " ".join(rede["url"] for rede in contato.redes)
        for proibido in ("sharer", "intent", "sharearticle", "plugins", "explore"):
            self.assertNotIn(proibido, urls.lower())
        self.assertEqual(len(contato.redes), 6)

    def test_canonicalizacao_remove_tracking(self):
        contato = extract_from_html(carregar("social_share.html"), "https://lojaboa.com.br/")
        por_tipo = {rede["tipo"]: rede["url"] for rede in contato.redes}
        self.assertEqual(por_tipo["instagram"], "https://www.instagram.com/lojaboa")
        self.assertEqual(por_tipo["facebook"], "https://www.facebook.com/lojaboa")
        self.assertEqual(por_tipo["linkedin"], "https://www.linkedin.com/company/loja-boa")
        self.assertEqual(por_tipo["twitter"], "https://x.com/lojaboa")
        for url in por_tipo.values():
            self.assertNotIn("utm_", url)
            self.assertNotIn("mibextid", url)
            self.assertNotIn("?", url)

    def test_pinterest_threads_e_linkedin_in(self):
        contato = extract_from_html(
            carregar("redes_extras.html"), "https://lojaboa.com.br/"
        )
        handles = {(rede["tipo"], rede["handle"]) for rede in contato.redes}
        self.assertEqual(
            handles,
            {
                ("pinterest", "lojaboa"),
                ("threads", "lojaboa"),
                ("linkedin", "joaosilva"),
            },
        )
        urls = {rede["tipo"]: rede["url"] for rede in contato.redes}
        self.assertEqual(urls["pinterest"], "https://www.pinterest.com/lojaboa")
        self.assertEqual(urls["threads"], "https://www.threads.net/@lojaboa")
        self.assertEqual(urls["linkedin"], "https://www.linkedin.com/in/joaosilva")

    def test_canonical_social_url_nao_social(self):
        self.assertIsNone(canonical_social("https://example.com/loja"))
        self.assertIsNone(canonical_social("mailto:contato@site.com"))
        self.assertIsNone(canonical_social("https://www.youtube.com/watch?v=abc"))
        self.assertIsNone(canonical_social("https://www.instagram.com/p/ABC123/"))
        self.assertIsNone(canonical_social("https://www.facebook.com/sharer/sharer.php?u=x"))

    def test_site_que_e_rede_nao_extrai_contato(self):
        html = (
            "<html><head><title>Loja</title></head><body>"
            '<a href="mailto:contato@lojaboa.com.br">fale</a>'
            "</body></html>"
        )
        contato = extract_from_html(html, "https://www.instagram.com/lojaboa/")
        self.assertEqual(contato.emails, [])
        self.assertEqual(len(contato.redes), 1)
        self.assertEqual(contato.redes[0]["tipo"], "instagram")
        self.assertEqual(contato.redes[0]["handle"], "lojaboa")

    def test_site_linktree_e_rede(self):
        contato = extract_from_html("<html></html>", "https://linktr.ee/lojaboa")
        self.assertEqual(contato.redes[0]["tipo"], "linktree")
        self.assertEqual(contato.redes[0]["handle"], "lojaboa")


class TelefoneTests(unittest.TestCase):
    def test_tel_normalizado(self):
        contato = extract_from_html(carregar("telefone.html"), "https://loja.com.br/")
        self.assertIn("+55 (11) 3333-4444", contato.telefones)
        self.assertIn("0800 123-4567", contato.telefones)

    def test_whatsapp(self):
        contato = extract_from_html(carregar("telefone.html"), "https://loja.com.br/")
        self.assertEqual(contato.whatsapp, "+55 (11) 99999-8888")

        api = extract_from_html(
            '<a href="https://api.whatsapp.com/send?phone=551188887777">api</a>',
            "https://loja.com.br/",
        )
        self.assertEqual(api.whatsapp, "+55 (11) 8888-7777")

        web = extract_from_html(
            '<a href="https://web.whatsapp.com/send?phone=551177776666">web</a>',
            "https://loja.com.br/",
        )
        self.assertEqual(web.whatsapp, "+55 (11) 7777-6666")

    def test_whatsapp_wa_me_com_ddi_fixo(self):
        contato = extract_from_html(
            '<a href="https://wa.me/551188887777">wa</a>',
            "https://loja.com.br/",
        )
        self.assertEqual(contato.whatsapp, "+55 (11) 8888-7777")


class GeralTests(unittest.TestCase):
    def test_fontes_tem_url_e_metodo(self):
        contato = extract_from_html(carregar("mailto.html"), PAGE)
        self.assertTrue(contato.fontes)
        for fonte in contato.fontes:
            self.assertEqual(set(fonte), {"campo", "url", "metodo"})
            self.assertEqual(fonte["url"], PAGE)
            self.assertTrue(fonte["campo"])
            self.assertTrue(fonte["metodo"])
        self.assertTrue(
            any(fonte["campo"] == "email" and fonte["metodo"] == "mailto" for fonte in contato.fontes)
        )

    def test_fontes_de_telefone_e_whatsapp(self):
        contato = extract_from_html(carregar("telefone.html"), "https://loja.com.br/")
        campos = {(fonte["campo"], fonte["metodo"]) for fonte in contato.fontes}
        self.assertIn(("telefone", "tel"), campos)
        self.assertIn(("whatsapp", "link"), campos)

    def test_html_vazio(self):
        for html in ("", carregar("vazio.html")):
            contato = extract_from_html(html, PAGE)
            self.assertEqual(contato.emails, [])
            self.assertIsNone(contato.email_principal)
            self.assertEqual(contato.telefones, [])
            self.assertIsNone(contato.whatsapp)
            self.assertEqual(contato.redes, [])
            self.assertIsNone(contato.titulo)
            self.assertEqual(contato.jsonld, [])

    def test_titulo_normalizado(self):
        contato = extract_from_html(carregar("mailto.html"), PAGE)
        self.assertEqual(contato.titulo, "Padaria Boa Massa")

    def test_decode_cfemail_invalido(self):
        self.assertIsNone(decode_cfemail("zzzz"))
        self.assertIsNone(decode_cfemail(""))
        self.assertIsNone(decode_cfemail("5a"))
        self.assertIsNone(decode_cfemail("5a00"))


if __name__ == "__main__":
    unittest.main()
