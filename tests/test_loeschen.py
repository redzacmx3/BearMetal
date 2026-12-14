import csv
import json
import pathlib
import tempfile
import unittest

from bearmetal_lib import loeschen as L

INI = ("[*]\r\nctx-size = 8192\r\n\r\n"
       "[Qwen4]\r\nmodel = /m/q4.gguf\r\n\r\n"
       "# Nanbeige mit Thinking\r\n[Nanbeige]\r\nhf = b/n:Q4\r\ntemp = 0.6\r\n\r\n"
       "; schnelle Variante\r\n[Qwen4 - Fast]\r\nmodel = /m/q4.gguf\r\nreasoning = off\r\n")


class AbschnittEntfernen(unittest.TestCase):
    def test_mitte_mit_kommentar(self):
        neu = L.abschnitt_entfernen(INI, "Nanbeige")
        self.assertNotIn("Nanbeige", neu)
        self.assertIn("[Qwen4]\r\nmodel = /m/q4.gguf\r\n\r\n; schnelle Variante\r\n[Qwen4 - Fast]", neu)
        self.assertNotIn("\r\n\r\n\r\n", neu)

    def test_letzter_und_erster(self):
        neu = L.abschnitt_entfernen(INI, "Qwen4 - Fast")
        self.assertTrue(neu.endswith("temp = 0.6\r\n"))
        self.assertNotIn("schnelle Variante", neu)
        neu = L.abschnitt_entfernen(INI, "Qwen4")
        self.assertIn("ctx-size = 8192\r\n\r\n# Nanbeige mit Thinking\r\n[Nanbeige]", neu)
        self.assertIn("[Qwen4 - Fast]", neu)

    def test_unbekannt_und_stern(self):
        with self.assertRaises(ValueError):
            L.abschnitt_entfernen(INI, "Gibtsnicht")
        with self.assertRaises(ValueError):
            L.abschnitt_entfernen(INI, "*")


def _lauf(base, art, name):
    d = base / art / name
    d.mkdir(parents=True)
    return d


