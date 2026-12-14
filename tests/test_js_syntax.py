"""Inline-Skripte der Seiten mit node auf Syntaxfehler prüfen (ein Fehler legt die ganze Seite lahm)."""
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from bearmetal_lib import jobs, modell_page, modelle_page

NODE = shutil.which("node")


def _pruefen(test, html):
    for i, s in enumerate(re.findall(r"<script>(.*?)</script>", html, re.S)):
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
            f.write(s)
        r = subprocess.run([NODE, "--check", f.name], capture_output=True, text=True)
        test.assertEqual(r.returncode, 0, f"Skript {i}: {r.stderr[:400]}")


@unittest.skipUnless(NODE, "node nicht installiert")
class JsSyntax(unittest.TestCase):
    def test_modelle(self):
        with mock.patch.object(jobs, "live_models", return_value=["Qwen4"]):
            _pruefen(self, modelle_page.page(["Qwen4"]))

    def test_modellseite(self):
        _pruefen(self, modell_page.page("Qwen4"))

    def test_weitere_seiten(self):
        from bearmetal_lib import serve, start
        for html in (serve.LAUF_PAGE, serve.STATUS_PAGE, start.page(), serve.berichte()):
            _pruefen(self, html)
