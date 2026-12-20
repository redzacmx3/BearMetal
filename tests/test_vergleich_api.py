"""Stufe 3: Vergleich einreihen, übernehmen, Reste beim Start."""
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from bearmetal_lib import jobs, vergleich

INI = "[*]\nctx-size = 8192\n\n[Qwen4]\nhf = a/b:Q4\nubatch-size = 2048\nbatch-size = 2048\nctx-size = 65536\n"
PRESET = {"hf": "a/b:Q4", "ubatch-size": "2048", "batch-size": "2048", "ctx-size": "65536"}


def schreibe_bericht(results, model="Qwen4", sieger=None, varianten=None, einstellung="ubatch",
                     ordner="20261220-1200-Qwen4") -> str:
    """vergleich.json wie vom Befehl „vergleichen“; gibt den Ordnernamen zurück."""
    d = pathlib.Path(results) / "vergleich" / ordner
    d.mkdir(parents=True, exist_ok=True)
    (d / "vergleich.json").write_text(json.dumps({
        "model": model, "einstellung": einstellung, "backends": ["vulkan"], "start": 1, "ende": 2,
        "gestoppt": False, "sieger": sieger or {"nr": None, "grund": "Kein klarer Sieger"},
        "varianten": varianten or [{"nr": 0, "werte": {}, "ergebnisse": {}}]}), "utf-8")
    return ordner


class Einreihen(unittest.TestCase):
    def setUp(self):
        self.results = pathlib.Path(tempfile.mkdtemp())
        self.st = {"jobs": []}

        def einreihen(argv, name):
            self.st["jobs"].append({"argv": argv, "name": name, "status": "wartet"})
            return {"name": name, "befehl": " ".join(argv)}
        for p in (mock.patch.object(jobs, "import_schreibbar", return_value={"ok": True, "datei": "", "grund": ""}),
                  mock.patch.object(jobs, "_einreihen", side_effect=einreihen),
                  mock.patch.object(jobs, "_load", side_effect=lambda: self.st),
                  mock.patch.object(vergleich, "RESULTS", self.results),
                  mock.patch("bearmetal_lib.modellinfo.preset_von", return_value=(PRESET, True))):
            p.start()
            self.addCleanup(p.stop)

    def test_nur_eigener_eintrag(self):
        with mock.patch("bearmetal_lib.modellinfo.preset_von", return_value=({}, False)), \
                self.assertRaises(ValueError):
            jobs.enqueue_vergleich("unsloth/x:Q4", "ubatch", ["1024"], ["vulkan"], False)

    def test_ein_vergleich_je_modell(self):
        jobs.enqueue_vergleich("Qwen4", "ubatch", ["1024"], ["vulkan"], False)
        with self.assertRaises(ValueError):
            jobs.enqueue_vergleich("Qwen4", "kv", ["f16"], ["vulkan"], False)

    def test_argv(self):
        j = jobs.enqueue_vergleich("Qwen4", "kv", ["f16"], ["vulkan", "rocm"], True)
        self.assertEqual(self.st["jobs"][-1]["argv"],
                         ["vergleichen", "--model=Qwen4", "--einstellung=kv", "--werte", "f16",
                          "--backends", "vulkan", "rocm", "--code"])
        self.assertEqual(j["befehl"].split()[0], "vergleichen")

    def test_code_nur_bei_qualitaet(self):
        jobs.enqueue_vergleich("Qwen4", "ubatch", ["1024"], ["vulkan"], True)
        self.assertNotIn("--code", self.st["jobs"][-1]["argv"])

    def test_ungueltige_werte_und_backends(self):
        for args in (("Qwen4", "ubatch", ["viel"], ["vulkan"], False),
                     ("Qwen4", "ubatch", ["1024"], ["cuda"], False),
                     ("Qwen4", "ubatch", ["1024"], [], False)):
            with self.assertRaises(ValueError):
                jobs.enqueue_vergleich(*args)

    def test_nicht_schreibbar(self):
        with mock.patch.object(jobs, "import_schreibbar", return_value={"ok": False, "grund": "nur lesbar"}), \
                self.assertRaises(ValueError):
            jobs.enqueue_vergleich("Qwen4", "ubatch", ["1024"], ["vulkan"], False)

    def test_uebernehmen_werte_aus_bericht(self):
        ordner = schreibe_bericht(self.results, sieger={"nr": 1, "grund": "x"}, varianten=[
            {"nr": 0, "werte": {}}, {"nr": 1, "werte": {"ubatch-size": "1024", "batch-size": "1024"}}])
        j = jobs.enqueue_vergleich_uebernehmen(ordner)
        self.assertIn("--setzen=ubatch-size=1024", j["befehl"])
        self.assertEqual(self.st["jobs"][-1]["argv"][:2], ["anpassen", "--model=Qwen4"])

    def test_uebernehmen_ohne_sieger_oder_fremder_pfad(self):
        ordner = schreibe_bericht(self.results, sieger={"nr": None}, varianten=[{"nr": 0, "werte": {}}])
        with self.assertRaises(ValueError):
            jobs.enqueue_vergleich_uebernehmen(ordner)
        for falsch in ("../modelle", "20261220-1200-x/../../jobs", "fehlt"):
            with self.assertRaises(ValueError):
                jobs.enqueue_vergleich_uebernehmen(falsch)

    def test_uebernehmen_zeile_entfernen_geht_nicht(self):
        ordner = schreibe_bericht(self.results, einstellung="mtp", sieger={"nr": 1, "grund": "x"}, varianten=[
            {"nr": 0, "werte": {}}, {"nr": 1, "werte": {"spec-type": None, "spec-draft-n-max": None}}])
        with self.assertRaises(ValueError) as cm:
            jobs.enqueue_vergleich_uebernehmen(ordner)
        self.assertIn("von Hand", str(cm.exception))

    def test_liste_neueste_zuerst(self):
        schreibe_bericht(self.results, ordner="20261219-1000-Qwen4")
        schreibe_bericht(self.results, ordner="20261220-0900-Qwen4")
        schreibe_bericht(self.results, model="Andere", ordner="20261220-1000-Andere")
        self.assertEqual([b["ordner"] for b in vergleich.liste("Qwen4")],
                         ["20261220-0900-Qwen4", "20261219-1000-Qwen4"])
        self.assertEqual(len(vergleich.liste()), 3)


