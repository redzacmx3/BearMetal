"""Auto-Tuning: Job, Einreihen, API-Plan und Seiten (Teilläufe, Llama und Netz gemockt)."""
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from bearmetal_lib import autotuning as T, common, jobs, modell_page, modellinfo, serve, vergleich as V
from tests import test_vergleich_job as basis

DRAFT = [{"art": "mtp", "titel": "DFlash", "zeilen": ["spec-type = draft-dflash2", "spec-draft-n-max = 7"], "quelle": "Dateien",
          "text": ""}]


class TuningJob(basis.Job):
    """Nutzt die Attrappen des Vergleichs-Jobs; Tempo hängt vom Testeintrag in der models.ini ab."""

    def setUp(self):
        super().setUp()
        self.vor = mock.Mock()
        self.sterne = lambda text: 4.5
        self.vorschlaege = []
        for p in (mock.patch.object(T, "RESULTS", self.results), mock.patch.object(T, "bench_lock", lambda: None),
                  mock.patch.object(basis.H, "_vorladen", self.vor),
                  mock.patch.object(modellinfo, "vorschlaege", lambda *a: self.vorschlaege),
                  mock.patch.object(modellinfo, "gespeichert", lambda m: {"gguf": {}, "hf": {}})):
            p.start()
            self.addCleanup(p.stop)

    def _abschnitt(self, name):
        return self.ini.read_text("utf-8").split(f"[{name}]")[1].split("\n[")[0]

    def _teillauf(self, art, argv, grenze):
        erg = super()._teillauf(art, argv, grenze)
        text = self._abschnitt(basis._wert(argv, "--models"))
        out = pathlib.Path(basis._wert(argv, "--out"))
        f = sorted(out.glob("*/*.json"))[-1]
        rows = json.loads(f.read_text("utf-8"))
        if art == "parcours":
            rows[0]["energy_wh"] = 3 * int(basis._wert(argv, "--runs"))  # Summe über alle Durchläufe
            rows[0]["gen"]["tg_tok_s"] = 40 + 20 * ("spec-type" in text) + 15 * ("probabilistic" in text)
        else:
            rows[0]["stars_auto"] = self.sterne(text)
        f.write_text(json.dumps(rows), "utf-8")
        return erg

    def tuning(self, *extra):
        T.main(["--model=Qwen4", "--backends", "vulkan", *extra])

    def test_paket_wird_gefunden_und_ini_ist_wie_vorher(self):
        self.vorschlaege = DRAFT
        self.ini.write_text(basis.INI.replace("ubatch-size = 2048\nbatch-size = 2048", "temp = 1.0\nubatch-size = 1024"), "utf-8")
        vorher = self.ini.read_bytes()
        self.tuning("--schritte", "start", "modus")
        self.assertEqual(self.ini.read_bytes(), vorher)
        b = self._bericht()
        v = next(x for x in b["varianten"] if x["nr"] == b["sieger"]["nr"])
        self.assertEqual(v["werte"], {"spec-type": "draft-dflash2", "spec-draft-n-max": "7", "spec-draft-sampling": "probabilistic"})
        self.assertEqual(b["einstellung"], "auto")
        self.assertEqual(v["ergebnisse"]["vulkan"]["sterne"], 4.5)
        self.assertTrue(self.vor.called)  # Drafter wird vor der Zeitmessung geladen
        self.assertIn("Auto-Tuning", next(self.results.glob("vergleich/*/index.html")).read_text("utf-8"))

    def test_eine_sicherung_je_lauf(self):
        self.vorschlaege = DRAFT
        with mock.patch.object(basis.H, "sicherung", wraps=basis.H.sicherung) as sich:
            self.tuning("--schritte", "start", "kv", "laenge")
        self.assertEqual(sich.call_count, 1)

    def test_anderer_drafter_wird_vorgeladen(self):
        self.ini.write_text(basis.INI.replace("[Qwen4]", "[Qwen4]\nspec-type = draft-mtp", 1), "utf-8")
        ki = {"modell": "Qwen4", "quellen": [], "verworfen": [], "fehler": None, "vorschlaege": [
            {"werte": {"spec-type": "draft-dflash2"}, "grund": "", "zitat": "", "quelle": ""}]}
        with mock.patch.object(T, "ki_vorschlaege", return_value=ki):
            self.tuning("--schritte", "ki", "--ki=Qwen4")
        self.assertTrue(self.vor.called)

    def test_misslungener_neustart_beendet_nur_die_variante(self):
        self.vorschlaege = DRAFT
        self.neu.side_effect = [RuntimeError("compose"), None, None, None, None, None, None, None]
        self.tuning("--schritte", "start", "kv")
        self.assertNotIn("Test", self.ini.read_text("utf-8"))
        self.assertGreater(len(self._bericht()["varianten"]), 2)

    def test_schlechtere_sterne_kein_sieger(self):
        self.vorschlaege = DRAFT
        self.sterne = lambda text: 3.0 if "spec-type" in text else 4.5
        self.tuning("--schritte", "start")
        self.assertIsNone(self._bericht()["sieger"]["nr"])

    def test_zufallstreffer_faellt_bei_wiederholung_durch(self):
        self.vorschlaege = DRAFT
        n = []
        alt = self._teillauf

        def zufall(art, argv, grenze):
            erg = alt(art, argv, grenze)
            if art == "parcours" and "Test" in basis._wert(argv, "--models"):
                n.append(1)
                f = sorted(pathlib.Path(basis._wert(argv, "--out")).glob("*/summary.json"))[-1]
                rows = json.loads(f.read_text("utf-8"))
                rows[0]["gen"]["tg_tok_s"] = 43 if len(n) == 1 else 38
                f.write_text(json.dumps(rows), "utf-8")
            return erg
        self.teil.side_effect = zufall
        self.tuning("--schritte", "start")
        self.assertIsNone(self._bericht()["sieger"]["nr"])

    def test_stopp_raeumt_auf_und_schreibt_bericht(self):
        self.vorschlaege = DRAFT
        n = []

        def stopp(art, argv, grenze):
            n.append(1)
            if len(n) == 2:
                raise KeyboardInterrupt()
            return self._teillauf(art, argv, grenze)
        self.teil.side_effect = stopp
        vorher = self.ini.read_bytes()
        with self.assertRaises(KeyboardInterrupt):
            self.tuning("--schritte", "start")
        self.assertEqual(self.ini.read_bytes(), vorher)
        self.assertTrue(self._bericht()["gestoppt"])
        self.assertIsNone(self._bericht()["sieger"]["nr"])

    def test_ki_vorschlag_wird_gemessen_und_steht_im_bericht(self):
        ki = {"modell": "Qwen4", "quellen": ["<b>x"], "verworfen": [], "fehler": None, "vorschlaege": [
            {"werte": {"flash-attn": "on"}, "grund": "<script>", "zitat": "z", "quelle": "<b>x"}]}
        with mock.patch.object(T, "ki_vorschlaege", return_value=ki):
            self.tuning("--schritte", "ki", "--ki=Qwen4")
        self.assertEqual(self._bericht()["varianten"][1]["werte"], {"flash-attn": "on"})
        h = next(self.results.glob("vergleich/*/index.html")).read_text("utf-8")
        self.assertNotIn("<script>;", h)
        self.assertIn("&lt;script&gt;", h)

    def test_langsamer_auf_erstem_backend_spart_das_zweite(self):
        alt = self._teillauf

        def lahm(art, argv, grenze):
            erg = alt(art, argv, grenze)
            if art == "parcours" and "Test" in basis._wert(argv, "--models"):
                f = sorted(pathlib.Path(basis._wert(argv, "--out")).glob("*/summary.json"))[-1]
                rows = json.loads(f.read_text("utf-8"))
                rows[0]["gen"]["tg_tok_s"] = 20
                f.write_text(json.dumps(rows), "utf-8")
            return erg
        self.teil.side_effect = lahm
        T.main(["--model=Qwen4", "--backends", "vulkan", "rocm", "--schritte", "kv"])
        b = self._bericht()
        self.assertEqual(set(b["varianten"][0]["ergebnisse"]), {"vulkan", "rocm"})
        self.assertEqual(set(b["varianten"][1]["ergebnisse"]), {"vulkan"})
        self.assertIn("auf vulkan langsamer", b["verlauf"][0]["text"])
        rocm = next(self.results.glob("vergleich/*/index.html")).read_text("utf-8").split("<h2>rocm</h2>")[1].split("</table>")[0]
        self.assertIn("nicht gemessen", rocm)

    def test_bestaetigung_misst_fehlendes_backend_nach(self):
        stand = mock.Mock(preset={}, a=mock.Mock(backends=["vulkan", "rocm"]))
        voll = {b: {"gen": 50, "pp": 1000, "antwort_s": 50, "vram_gb": 20, "energie_wh": 30} for b in ("vulkan", "rocm")}
        ref = {b: dict(m, gen=40) for b, m in voll.items()}
        eintraege = {"{}": {"ergebnisse": ref}, "neu": {"ergebnisse": {"vulkan": voll["vulkan"]}}}
        stand.eintrag.side_effect = lambda w: eintraege["neu" if w else "{}"]

        def miss(werte, schritt, runs):
            if not werte:
                return ref
            eintraege["neu"]["ergebnisse"] = voll
            return voll
        stand.miss.side_effect = miss
        self.assertTrue(T._bestaetigen(stand, {"ubatch-size": "1024"}, 32.0)[0])

    def test_abbruch_auf_erstem_backend_spart_das_zweite(self):
        self.vorschlaege = DRAFT
        self.warte.return_value = True
        alt = self._teillauf

        def kaputt(art, argv, grenze):
            if "Test" in basis._wert(argv, "--models"):
                return 1, False
            return alt(art, argv, grenze)
        self.teil.side_effect = kaputt
        T.main(["--model=Qwen4", "--backends", "vulkan", "rocm", "--schritte", "start"])
        self.assertEqual(sum("Test 1" in basis._wert(c.args[1], "--models") for c in self.teil.call_args_list), 1)


