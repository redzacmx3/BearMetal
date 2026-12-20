"""Stufe 3: Modellseite und Berichte zeigen Vergleiche."""
import unittest
from unittest import mock

from bearmetal_lib import common, jobs, modell_page, vergleich
from tests.test_vergleich_api import schreibe_bericht

SCHREIBBAR = {"ok": True, "datei": "", "grund": ""}


class Seite(unittest.TestCase):
    def setUp(self):
        self.results = common.RESULTS
        for p in (mock.patch.object(jobs, "import_schreibbar", return_value=SCHREIBBAR),
                  mock.patch.object(jobs, "live_models", return_value=["Qwen4", "unsloth/x:Q4"])):
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.results / "vergleich", ignore_errors=True)

    def test_knopf_nur_mit_eigenem_eintrag(self):
        self.assertIn("Einstellungen vergleichen", modell_page.page("Qwen4"))
        self.assertIn("onclick='vgOeffnen(this)'", modell_page.page("Qwen4"))
        h = modell_page.page("unsloth/x:Q4")
        self.assertIn("erst über Import anlegen", h)
        self.assertNotIn("onclick='vgOeffnen(this)'", h)

    def test_letzte_vergleiche(self):
        schreibe_bericht(self.results, model="Qwen4", sieger={"nr": 1, "grund": "Einlesen: vulkan +25 %"},
                         varianten=[{"nr": 0, "werte": {}},
                                    {"nr": 1, "werte": {"ubatch-size": "1024", "batch-size": "1024"}}])
        h = modell_page.page("Qwen4")
        self.assertIn("Letzte Vergleiche", h)
        self.assertIn("Einlesen: vulkan +25 %", h)
        self.assertIn("/vergleich/20261220-1200-Qwen4/index.html", h)
        self.assertIn("data-ordner='20261220-1200-Qwen4'", h)

    def test_ohne_sieger_kein_uebernehmen(self):
        schreibe_bericht(self.results, model="Qwen4", sieger={"nr": None, "grund": "Kein klarer Sieger"})
        self.assertNotIn("data-ordner=", modell_page.page("Qwen4"))

    def test_berichte_liste(self):
        from bearmetal_lib import serve
        schreibe_bericht(self.results, model="Qwen4", sieger={"nr": None, "grund": "Kein klarer Sieger"})
        h = serve.berichte()
        self.assertIn("<h2>Vergleiche</h2>", h)
        self.assertIn("/vergleich/20261220-1200-Qwen4/index.html", h)

    def test_berichtseite_rendert(self):
        b = {"model": "Qwen4", "einstellung": "kv", "backends": ["vulkan"], "gestoppt": True,
             "sieger": {"nr": None, "grund": "Kein klarer Sieger"},
             "varianten": [{"nr": 0, "werte": {}, "ergebnisse": {"vulkan": {"gen": 40.0, "sterne": 4.5,
                                                                             "sterne_pm": 0.2}}},
                           {"nr": 1, "werte": {"cache-type-k": "f16"},
                            "ergebnisse": {"vulkan": {"gen": 40.5, "abgebrochen": "VRAM voll"}}}]}
        h = vergleich.bericht_html(b)
        self.assertIn("4.50 ± 0.20", h)
        self.assertIn("VRAM voll", h)
        self.assertIn("Gestoppt", h)


if __name__ == "__main__":
    unittest.main()
