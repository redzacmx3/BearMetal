"""Tests zu den Befunden des Reviews (Modelle-Reiter und Import)."""
import pathlib
import tempfile
import unittest
from unittest import mock

from bearmetal_lib import assistent, hf_import, jobs, modell_page, modelle


class ReviewTest(unittest.TestCase):
    def test_1_modellseite_rendert(self):
        h = modell_page.page("Qwen4")
        self.assertIn("Qwen4", h)

    def test_2_modellseite_kennt_ungetestete(self):
        self.assertNotIn("Modell unbekannt", modell_page.page("gemma-chat"))

    def test_3_steuerzeichen_abgelehnt(self):
        with self.assertRaisesRegex(ValueError, "Steuerzeichen"):
            hf_import.pruefen("[a]\nhf = x\r[Qwen4]\rmodel = /evil\r[*]\rhost = 0.0.0.0", [])

    def test_4_einrueckung_abgelehnt(self):
        with self.assertRaisesRegex(ValueError, "eingerückt"):
            hf_import.pruefen("[a]\nhf = x\n  model = /p\n", [])

    def test_5_rueckspielen_bei_systemexit(self):
        tmp = tempfile.TemporaryDirectory()
        ini = pathlib.Path(tmp.name) / "models.ini"
        ini.write_text("[Qwen4]\nmodel = /q\n", encoding="utf-8")
        alt = ini.read_bytes()
        e = pathlib.Path(tmp.name) / "e.ini"
        e.write_text("[Neu]\nhf = a/b:Q4\n", encoding="utf-8")
        aufrufe = []

        def start(args):
            aufrufe.append(1)
            if len(aufrufe) == 1:
                raise SystemExit("compose kaputt")
        with mock.patch.object(hf_import, "_ini_pfad", return_value=ini), \
                mock.patch.object(hf_import, "_compose_args", return_value=object()), \
                mock.patch.object(hf_import, "_neu_starten", side_effect=start), \
                mock.patch.object(hf_import, "_live", return_value=[]):
            with self.assertRaises(SystemExit) as ex:
                hf_import.main(["--datei", str(e)])
        self.assertEqual(ex.exception.code, 1)
        self.assertEqual(ini.read_bytes(), alt)
        self.assertEqual(len(aufrufe), 2)
        tmp.cleanup()

    def test_6_ini_namen_ueberlebt_fehlenden_container(self):
        with mock.patch("bearmetal_lib.modellinfo.presets", side_effect=RuntimeError("kein --models-preset")):
            self.assertEqual(modelle.ini_namen(), [])

    def test_7_alles_aus_heisst_nichts(self):
        with mock.patch.object(modelle, "ini_namen", return_value=["Qwen4"]), \
                mock.patch.object(modelle, "_laden", return_value={"Qwen4": False}):
            self.assertEqual(modelle.testauswahl(["Qwen4"]), [])
        with mock.patch.object(modelle, "ini_namen", return_value=[]):
            self.assertIsNone(modelle.testauswahl([]))

    def test_8_zwei_importe_eigene_dateien(self):
        with mock.patch.object(jobs, "import_schreibbar", return_value={"ok": True}), \
                mock.patch.object(jobs, "tick"), mock.patch.object(jobs, "live_models", return_value=[]):
            a = jobs.enqueue_import("[EinsX]\nhf = a/b:Q4\n", False)
            b = jobs.enqueue_import("[ZweiX]\nhf = c/d:Q4\n", False)
        fa, fb = (j["befehl"].split("--datei ")[1].split(" ")[0] for j in (a, b))
        self.assertNotEqual(fa, fb)
        self.assertIn("EinsX", pathlib.Path(fa).read_text(encoding="utf-8"))
        for j in (a, b):
            jobs.stop(j["id"])


if __name__ == "__main__":
    unittest.main()