# Nur die Attrappen übernehmen, nicht die Tests des Vergleichs-Jobs
for _n in [n for n in dir(basis.Job) if n.startswith("test_")]:
    setattr(TuningJob, _n, None)


class Einreihen(unittest.TestCase):
    def setUp(self):
        self.st = {"jobs": []}

        def einreihen(argv, name):
            self.st["jobs"].append({"argv": argv, "name": name, "status": "wartet"})
            return {"name": name}
        p1 = {"ctx-size": "65536", "ubatch-size": "2048", "batch-size": "2048"}
        for p in (mock.patch.object(jobs, "import_schreibbar", return_value={"ok": True, "datei": "", "grund": ""}),
                  mock.patch.object(jobs, "_einreihen", side_effect=einreihen),
                  mock.patch.object(jobs, "_load", side_effect=lambda: self.st),
                  mock.patch.object(modellinfo, "presets", return_value=({"Qwen4": p1, "Klein": {"ctx-size": "8192"}}, {}, "x")),
                  mock.patch.object(modellinfo, "preset_von", side_effect=lambda m, c="": (p1, m == "Qwen4")),
                  mock.patch.object(modellinfo, "gespeichert", return_value=None),
                  mock.patch.object(modellinfo, "vorschlaege", return_value=DRAFT)):
            p.start()
            self.addCleanup(p.stop)

    def test_argv(self):
        jobs.enqueue_autotuning("Qwen4", ["start", "ki"], ["vulkan"], "Qwen4")
        self.assertEqual(self.st["jobs"][0]["argv"], ["autotuning", "--model=Qwen4", "--backends", "vulkan",
                                                      "--schritte", "start", "ki", "--ki=Qwen4"])
        with self.assertRaises(ValueError):
            jobs.enqueue_autotuning("Qwen4", ["start"], ["vulkan"], "")

    def test_ungueltig(self):
        for args in (("fremd", ["start"], ["vulkan"], ""), ("Qwen4", [], ["vulkan"], ""), ("Qwen4", ["x"], ["vulkan"], ""),
                     ("Qwen4", ["start"], [], ""), ("Qwen4", ["ki"], ["vulkan"], ""), ("Qwen4", ["ki"], ["vulkan"], "Klein"),
                     ("Qwen4", ["ki"], ["vulkan"], "--x")):
            with self.assertRaises(ValueError, msg=str(args)):
                jobs.enqueue_autotuning(*args)

    def test_plan_nennt_schritte_teile_und_ki_modelle(self):
        p = T.plan("Qwen4")
        self.assertEqual([s["key"] for s in p["schritte"]], list(T.SCHRITTE))
        self.assertEqual(p["schritte"][0]["teile"][0]["quelle"], "Dateien")
        self.assertEqual(p["ki_modelle"], ["Qwen4"])
        self.assertTrue(p["info_fehlt"])

    def test_dauer_aus_frueheren_vergleichen(self):
        b = {"start": 0, "ende": 1200, "gestoppt": False, "einstellung": "ubatch",
             "varianten": [{"ergebnisse": {"vulkan": {}, "rocm": {}}}, {"ergebnisse": {"vulkan": {}, "rocm": {}}}]}
        with mock.patch.object(V, "liste", return_value=[dict(b, gestoppt=True, ende=9), dict(b, einstellung="kv", ende=9), b]):
            self.assertEqual(T._messung_s("Qwen4", ["vulkan", "rocm"]), 600)  # 300 s je Messung, zwei Backends
        with mock.patch.object(V, "liste", return_value=[]), mock.patch.object(V, "dauer_schaetzung", return_value=77):
            self.assertEqual(T._messung_s("Qwen4", ["vulkan", "rocm"]), 77)

    def test_laufendes_tuning_wird_beim_start_nicht_aufgeraeumt(self):
        ini = pathlib.Path(tempfile.mkdtemp()) / "models.ini"
        ini.write_text("[Qwen4 · Test 1]\nhf = a/b\n", "utf-8")
        self.st["jobs"].append({"argv": ["autotuning", "--model=Qwen4"], "status": "läuft"})
        with mock.patch.object(modellinfo, "presets", return_value=({}, {}, ini)), mock.patch.object(jobs, "_alive", return_value=True):
            jobs.reste_pruefen()
        self.assertEqual(len(self.st["jobs"]), 1)


class Seiten(unittest.TestCase):
    def tearDown(self):
        import shutil
        shutil.rmtree(common.RESULTS / "vergleich", ignore_errors=True)

    def test_knopf_liste_und_berichte(self):
        from tests.test_vergleich_api import schreibe_bericht
        schreibe_bericht(common.RESULTS, model="Qwen4", einstellung="auto", sieger={"nr": 1, "grund": "Generieren +30 %"},
                         varianten=[{"nr": 0, "werte": {}}, {"nr": 1, "werte": {"spec-draft-n-max": "4"}}])
        with mock.patch.object(jobs, "import_schreibbar", return_value={"ok": True, "datei": "", "grund": ""}), \
                mock.patch.object(jobs, "live_models", return_value=["Qwen4"]):
            h = modell_page.page("Qwen4")
        self.assertIn("onclick='atOeffnen(this)'", h)
        self.assertIn("· Auto-Tuning</a>", h)
        self.assertIn("data-ordner=", h)
        self.assertIn("Auto-Tuning", serve.berichte())


if __name__ == "__main__":
    unittest.main()
