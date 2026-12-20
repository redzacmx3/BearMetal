"""Befunde aus dem Abschlussreview von Stufe 3."""
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from bearmetal_lib import jobs, vergleich as V
from tests.test_vergleich_job import Job, _wert


def m(**k):
    w = {"gen": 40.0, "pp": 900.0, "antwort_s": 10.0, "vram_gb": 20.0, "energie_wh": 3.0, "ctx": 65536,
         "sterne": None, "sterne_pm": None, "fehler": [], "abgebrochen": None}
    w.update(k)
    return w


class Befunde(unittest.TestCase):
    def test_c1_disziplinfehler_ist_kein_abbruch(self):
        s = {"errors": ["vision: HTTP Error 400"], "gen": {"tg_tok_s": 40}, "vram_peak_mib": 20000}
        w = V.messwerte(s, None, 32.0)
        self.assertIsNone(w["abgebrochen"])
        self.assertEqual(w["fehler"], ["vision: HTTP Error 400"])

    def test_i2_ctx_nur_mit_allen_backends(self):
        erg = {0: {"vulkan": m(ctx=65536), "rocm": m(ctx=65536)},
               1: {"vulkan": m(ctx=131072)}}  # rocm nie gemessen (Stopp)
        s = V.sieger("ctx", erg, 32.0, backends=["vulkan", "rocm"])
        self.assertIsNone(s["nr"])

    def test_i2_ctx_nach_eingestelltem_wert(self):
        erg = {0: {"vulkan": m(ctx=None)}, 1: {"vulkan": m(ctx=None)}, 2: {"vulkan": m(ctx=None)}}
        s = V.sieger("ctx", erg, 32.0, backends=["vulkan"], ctx_werte={0: 65536, 1: 131072, 2: 32768})
        self.assertEqual(s["nr"], 1)
        self.assertIn("131072", s["grund"])

    def test_i2_referenz_unvollstaendig_kein_sieger(self):
        erg = {0: {"vulkan": m(pp=900.0)}, 1: {"vulkan": m(pp=1500.0), "rocm": m(pp=1500.0)}}
        self.assertIsNone(V.sieger("ubatch", erg, 32.0, backends=["vulkan", "rocm"])["nr"])

    def test_m1_referenz_null_kein_absturz(self):
        erg = {0: {"vulkan": m(pp=0.0)}, 1: {"vulkan": m(pp=1500.0)}}
        s = V.sieger("ubatch", erg, 32.0)
        self.assertIsNone(s["nr"])


class JobBefunde(Job):
    def test_c1_parcours_ohne_vision(self):
        V.main(["--model=Qwen4", "--einstellung=ubatch", "--werte", "1024", "--backends", "vulkan"])
        argv = self.teil.call_args_list[0].args[1]
        self.assertEqual(argv[argv.index("--only") + 1:argv.index("--only") + 6],
                         ["chat", "pp4096", "pp16384", "agent", "gen"])

    def test_i1_alte_testeintraege_vorher_entfernt(self):
        self.ini.write_text(self.ini.read_text("utf-8") + "\n[Qwen4 · Test 1]\nhf = a/b:Q4\n", "utf-8")
        V.main(["--model=Qwen4", "--einstellung=ubatch", "--werte", "1024", "--backends", "vulkan"])
        text = self.ini.read_text("utf-8")
        self.assertNotIn("· Test", text)

    def test_m11_zweiter_stopp_beim_aufraeumen(self):
        echt = V._entfernen
        n = []

        def stopp_beim_ersten(ini, name):
            if not n:
                n.append(1)
                raise KeyboardInterrupt()
            return echt(ini, name)

        def erst_stopp(art, argv, grenze):
            if "Test" in _wert(argv, "--models"):
                raise KeyboardInterrupt()
            return self._teillauf(art, argv, grenze)
        self.teil.side_effect = erst_stopp
        with mock.patch.object(V, "_entfernen", side_effect=stopp_beim_ersten), \
                self.assertRaises((KeyboardInterrupt, SystemExit)):
            V.main(["--model=Qwen4", "--einstellung=ubatch", "--werte", "1024", "--backends", "vulkan"])
        self.assertNotIn("· Test", self.ini.read_text("utf-8"))
        self.assertTrue(self._bericht()["gestoppt"])
        self.assertGreaterEqual(self.neu.call_count, 2)


class Reste(unittest.TestCase):
    def test_i1_veralteter_laeuft_status_blockiert_nicht(self):
        d = pathlib.Path(tempfile.mkdtemp())
        ini = d / "models.ini"
        ini.write_text("[Qwen4]\nhf = a\n\n[Qwen4 · Test 1]\nhf = a\n", "utf-8")
        st = {"jobs": [{"id": "x", "argv": ["vergleichen", "--model=Qwen4"], "status": "läuft", "pid": None}]}
        neu = []
        with mock.patch("bearmetal_lib.modellinfo.presets", return_value=({}, {}, ini)), \
                mock.patch.object(jobs, "_load", return_value=st), \
                mock.patch.object(jobs, "_einreihen", side_effect=lambda a, n: neu.append(a)):
            jobs.reste_pruefen()
        self.assertEqual(neu, [["vergleichen", "--aufraeumen"]])


if __name__ == "__main__":
    unittest.main()
