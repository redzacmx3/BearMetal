import unittest
from unittest import mock

from bearmetal_lib import jobs, loeschen as L, modelle_page


class EinreihenTest(unittest.TestCase):
    def setUp(self):
        self.eingereiht = []
        for p in (mock.patch.object(jobs, "live_models", return_value=["Qwen4", "unsloth/x:Q4"]),
                  mock.patch.object(jobs, "import_schreibbar", return_value={"ok": True, "datei": "", "grund": ""}),
                  mock.patch.object(jobs, "_einreihen", side_effect=lambda argv, name: self.eingereiht.append(argv)
                                    or {"id": "1", "name": name}),
                  mock.patch.object(jobs, "_load", return_value={"jobs": []})):
            p.start()
            self.addCleanup(p.stop)

    def test_argv(self):
        j = jobs.enqueue_loeschen("Qwen4", True, True, False, "")
        self.assertEqual(self.eingereiht[-1], ["loeschen", "--model=Qwen4", "--ini", "--ergebnisse"])
        self.assertEqual(j["name"], "löschen · Qwen4")

    def test_datei_braucht_namen_und_eintrag(self):
        with self.assertRaises(ValueError):
            jobs.enqueue_loeschen("Qwen4", True, False, True, "qwen4")
        with self.assertRaises(ValueError):
            jobs.enqueue_loeschen("Qwen4", False, False, True, "Qwen4")
        jobs.enqueue_loeschen("Qwen4", True, False, True, "Qwen4")
        self.assertEqual(self.eingereiht[-1], ["loeschen", "--model=Qwen4", "--ini", "--datei"])
        jobs.enqueue_loeschen("unsloth/x:Q4", False, False, True, "unsloth/x:Q4")

    def test_nichts_gewaehlt_unbekannt_cache_mit_ini(self):
        for args in (("Qwen4", False, False, False, ""), ("Gibtsnicht", False, True, False, ""),
                     ("unsloth/x:Q4", True, False, False, "")):
            with self.assertRaises(ValueError):
                jobs.enqueue_loeschen(*args)
        self.assertEqual(self.eingereiht, [])

    def test_nicht_doppelt(self):
        with mock.patch.object(jobs, "_load", return_value={"jobs": [
                {"argv": ["loeschen", "--model=Qwen4", "--ergebnisse"], "status": "wartet"}]}):
            with self.assertRaises(ValueError):
                jobs.enqueue_loeschen("Qwen4", False, True, False, "")

    def test_ohne_schreibrecht_nur_ergebnisse(self):
        with mock.patch.object(jobs, "import_schreibbar", return_value={"ok": False, "datei": "", "grund": "ro"}):
            with self.assertRaises(ValueError):
                jobs.enqueue_loeschen("Qwen4", True, False, False, "")
            jobs.enqueue_loeschen("Qwen4", False, True, False, "")


class PapierkorbApiTest(unittest.TestCase):
    def test_nur_bekannte_ordner(self):
        with mock.patch.object(L, "papierkorb_liste", return_value=[{"ordner": "20261214-1-Q"}]), \
                mock.patch.object(L, "wiederherstellen", return_value=[]) as w:
            with self.assertRaises(ValueError):
                jobs.papierkorb_wiederherstellen("../../etc")
            jobs.papierkorb_wiederherstellen("20261214-1-Q")
            self.assertTrue(w.called)


class SeiteTest(unittest.TestCase):
    def test_karte_hat_loeschknopf_und_papierkorb(self):
        with mock.patch.object(L, "papierkorb_liste", return_value=[
                {"ordner": "20261214-1-Q", "model": "Alt<b>", "zeit": 0,
                 "umfang": {"laeufe": 2, "zeilen": 3, "bewertungen": 1, "dateien": 4}}]):
            h = modelle_page.page([])
        self.assertIn("class=loeschen", h)
        self.assertIn("id=loeschdialog", h)
        self.assertIn("Papierkorb", h)
        self.assertIn("Alt&lt;b&gt;", h)
        self.assertIn('data-ordner="20261214-1-Q"', h)


if __name__ == "__main__":
    unittest.main()
