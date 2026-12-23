"""Stufe 3: der Befehl „vergleichen“ (models.ini, Teilläufe und Llama gemockt)."""
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from bearmetal_lib import aufgaben as A, common, hf_import as H, modellinfo, vergleich as V

INI = ("[*]\nctx-size = 8192\n\n[Qwen4]\nhf = a/b:Q4\nubatch-size = 2048\nbatch-size = 2048\n"
       "cache-type-k = q8_0\ncache-type-v = q8_0\n")


def _wert(argv, opt):
    return argv[argv.index(opt) + 1]


class Job(unittest.TestCase):
    def setUp(self):
        self.data = pathlib.Path(tempfile.mkdtemp())
        self.results = self.data / "results"
        self.results.mkdir()
        self.ini = self.data / "models.ini"
        self.ini.write_text(INI, "utf-8")
        self.neu = mock.Mock()
        self.warte = mock.Mock(return_value=True)
        self.aufrufe = []
        self.teil = mock.Mock(side_effect=self._teillauf)
        for p in (mock.patch.dict(os.environ, {"BEARMETAL_MODELS_INI": str(self.ini)}),
                  mock.patch.object(V, "RESULTS", self.results),
                  mock.patch.object(common, "DATA", self.data),
                  mock.patch.object(H, "_compose_args", lambda c: "args"),
                  mock.patch.object(H, "_neu_starten", self.neu),
                  mock.patch.object(H, "_warte_auf", self.warte),
                  mock.patch.object(V, "_teillauf", self.teil),
                  mock.patch.object(V, "bench_lock", lambda: None),
                  mock.patch.object(modellinfo, "_vram_gesamt", lambda: 32.0),
                  mock.patch("time.sleep", lambda s: None)):
            p.start()
            self.addCleanup(p.stop)

    def _teillauf(self, art, argv, grenze):
        """Schreibt, was parcours/aufgaben schreiben würden."""
        name, backend = _wert(argv, "--models"), _wert(argv, "--backends")
        out = pathlib.Path(_wert(argv, "--out")) / "20261220-1200"
        out.mkdir(parents=True, exist_ok=True)
        if art == "parcours":
            row = {"model": name, "backend": backend, "errors": [], "gen": {"tg_tok_s": 40},
                   "pp16384": {"pp_tok_s": 900}, "agent": {"total_s": 10}, "vram_peak_mib": 20000,
                   "energy_wh": 3, "ctx": 65536}
            (out / "summary.json").write_text(json.dumps([row]), "utf-8")
        else:
            rows = [{"model": name, "backend": backend, "bereich": "agent", "stars_auto": 4.5, "ci95": 0.2}]
            (out / "results.json").write_text(json.dumps(rows), "utf-8")
        return 0, False

    def _bericht(self):
        return json.loads(next(self.results.glob("vergleich/*/vergleich.json")).read_text("utf-8"))

    def test_ablauf_referenz_dann_varianten_ini_wie_vorher(self):
        vorher = self.ini.read_bytes()
        V.main(["--model=Qwen4", "--einstellung=ubatch", "--werte", "1024", "4096", "--backends", "vulkan"])
        self.assertEqual(self.ini.read_bytes(), vorher)
        j = self._bericht()
        self.assertEqual([v["nr"] for v in j["varianten"]], [0, 1, 2])
        namen = [_wert(c.args[1], "--models") for c in self.teil.call_args_list]
        self.assertEqual(namen, ["Qwen4", "Qwen4 · Test 1", "Qwen4 · Test 2"])
        self.assertEqual(j["varianten"][1]["ergebnisse"]["vulkan"]["gen"], 40)
        self.assertIn("nr", j["sieger"])
        self.assertTrue(next(self.results.glob("vergleich/*/index.html")).exists())

    def test_entwurf_wird_oefter_gemessen(self):
        self.ini.write_text(INI.replace("[Qwen4]", "[Qwen4]\nspec-type = draft-mtp", 1), "utf-8")
        for einst, wert, soll in (("draft-art", "probabilistic", "5"), ("ubatch", "1024", "3")):
            self.teil.reset_mock()
            V.main(["--model=Qwen4", f"--einstellung={einst}", "--werte", wert, "--backends", "vulkan"])
            self.assertEqual({_wert(c.args[1], "--runs") for c in self.teil.call_args_list}, {soll})

    def test_testeintrag_steht_waehrend_der_messung(self):
        gesehen = []
        alt = self._teillauf

        def schauen(art, argv, grenze):
            gesehen.append(self.ini.read_text("utf-8").count("· Test"))
            return alt(art, argv, grenze)
        self.teil.side_effect = schauen
        V.main(["--model=Qwen4", "--einstellung=ubatch", "--werte", "1024", "--backends", "vulkan"])
        self.assertEqual(gesehen, [0, 1])

    def test_qualitaet_startet_auch_aufgaben(self):
        V.main(["--model=Qwen4", "--einstellung=kv", "--werte", "f16", "--backends", "vulkan"])
        arten = [c.args[0] for c in self.teil.call_args_list]
        self.assertEqual(arten.count("aufgaben"), 2)
        aufg = next(c.args[1] for c in self.teil.call_args_list if c.args[0] == "aufgaben")
        self.assertNotIn("code", aufg)
        self.assertEqual(self._bericht()["varianten"][1]["ergebnisse"]["vulkan"]["sterne"], 4.5)

    def test_code_nur_mit_haekchen(self):
        V.main(["--model=Qwen4", "--einstellung=kv", "--werte", "f16", "--backends", "vulkan", "--code"])
        aufg = next(c.args[1] for c in self.teil.call_args_list if c.args[0] == "aufgaben")
        self.assertIn("code", aufg)

    def test_stopp_raeumt_auf(self):
        n = []

        def zweiter_stoppt(art, argv, grenze):
            n.append(1)
            if len(n) == 2:
                raise KeyboardInterrupt()
            return self._teillauf(art, argv, grenze)
        self.teil.side_effect = zweiter_stoppt
        vorher = self.ini.read_bytes()
        with self.assertRaises((KeyboardInterrupt, SystemExit)):
            V.main(["--model=Qwen4", "--einstellung=ubatch", "--werte", "1024", "--backends", "vulkan"])
        self.assertEqual(self.ini.read_bytes(), vorher)
        j = self._bericht()
        self.assertTrue(j["gestoppt"])
        self.assertIn("vulkan", j["varianten"][0]["ergebnisse"])

    def test_variante_laedt_nicht_naechste_laeuft(self):
        self.warte.side_effect = [False, True]
        V.main(["--model=Qwen4", "--einstellung=ubatch", "--werte", "1024", "4096", "--backends", "vulkan"])
        j = self._bericht()
        self.assertEqual(j["varianten"][1]["ergebnisse"]["vulkan"]["abgebrochen"], "Laden fehlgeschlagen")
        self.assertIn("vulkan", j["varianten"][2]["ergebnisse"])
        self.assertNotIn("· Test", self.ini.read_text("utf-8"))

    def test_zeit_ueberschritten(self):
        alt = self._teillauf

        def zu_lang(art, argv, grenze):
            alt(art, argv, grenze)
            return (130, True) if "Test 1" in _wert(argv, "--models") else (0, False)
        self.teil.side_effect = zu_lang
        V.main(["--model=Qwen4", "--einstellung=ubatch", "--werte", "1024", "--backends", "vulkan"])
        self.assertEqual(self._bericht()["varianten"][1]["ergebnisse"]["vulkan"]["abgebrochen"], "Zeit überschritten")
        grenze = self.teil.call_args_list[1].args[2]
        self.assertGreaterEqual(grenze, 900)

    def test_aufraeumen_entfernt_reste(self):
        self.ini.write_text(INI + "\n[Qwen4 · Test 2]\nhf = a/b:Q4\n", "utf-8")
        V.main(["--aufraeumen"])
        self.assertNotIn("· Test", self.ini.read_text("utf-8"))
        self.assertIn("[Qwen4]", self.ini.read_text("utf-8"))
        self.assertEqual(self.neu.call_count, 1)

    def test_aufraeumen_ohne_reste_kein_neustart(self):
        V.main(["--aufraeumen"])
        self.assertEqual(self.neu.call_count, 0)

    def test_nur_eigener_eintrag(self):
        with self.assertRaises(SystemExit):
            V.main(["--model=unsloth/x:Q4", "--einstellung=ubatch", "--werte", "1024", "--backends", "vulkan"])
        self.assertEqual(self.teil.call_count, 0)


