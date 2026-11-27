"""Testes do BrowserSession/chrome_args do main.py (sem abrir Chrome)."""

from __future__ import annotations

import tempfile
import unittest
from unittest import mock

import main


class FakePage:
    def __init__(self, url: str = "https://www.google.com/maps"):
        self.url = url
        self.closed = False
        self.timeout = None

    def close(self):
        self.closed = True

    def set_default_timeout(self, value):
        self.timeout = value


class FakeContext:
    def __init__(self, pages=()):
        self.pages = list(pages)

    def new_page(self):
        page = FakePage("about:blank")
        self.pages.append(page)
        return page


class FakeBrowser:
    def __init__(self, context):
        self.contexts = [context]
        self.closed = False

    def close(self):
        self.closed = True


class FakePlaywright:
    """Substitui sync_playwright() e a conexao CDP."""

    def __init__(self, browser):
        self.browser = browser
        self.chromium = self
        self.stopped = False

    def start(self):
        return self

    def connect_over_cdp(self, *args, **kwargs):
        return self.browser

    def stop(self):
        self.stopped = True


class ChromeArgsTests(unittest.TestCase):
    def test_inclui_perfil_porta_about_blank_e_flags_de_restore(self):
        args = main.chrome_args("chrome.exe", r"C:\chrome-bot-profile-v2", 9222)
        self.assertEqual(args[0], "chrome.exe")
        self.assertIn(r"--user-data-dir=C:\chrome-bot-profile-v2", args)
        self.assertIn("--remote-debugging-port=9222", args)
        self.assertIn("about:blank", args)
        self.assertIn("--disable-session-crashed-bubble", args)
        self.assertIn("--hide-crash-restore-bubble", args)

    def test_preserva_flags_existentes(self):
        args = main.chrome_args("chrome.exe", r"C:\perfil", 9222)
        for flag in (
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-blink-features=AutomationControlled",
            "--disable-features=IsolateOrigins,site-per-process",
            "--lang=pt-BR",
            "--window-size=1440,900",
        ):
            self.assertIn(flag, args)

    def test_nao_duplica_argumentos(self):
        args = main.chrome_args("chrome.exe", r"C:\perfil", 9222)
        self.assertEqual(len(args), len(set(args)))