def baue_ergebnisse(base: pathlib.Path):
    d = _lauf(base, "lachsfang", "20261214-1532")
    (d / "results.json").write_text(json.dumps(
        [{"model": "Qwen4 - Fast", "backend": "vulkan"}, {"model": "Qwen4", "backend": "vulkan"}]), "utf-8")
    (d / "ratings.json").write_text(json.dumps({"Qwen4 - Fast|vulkan": 4, "Qwen4|vulkan": 5}), "utf-8")
    with open(d / "results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["backend", "model", "tg"])
        w.writeheader()
        w.writerow({"backend": "vulkan", "model": "Qwen4 - Fast", "tg": "80"})
        w.writerow({"backend": "vulkan", "model": "Qwen4", "tg": "90"})
    (d / "vulkan").mkdir()
    for n in ("Qwen4_-_Fast.md", "Qwen4_-_Fast.html", "Qwen4.md"):
        (d / "vulkan" / n).write_text("x", "utf-8")
    (d / "vs_Qwen4_-_Fast.html").write_text("x", "utf-8")
    (d / "vs_Qwen4.html").write_text("x", "utf-8")
    (d / "index.html").write_text("x", "utf-8")
    a = _lauf(base, "aufgaben", "20261214-0937")
    (a / "results.json").write_text(json.dumps([{"model": "Qwen4", "aufgabe": "code"}]), "utf-8")
    (a / "antworten" / "vulkan" / "Qwen4_-_Fast").mkdir(parents=True)
    (a / "antworten" / "vulkan" / "Qwen4_-_Fast" / "c-1.md").write_text("x", "utf-8")
    k = _lauf(base, "korrektheit", "20261214-1123")
    (k / "summary.json").write_text(json.dumps([{"model": "Qwen4 - Fast", "kv": "f16"}]), "utf-8")
    (k / "logs").mkdir()
    for n in ("Qwen4_-_Fast_vulkan_f16.log", "Qwen4_vulkan_f16.log"):
        (k / "logs" / n).write_text("x", "utf-8")
    return d


class Ergebnisse(unittest.TestCase):
    def setUp(self):
        self.base = pathlib.Path(tempfile.mkdtemp())
        self.lauf = baue_ergebnisse(self.base)

    def test_findet_nur_dieses_modell(self):
        t = L.ergebnisse("Qwen4 - Fast", self.base)
        pfade = {x["pfad"].relative_to(self.base).as_posix(): x for x in t}
        self.assertEqual(pfade["lachsfang/20261214-1532/results.json"]["anzahl"], 1)
        self.assertEqual(pfade["lachsfang/20261214-1532/ratings.json"]["art"], "bewertungen")
        self.assertEqual(pfade["lachsfang/20261214-1532/results.csv"]["anzahl"], 1)
        for p in ("lachsfang/20261214-1532/vulkan/Qwen4_-_Fast.md", "lachsfang/20261214-1532/vulkan/Qwen4_-_Fast.html",
                  "lachsfang/20261214-1532/vs_Qwen4_-_Fast.html", "aufgaben/20261214-0937/antworten/vulkan/Qwen4_-_Fast",
                  "korrektheit/20261214-1123/summary.json", "korrektheit/20261214-1123/logs/Qwen4_-_Fast_vulkan_f16.log"):
            self.assertIn(p, pfade)
        for p in ("lachsfang/20261214-1532/vulkan/Qwen4.md", "lachsfang/20261214-1532/vs_Qwen4.html",
                  "lachsfang/20261214-1532/index.html", "aufgaben/20261214-0937/results.json",
                  "korrektheit/20261214-1123/logs/Qwen4_vulkan_f16.log"):
            self.assertNotIn(p, pfade)

    def test_umfang(self):
        u = L.umfang(L.ergebnisse("Qwen4 - Fast", self.base))
        self.assertEqual(u, {"laeufe": 3, "zeilen": 3, "bewertungen": 1, "dateien": 5})


if __name__ == "__main__":
    unittest.main()


from bearmetal_lib import korrektheit as K


class _Info:
    to_host = K.ContainerInfo.to_host
    to_container = K.ContainerInfo.to_container

    def __init__(self, wurzel, cache):
        self.mounts = [(wurzel.as_posix(), wurzel.as_posix())]
        self.env = {"LLAMA_CACHE": cache.as_posix()}


def _symlinks_gehen():
    d = pathlib.Path(tempfile.mkdtemp())
    try:
        (d / "b").write_text("x")
        os.symlink("b", d / "l")
        return True
    except OSError:
        return False


import os  # noqa: E402


class Modelldateien(unittest.TestCase):
    def setUp(self):
        self.w = pathlib.Path(tempfile.mkdtemp())
        g = self.w / "gguf" / "Qwen4"
        g.mkdir(parents=True)
        for n in ("Qwen4-00001-of-00002.gguf", "Qwen4-00002-of-00002.gguf"):
            (g / n).write_bytes(b"x" * 1000)
        (g / "mmproj-F16.gguf").write_bytes(b"x")
        (self.w / "gguf" / "solo.gguf").write_bytes(b"x" * 500)
        self.cache = self.w / "hf_cache"
        self.cache.mkdir()
        erst = (g / "Qwen4-00001-of-00002.gguf").as_posix()
        self.presets = {"Qwen4": {"model": erst}, "Qwen4 - Fast": {"model": erst},
                        "Solo": {"model": (self.w / "gguf" / "solo.gguf").as_posix()},
                        "Weg": {"model": (self.w / "gguf" / "fehlt.gguf").as_posix()}}
        self.info = _Info(self.w, self.cache)

    def test_split_teile_und_mitbenutzer(self):
        d = L.modelldateien("Qwen4", self.presets, {}, [], self.info)
        self.assertEqual(sorted(p.name for p in d["dateien"]),
                         ["Qwen4-00001-of-00002.gguf", "Qwen4-00002-of-00002.gguf"])
        self.assertAlmostEqual(d["gb"], 2000 / 1e9)
        self.assertEqual(d["mitbenutzer"], ["Qwen4 - Fast"])
        self.assertFalse(d["hf_cache"])

    def test_einzeln_und_fehlend(self):
        self.assertEqual(L.modelldateien("Solo", self.presets, {}, [], self.info)["mitbenutzer"], [])
        self.assertEqual(L.modelldateien("Weg", self.presets, {}, [], self.info)["dateien"], [])

    @unittest.skipUnless(_symlinks_gehen(), "Symlinks nicht möglich (Windows ohne Recht)")
    def test_hf_cache_mit_cache_eintrag(self):
        repo = self.cache / "models--b--N-GGUF"
        (repo / "blobs").mkdir(parents=True)
        (repo / "blobs" / "abc").write_bytes(b"x" * 300)
        (repo / "blobs" / "mm").write_bytes(b"x")
        snap = repo / "snapshots" / "s1"
        snap.mkdir(parents=True)
        os.symlink("../../blobs/abc", snap / "N-Q4_K_M.gguf")
        os.symlink("../../blobs/mm", snap / "mmproj-N.gguf")
        p = {**self.presets, "Nanbeige": {"hf": "b/N-GGUF:Q4_K_M"}, "Nanbeige - Fast": {"hf": "b/N-GGUF:Q4_K_M"}}
        d = L.modelldateien("Nanbeige", p, {}, ["b/N-GGUF:Q4_K_M", "Qwen4"], self.info)
        self.assertTrue(d["hf_cache"])
        self.assertEqual(sorted(x.name for x in d["dateien"]), ["N-Q4_K_M.gguf", "abc"])
        self.assertEqual(d["mitbenutzer"], ["Nanbeige - Fast", "b/N-GGUF:Q4_K_M"])
        self.assertAlmostEqual(d["gb"], 300 / 1e9)


import time  # noqa: E402


class Papierkorb(unittest.TestCase):
    def setUp(self):
        self.base = pathlib.Path(tempfile.mkdtemp())
        self.lauf = baue_ergebnisse(self.base)
        self.korb = self.base / "papierkorb"

    def _weg(self):
        return L.in_papierkorb("Qwen4 - Fast", L.ergebnisse("Qwen4 - Fast", self.base), self.korb, self.base)

    def test_verschieben(self):
        ordner = self._weg()
        rows = json.loads((self.lauf / "results.json").read_text("utf-8"))
        self.assertEqual([r["model"] for r in rows], ["Qwen4"])
        self.assertEqual(json.loads((self.lauf / "ratings.json").read_text("utf-8")), {"Qwen4|vulkan": 5})
        self.assertNotIn("Qwen4 - Fast", (self.lauf / "results.csv").read_text("utf-8"))
        self.assertFalse((self.lauf / "vulkan" / "Qwen4_-_Fast.md").exists())
        self.assertTrue((self.lauf / "vulkan" / "Qwen4.md").exists())
        self.assertEqual(ordner.parent, self.korb)
        m = json.loads((ordner / "manifest.json").read_text("utf-8"))
        self.assertEqual(m["model"], "Qwen4 - Fast")
        self.assertEqual(m["umfang"]["dateien"], 5)
        self.assertEqual(L.papierkorb_liste(self.korb)[0]["ordner"], ordner.name)
        self.assertIsNone(L.ergebnisse("Qwen4 - Fast", self.base) or None)

    def test_wiederherstellen_behaelt_neue_zeilen(self):
        ordner = self._weg()
        rows = json.loads((self.lauf / "results.json").read_text("utf-8"))
        rows.append({"model": "Gemma", "backend": "rocm"})
        (self.lauf / "results.json").write_text(json.dumps(rows), "utf-8")
        L.wiederherstellen(ordner, self.base)
        rows = json.loads((self.lauf / "results.json").read_text("utf-8"))
        self.assertEqual(sorted(r["model"] for r in rows), ["Gemma", "Qwen4", "Qwen4 - Fast"])
        self.assertEqual(json.loads((self.lauf / "ratings.json").read_text("utf-8"))["Qwen4 - Fast|vulkan"], 4)
        self.assertIn("Qwen4 - Fast", (self.lauf / "results.csv").read_text("utf-8"))
        self.assertTrue((self.lauf / "vulkan" / "Qwen4_-_Fast.md").exists())
        self.assertTrue((self.base / "aufgaben/20261214-0937/antworten/vulkan/Qwen4_-_Fast/c-1.md").exists())
        self.assertFalse(ordner.exists())
        self.assertEqual(L.umfang(L.ergebnisse("Qwen4 - Fast", self.base))["dateien"], 5)

    def test_aufraeumen_nach_30_tagen(self):
        alt, neu = self._weg(), None
        m = json.loads((alt / "manifest.json").read_text("utf-8"))
        m["zeit"] = time.time() - 31 * 86400
        (alt / "manifest.json").write_text(json.dumps(m), "utf-8")
        neu = L.in_papierkorb("Qwen4", L.ergebnisse("Qwen4", self.base), self.korb, self.base)
        self.assertEqual(L.aufraeumen(30, self.korb), 1)
        self.assertFalse(alt.exists())
        self.assertTrue(neu.exists())


from unittest import mock  # noqa: E402

from bearmetal_lib import common, hf_import as H, modelle  # noqa: E402

JOB_INI = "[*]\nctx-size = 8192\n\n[Qwen4]\nmodel = /models/q.gguf\n\n[Qwen4 - Fast]\nmodel = /models/q.gguf\n"


class Job(unittest.TestCase):
    def setUp(self):
        self.data = pathlib.Path(tempfile.mkdtemp())
        self.results = self.data / "results"
        self.results.mkdir()
        baue_ergebnisse(self.results)
        self.ini = self.data / "models.ini"
        self.ini.write_text(JOB_INI, "utf-8")
        self.neu = mock.Mock()
        self.patches = [mock.patch.dict(os.environ, {"BEARMETAL_MODELS_INI": str(self.ini)}),
                        mock.patch.object(L, "RESULTS", self.results),
                        mock.patch.object(common, "DATA", self.data),
                        mock.patch.object(H, "_compose_args", lambda c: "args"),
                        mock.patch.object(H, "_neu_starten", self.neu),
                        mock.patch.object(H, "WARTEN_S", 0),
                        mock.patch("time.sleep", lambda s: None)]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def test_erfolg(self):
        modelle.setzen("Qwen4 - Fast", False)
        with mock.patch.object(H, "_live", lambda port: ["Qwen4"]):
            L.main(["--model", "Qwen4 - Fast", "--ini", "--ergebnisse"])
        self.assertNotIn("Fast", self.ini.read_text("utf-8"))
        self.assertIn("[Qwen4]", self.ini.read_text("utf-8"))
        self.assertEqual(len(list(self.data.glob("models.ini.bak-*"))), 1)
        self.assertEqual(L.ergebnisse("Qwen4 - Fast", self.results), [])
        self.assertEqual(len(L.papierkorb_liste(self.results / "papierkorb")), 1)
        self.assertEqual(self.neu.call_count, 1)
        self.assertNotIn("Qwen4 - Fast", modelle._laden())

    def test_llama_kommt_nicht_hoch_nichts_geloescht(self):
        with mock.patch.object(H, "_live", lambda port: ["Qwen4", "Qwen4 - Fast"]):
            with self.assertRaises(SystemExit) as e:
                L.main(["--model", "Qwen4 - Fast", "--ini", "--ergebnisse"])
        self.assertEqual(e.exception.code, 1)
        self.assertEqual(self.ini.read_text("utf-8"), JOB_INI)
        self.assertEqual(L.umfang(L.ergebnisse("Qwen4 - Fast", self.results))["dateien"], 5)
        self.assertEqual(self.neu.call_count, 2)

    def test_nur_ergebnisse_ohne_neustart(self):
        with mock.patch.object(H, "_live", lambda port: ["Qwen4", "Qwen4 - Fast"]):
            L.main(["--model", "Qwen4 - Fast", "--ergebnisse"])
        self.assertEqual(self.ini.read_text("utf-8"), JOB_INI)
        self.assertEqual(self.neu.call_count, 0)
        self.assertEqual(L.ergebnisse("Qwen4 - Fast", self.results), [])

    def test_nichts_gewaehlt_oder_unbekannt(self):
        with self.assertRaises(SystemExit):
            L.main(["--model", "Qwen4 - Fast"])
        with mock.patch.object(H, "_live", lambda port: []), self.assertRaises(SystemExit):
            L.main(["--model", "Gibtsnicht", "--ini"])
        self.assertEqual(self.ini.read_text("utf-8"), JOB_INI)


class JobDatei(Job):
    def setUp(self):
        super().setUp()
        self.m = self.data / "gguf"
        self.m.mkdir()
        (self.m / "solo.gguf").write_bytes(b"x" * 10)
        self.ini.write_text(f"[*]\nctx-size = 8192\n\n[Solo]\nmodel = {(self.m / 'solo.gguf').as_posix()}\n", "utf-8")
        p = mock.patch.dict(os.environ, {"BEARMETAL_MODELS_MAP": f"{self.data.as_posix()}={self.data.as_posix()}"})
        p.start()
        self.addCleanup(p.stop)

    def test_datei_fehlt(self):
        (self.m / "solo.gguf").unlink()
        with mock.patch.object(H, "_live", lambda port: ["Solo"]), self.assertRaises(SystemExit):
            L.main(["--model", "Solo", "--ini", "--datei"])
        self.assertIn("[Solo]", self.ini.read_text("utf-8"))
        self.assertEqual(self.neu.call_count, 0)

    # geerbte Tests passen nicht zu dieser models.ini
    test_erfolg = test_llama_kommt_nicht_hoch_nichts_geloescht = test_nur_ergebnisse_ohne_neustart = None
    test_nichts_gewaehlt_oder_unbekannt = None


class CacheLoeschen(unittest.TestCase):
    @unittest.skipUnless(_symlinks_gehen(), "Symlinks nicht möglich (Windows ohne Recht)")
    def test_repo_ordner_weg_wenn_leer(self):
        repo = pathlib.Path(tempfile.mkdtemp()) / "models--b--N"
        (repo / "blobs").mkdir(parents=True)
        (repo / "blobs" / "abc").write_bytes(b"x")
        snap = repo / "snapshots" / "s1"
        snap.mkdir(parents=True)
        os.symlink("../../blobs/abc", snap / "N.gguf")
        L._dateien_loeschen([snap / "N.gguf", repo / "blobs" / "abc"])
        self.assertFalse(repo.exists())


class ReviewFixes(unittest.TestCase):
    def setUp(self):
        self.base = pathlib.Path(tempfile.mkdtemp())
        self.lauf = baue_ergebnisse(self.base)
        self.korb = self.base / "papierkorb"

    def _rows(self):
        return [r["model"] for r in json.loads((self.lauf / "results.json").read_text("utf-8"))]

    def test_abbruch_mitten_im_verschieben_verliert_nichts(self):
        orig = L._csv_schreiben

        def kaputt(*a):
            orig(*a)
            raise KeyboardInterrupt
        with mock.patch.object(L, "_csv_schreiben", kaputt), self.assertRaises(KeyboardInterrupt):
            L.in_papierkorb("Qwen4 - Fast", L.ergebnisse("Qwen4 - Fast", self.base), self.korb, self.base)
        ordner = next(self.korb.iterdir())
        L.wiederherstellen(ordner, self.base)
        self.assertIn("Qwen4 - Fast", (self.lauf / "results.csv").read_text("utf-8"))
        self.assertEqual(L.umfang(L.ergebnisse("Qwen4 - Fast", self.base))["dateien"], 5)

    def test_wiederherstellen_zweimal_ohne_doppelte_zeilen(self):
        ordner = L.in_papierkorb("Qwen4 - Fast", L.ergebnisse("Qwen4 - Fast", self.base), self.korb, self.base)
        import shutil
        orig, n = shutil.move, []

        def einmal_kaputt(a, b):
            if not n:
                n.append(1)
                raise OSError("Platte voll")
            return orig(a, b)
        with mock.patch("shutil.move", einmal_kaputt), self.assertRaises(OSError):
            L.wiederherstellen(ordner, self.base)
        L.wiederherstellen(ordner, self.base)
        self.assertEqual(sorted(self._rows()), ["Qwen4", "Qwen4 - Fast"])
        self.assertEqual((self.lauf / "results.csv").read_text("utf-8").count("Qwen4 - Fast"), 1)

    def test_uebersprungene_datei_bleibt_im_papierkorb(self):
        ordner = L.in_papierkorb("Qwen4 - Fast", L.ergebnisse("Qwen4 - Fast", self.base), self.korb, self.base)
        (self.lauf / "vulkan" / "Qwen4_-_Fast.md").write_text("neu", "utf-8")
        weg = L.wiederherstellen(ordner, self.base)
        self.assertEqual(weg, ["lachsfang/20261214-1532/vulkan/Qwen4_-_Fast.md"])
        self.assertTrue(ordner.exists())
        self.assertEqual(len(L.papierkorb_liste(self.korb)), 1)
        self.assertEqual((self.lauf / "vulkan" / "Qwen4_-_Fast.md").read_text("utf-8"), "neu")

    def test_gleicher_dateiname_anderes_modell(self):
        rows = json.loads((self.lauf / "results.json").read_text("utf-8")) + [{"model": "Qwen4/-/Fast"}]
        (self.lauf / "results.json").write_text(json.dumps(rows), "utf-8")
        t = L.ergebnisse("Qwen4 - Fast", self.base)
        self.assertEqual([x for x in t if x["art"] == "datei"], [])
        self.assertEqual(L.kollisionen("Qwen4 - Fast", self.base), ["Qwen4/-/Fast"])
        self.assertEqual(L.umfang(t)["zeilen"], 3)

    def test_modellname_wie_ordner(self):
        t = L.ergebnisse("vulkan", self.base)
        self.assertEqual([x for x in t if x["art"] == "datei"], [])


class JobDateiReview(JobDatei):
    test_datei_fehlt = None

    def test_kein_schreibrecht_nichts_geaendert(self):
        echt = os.access
        with mock.patch.object(H, "_live", lambda port: ["Solo"]), \
                mock.patch("os.access", lambda p, m: False if "gguf" in str(p) else echt(p, m)), \
                self.assertRaises(SystemExit):
            L.main(["--model", "Solo", "--ini", "--datei"])
        self.assertIn("[Solo]", self.ini.read_text("utf-8"))
        self.assertTrue((self.m / "solo.gguf").exists())
        self.assertEqual(self.neu.call_count, 0)

    def test_datei_ohne_eintrag_abgelehnt(self):
        with mock.patch.object(H, "_live", lambda port: ["Solo"]), self.assertRaises(SystemExit):
            L.main(["--model", "Solo", "--datei"])
        self.assertTrue((self.m / "solo.gguf").exists())

    def test_neustart_auch_mit_ini(self):
        with mock.patch.object(H, "_live", lambda port: ["x"]):
            L.main(["--model=Solo", "--ini", "--datei"])
        self.assertFalse((self.m / "solo.gguf").exists())
        self.assertEqual(self.neu.call_count, 2)