class Sperre(unittest.TestCase):
    def test_lock_wird_vererbt(self):
        with mock.patch.dict(os.environ, {"BEARMETAL_LOCK_GEERBT": "1"}), \
                mock.patch("builtins.open", side_effect=AssertionError("Sperre neu geöffnet")):
            common.bench_lock()


class DauerSchaetzung(unittest.TestCase):
    def test_dauer_ohne_vorlauf(self):
        with mock.patch.object(V, "RESULTS", pathlib.Path(tempfile.mkdtemp())):
            self.assertIsNone(V.dauer_schaetzung("Neu", "tempo", ["vulkan"], 3, False))

    def test_dauer_aus_aufgaben_und_jobs(self):
        r = pathlib.Path(tempfile.mkdtemp())
        (r / "aufgaben" / "20261201-1000").mkdir(parents=True)
        (r / "aufgaben" / "20261201-1000" / "results.json").write_text(json.dumps(
            [{"model": "Q", "backend": "vulkan", "aufgabe": b, "profil": "schnell", "wall_s": 60, "modell_load_s": 20,
              "suite": A.VERSIONEN[b], "n": A.anzahl("schnell", b)}
             for b in V.BEREICHE_SCHNELL]), "utf-8")
        (r / "jobs").mkdir()
        (r / "jobs" / "queue.json").write_text(json.dumps({"jobs": [
            {"argv": ["parcours", "--models", "Q", "--backends", "vulkan"], "status": "fertig",
             "start": 1000, "ende": 1400}]}), "utf-8")
        with mock.patch.object(V, "RESULTS", r):
            self.assertEqual(V.dauer_schaetzung("Q", "tempo", ["vulkan"], 3, False), 3 * 400)
            self.assertEqual(V.dauer_schaetzung("Q", "qualitaet", ["vulkan"], 2, False), 2 * (400 + 320))


if __name__ == "__main__":
    unittest.main()
