"""Hinweis auf neue Fassungen im Reiter Modelle und die Schnittstelle dazu."""
import unittest
from unittest import mock

from bearmetal_lib import aktualisieren as U, fassungen as F, jobs, modelle_page, serve
from tests.test_fassungen import Umgebung


class Seite(Umgebung):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(jobs, "live_models", lambda *a: [])
        p.start()
        self.addCleanup(p.stop)

    def karte(self, name="M"):
        h = modelle_page.page([])
        i = h.index(f'data-model="{name}"')
        return h[i:h.index("class=fuss", i)]

    def test_hinweis_mit_knopf(self):
        self.assertNotIn("Neue Fassung", self.karte())
        F.lokal_pruefen()
        F.hf_pruefen()
        k = self.karte()
        self.assertIn("Neue Fassung vom 28.12.2026", k)
        self.assertIn("https://huggingface.co/unsloth/M-GGUF/commits/main", k)
        self.assertIn("class=fassung", k)

    def test_hf_eintrag_ohne_knopf(self):
        h = {"repo": "a/b", "revision": "a" * 40, "neu": True, "bytes": 5, "datum": "", "drafter": None, "selbst": True}
        t = modelle_page.fassung_html(h)
        self.assertIn("llama lädt sie", t)
        self.assertNotIn("<button", t)

    def test_drafter_und_maskierung(self):
        h = {"repo": "a/<b>", "revision": "", "neu": False, "bytes": 0, "datum": "", "drafter": "DSpark", "selbst": False}
        t = modelle_page.fassung_html(h)
        self.assertIn("DSpark", t)
        self.assertNotIn("<b>", t)
        self.assertEqual(modelle_page.fassung_html(None), "")

    def test_api(self):
        with mock.patch.object(jobs, "enqueue_aktualisieren", return_value={"name": "x"}) as e:
            serve.POST["/api/fassung/laden"]({"model": "M", "revision": "r"})
        e.assert_called_once_with("M", "r")
        with mock.patch.object(F, "pruefen", return_value=True):
            self.assertEqual(serve.POST["/api/fassung/pruefen"]({}), {"ok": True})


if __name__ == "__main__":
    unittest.main()