class EnterTests(unittest.TestCase):
    def _session(self, context, launched: bool, profile: str):
        browser = FakeBrowser(context)
        pw = FakePlaywright(browser)
        bs = main.BrowserSession("chrome.exe", profile, 9222)
        patches = [
            mock.patch.object(main, "sync_playwright", return_value=pw),
            # Playwright, CDP e Popen estao todos mockados: libera a trava
            # VEX_SEM_REDE so aqui para exercitar o __enter__.
            mock.patch.dict(main.os.environ, {"VEX_SEM_REDE": "0"}),
        ]
        if launched:
            patches += [
                mock.patch.object(main, "cdp_version", return_value=None),
                mock.patch.object(main, "find_chrome", return_value="chrome.exe"),
                mock.patch.object(main, "wait_cdp", return_value={"Browser": "Chrome"}),
                mock.patch.object(main.subprocess, "Popen"),
            ]
        else:
            patches.append(
                mock.patch.object(main, "cdp_version", return_value={"Browser": "Chrome"})
            )
        return bs, pw, patches

    def test_launched_cria_pagina_nova_e_fecha_as_antigas(self):
        with tempfile.TemporaryDirectory() as profile:
            antigas = [FakePage(), FakePage()]
            context = FakeContext(antigas)
            bs, _pw, patches = self._session(context, launched=True, profile=profile)
            for patch in patches:
                patch.start()
            try:
                page = bs.__enter__()
            finally:
                for patch in reversed(patches):
                    patch.stop()

        self.assertTrue(bs.launched)
        self.assertNotIn(page, antigas)
        self.assertEqual(len(context.pages), 3)
        self.assertTrue(all(old.closed for old in antigas))
        self.assertFalse(page.closed)
        self.assertEqual(page.timeout, 15_000)

    def test_connect_nao_fecha_abas_existentes(self):
        with tempfile.TemporaryDirectory() as profile:
            antiga = FakePage()
            context = FakeContext([antiga])
            bs, _pw, patches = self._session(context, launched=False, profile=profile)
            for patch in patches:
                patch.start()
            try:
                page = bs.__enter__()
            finally:
                for patch in reversed(patches):
                    patch.stop()

        self.assertFalse(bs.launched)
        self.assertIsNot(page, antiga)
        self.assertFalse(antiga.closed)
        self.assertEqual(context.pages, [antiga, page])
        self.assertEqual(page.timeout, 15_000)

        bs.__exit__(None, None, None)

        self.assertFalse(antiga.closed)
        self.assertTrue(page.closed)

    def test_connect_sem_abas_cria_pagina(self):
        with tempfile.TemporaryDirectory() as profile:
            context = FakeContext()
            bs, _pw, patches = self._session(context, launched=False, profile=profile)
            for patch in patches:
                patch.start()
            try:
                page = bs.__enter__()
            finally:
                for patch in reversed(patches):
                    patch.stop()

        self.assertIs(page, context.pages[0])
        self.assertFalse(page.closed)
        self.assertEqual(page.timeout, 15_000)

        bs.__exit__(None, None, None)

        self.assertTrue(page.closed)

    def test_launched_reaproveita_about_blank_inicial(self):
        with tempfile.TemporaryDirectory() as profile:
            inicial = FakePage("about:blank")
            restaurada = FakePage("https://exemplo.com/")
            context = FakeContext([inicial, restaurada])
            bs, _pw, patches = self._session(context, launched=True, profile=profile)
            for patch in patches:
                patch.start()
            try:
                page = bs.__enter__()
            finally:
                for patch in reversed(patches):
                    patch.stop()

        self.assertIs(page, inicial)
        self.assertEqual(len(context.pages), 2)  # nenhuma aba nova
        self.assertFalse(inicial.closed)
        self.assertTrue(restaurada.closed)

    def test_connect_fecha_about_blank_que_sobraram(self):
        with tempfile.TemporaryDirectory() as profile:
            sobra1 = FakePage("about:blank")
            sobra2 = FakePage("about:blank")
            usuario = FakePage("https://mail.exemplo.com/")
            context = FakeContext([sobra1, usuario, sobra2])
            bs, _pw, patches = self._session(context, launched=False, profile=profile)
            for patch in patches:
                patch.start()
            try:
                page = bs.__enter__()
            finally:
                for patch in reversed(patches):
                    patch.stop()

        self.assertTrue(sobra1.closed)
        self.assertTrue(sobra2.closed)
        self.assertFalse(usuario.closed)
        self.assertFalse(page.closed)
        self.assertNotIn(page, (sobra1, sobra2, usuario))

    def test_connect_abre_aba_antes_de_fechar_as_vazias(self):
        """Fechar a ultima aba antes de abrir a nossa encerraria o Chrome."""
        ordem: list[str] = []

        class Ctx(FakeContext):
            def new_page(self):
                ordem.append("nova")
                return super().new_page()

        class Vazia(FakePage):
            def close(self):
                ordem.append("fechou")
                super().close()

        with tempfile.TemporaryDirectory() as profile:
            context = Ctx([Vazia("about:blank")])
            bs, _pw, patches = self._session(context, launched=False, profile=profile)
            for patch in patches:
                patch.start()
            try:
                bs.__enter__()
            finally:
                for patch in reversed(patches):
                    patch.stop()

        self.assertEqual(ordem, ["nova", "fechou"])


class ExitTests(unittest.TestCase):
    def test_exit_fecha_browser_antes_de_terminar(self):
        page = FakePage()
        context = FakeContext([page])
        browser = FakeBrowser(context)
        pw = FakePlaywright(browser)
        proc = mock.Mock()
        bs = main.BrowserSession("chrome.exe", r"C:\perfil", 9222)
        bs.launched = True
        bs.page = page
        bs.browser = browser
        bs.pw = pw
        bs.proc = proc

        bs.__exit__(None, None, None)

        self.assertTrue(browser.closed)
        self.assertTrue(pw.stopped)
        proc.terminate.assert_called_once()

    def test_exit_keep_open_nao_fecha_nem_termina(self):
        page = FakePage()
        browser = FakeBrowser(FakeContext([page]))
        pw = FakePlaywright(browser)
        proc = mock.Mock()
        bs = main.BrowserSession("chrome.exe", r"C:\perfil", 9222, keep_open=True)
        bs.launched = True
        bs.page = page
        bs.browser = browser
        bs.pw = pw
        bs.proc = proc

        bs.__exit__(None, None, None)

        self.assertFalse(browser.closed)
        proc.terminate.assert_not_called()

    def test_exit_nao_propaga_erro_ao_fechar_browser(self):
        browser = mock.Mock()
        browser.close.side_effect = RuntimeError("cdp caiu")
        bs = main.BrowserSession("chrome.exe", r"C:\perfil", 9222)
        bs.launched = True
        bs.browser = browser
        bs.pw = FakePlaywright(browser)
        bs.proc = None

        bs.__exit__(None, None, None)

        browser.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