class Reste(unittest.TestCase):
    def setUp(self):
        d = pathlib.Path(tempfile.mkdtemp())
        self.ini = d / "models.ini"
        self.st = {"jobs": []}
        for p in (mock.patch("bearmetal_lib.modellinfo.presets", return_value=({}, {}, self.ini)),
                  mock.patch.object(jobs, "_load", side_effect=lambda: self.st),
                  mock.patch.object(jobs, "_einreihen",
                                    side_effect=lambda a, n: self.st["jobs"].append({"argv": a, "status": "wartet"}))):
            p.start()
            self.addCleanup(p.stop)

    def test_reste_beim_start_eingereiht(self):
        self.ini.write_text(INI + "\n[Qwen4 · Test 1]\nhf = a/b:Q4\n", "utf-8")
        jobs.reste_pruefen()
        self.assertEqual(self.st["jobs"][-1]["argv"], ["vergleichen", "--aufraeumen"])
        jobs.reste_pruefen()  # nicht doppelt
        self.assertEqual(len(self.st["jobs"]), 1)

    def test_ohne_reste_nichts(self):
        self.ini.write_text(INI, "utf-8")
        jobs.reste_pruefen()
        self.assertEqual(self.st["jobs"], [])


class ErgebnisLink(unittest.TestCase):
    def test_link_mit_modellname(self):
        d = pathlib.Path(tempfile.mkdtemp())
        (d / "j.log").write_text("Ausgabe\nBericht: results/vergleich/20261220-1200-Qwen4/\n", "utf-8")
        with mock.patch.object(jobs, "JOBS", d):
            self.assertEqual(jobs._ergebnis({"log": "j.log"}), "/vergleich/20261220-1200-Qwen4/index.html")


class KontextPasst(unittest.TestCase):
    def test_kleiner_immer_groesser_nur_mit_hochrechnung(self):
        m = {"vram": {"vulkan": {65536: 20.0, 131072: 22.0}}}
        with mock.patch("bearmetal_lib.modellinfo._messungen", return_value=m), \
                mock.patch("bearmetal_lib.modellinfo._vram_gesamt", return_value=32.0):
            self.assertEqual(vergleich.ctx_passt("Q", [32768, 262144, 2097152], 65536), [32768, 262144])
        with mock.patch("bearmetal_lib.modellinfo._messungen", return_value={"vram": {}}), \
                mock.patch("bearmetal_lib.modellinfo._vram_gesamt", return_value=32.0):
            self.assertEqual(vergleich.ctx_passt("Q", [32768, 131072], 65536), [32768])


if __name__ == "__main__":
    unittest.main()
