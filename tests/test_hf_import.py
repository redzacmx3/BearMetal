import unittest
from unittest import mock

from bearmetal_lib import hf_import

GB = 10 ** 9
REPO = {"siblings": [
    {"rfilename": "M-UD-Q4_K_XL.gguf", "size": 18 * GB},
    {"rfilename": "Q8_0/M-Q8_0-00001-of-00002.gguf", "size": 20 * GB},
    {"rfilename": "Q8_0/M-Q8_0-00002-of-00002.gguf", "size": 15 * GB},
    {"rfilename": "M-Q4_K_M.gguf", "size": 17 * GB},
    {"rfilename": "mmproj-F16.gguf", "size": 1 * GB},
    {"rfilename": "mtp-M.gguf", "size": GB // 2},
    {"rfilename": "README.md", "size": 100}]}


def hole(url, als_json=True):
    if "/api/models/" in url:
        return REPO
    if "README" in url:
        return "Use temperature=1.0, top_p=0.95 and top_k=64."
    return [{"id": "a/M-GGUF", "downloads": 10}, {"id": "unsloth/M-GGUF", "downloads": 9}]


class HfLesenTest(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.object(hf_import.modellinfo, "_hole", side_effect=hole)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_quants_fasst_teile_zusammen(self):
        q = {x["quant"]: x for x in hf_import.quantisierungen("unsloth/M-GGUF")["quants"]}
        self.assertEqual(set(q), {"UD-Q4_K_XL", "Q8_0", "Q4_K_M"})
        self.assertAlmostEqual(q["Q8_0"]["gb"], 35.0)
        self.assertIs(q["Q8_0"]["passt"], False)
        self.assertIs(q["Q4_K_M"]["passt"], True)

    def test_standard_ist_ud_q4_k_xl(self):
        r = hf_import.quantisierungen("unsloth/M-GGUF")
        self.assertEqual([x["quant"] for x in r["quants"] if x["standard"]], ["UD-Q4_K_XL"])
        self.assertTrue(r["mmproj"])
        self.assertTrue(r["mtp"])

    def test_vorschlag_name_kollision(self):
        v = hf_import.vorschlag("unsloth/M-GGUF", "UD-Q4_K_XL", ["M"])
        self.assertEqual(v["name"], "M - 2")
        self.assertEqual(v["zeilen"]["hf"], "unsloth/M-GGUF:UD-Q4_K_XL")
        self.assertEqual(v["zeilen"]["spec-type"], "draft-mtp")
        self.assertEqual(v["zeilen"]["temp"], "1.0")
        self.assertEqual(v["zeilen"]["top-k"], "64")

    def test_suche_bevorzugt_bekannte(self):
        self.assertEqual(hf_import.suche("M")[0]["repo"], "unsloth/M-GGUF")

    def test_hf_fehler_meldung(self):
        with mock.patch.object(hf_import.modellinfo, "_hole", side_effect=OSError("weg")):
            with self.assertRaisesRegex(ValueError, "Hugging Face nicht erreichbar"):
                hf_import.suche("M")


if __name__ == "__main__":
    unittest.main()


class HfSchreibenTest(unittest.TestCase):
    def setUp(self):
        import pathlib
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.ini = pathlib.Path(self.tmp.name) / "models.ini"
        self.alt = "[*]\nctx-size = 8192\n\n[Qwen4]\nmodel = /m/q.gguf\n"
        self.ini.write_bytes(self.alt.encode())

    def tearDown(self):
        self.tmp.cleanup()

    def test_pruefen_lehnt_doppelt_ab(self):
        with self.assertRaisesRegex(ValueError, "gibt es schon"):
            hf_import.pruefen("[qwen4]\nhf = a/b:Q4\n", ["Qwen4"])

    def test_pruefen_lehnt_zweiten_abschnitt_ab(self):
        with self.assertRaisesRegex(ValueError, "genau einen Abschnitt"):
            hf_import.pruefen("[Neu]\nhf = a/b:Q4\n[Zwei]\nhf = c/d:Q4\n", [])

    def test_pruefen_lehnt_kaputten_schluessel_ab(self):
        with self.assertRaisesRegex(ValueError, "Zeile"):
            hf_import.pruefen("[Neu]\nhf = a/b:Q4\nfoo bar\n", [])

    def test_pruefen_gibt_namen(self):
        self.assertEqual(hf_import.pruefen("[Neu Modell]\nhf = a/b:Q4\n# Kommentar\nctx-size = 4096\n", ["Qwen4"]),
                         "Neu Modell")

    def test_anhaengen_sichert_und_haengt_an(self):
        bak = hf_import.anhaengen(self.ini, "[Neu]\nhf = a/b:Q4\n")
        self.assertEqual(bak.read_bytes(), self.alt.encode())
        self.assertTrue(bak.name.startswith("models.ini.bak-"))
        neu = self.ini.read_text(encoding="utf-8")
        self.assertTrue(neu.startswith(self.alt))
        self.assertTrue(neu.endswith("[Neu]\nhf = a/b:Q4\n"))

    def test_main_rollt_zurueck(self):
        entwurf = pathlib_entwurf(self.tmp.name, "[Neu]\nhf = a/b:Q4\n")
        with mock.patch.object(hf_import, "_ini_pfad", return_value=self.ini), \
                mock.patch.object(hf_import, "_compose_args", return_value=object()), \
                mock.patch.object(hf_import, "_neu_starten") as neu, \
                mock.patch.object(hf_import, "_live", return_value=["Qwen4"]), \
                mock.patch.object(hf_import, "WARTEN_S", 0):
            with self.assertRaises(SystemExit) as e:
                hf_import.main(["--datei", str(entwurf)])
        self.assertEqual(e.exception.code, 1)
        self.assertEqual(self.ini.read_bytes(), self.alt.encode())
        self.assertEqual(neu.call_count, 2)

    def test_main_erfolg(self):
        entwurf = pathlib_entwurf(self.tmp.name, "[Neu]\nhf = a/b:Q4\n")
        with mock.patch.object(hf_import, "_ini_pfad", return_value=self.ini), \
                mock.patch.object(hf_import, "_compose_args", return_value=object()), \
                mock.patch.object(hf_import, "_neu_starten"), \
                mock.patch.object(hf_import, "_live", return_value=["Qwen4", "Neu"]):
            hf_import.main(["--datei", str(entwurf)])
        self.assertIn("[Neu]", self.ini.read_text(encoding="utf-8"))


def pathlib_entwurf(ordner, text):
    import pathlib
    p = pathlib.Path(ordner) / "entwurf.ini"
    p.write_text(text, encoding="utf-8")
    return p
