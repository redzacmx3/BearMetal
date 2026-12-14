"""Befunde aus dem Review vom 15.12.2026 (Import, Löschen, Warteschlange); je ein Test, der vor der Korrektur fehlschlug."""
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from bearmetal_lib import hf_import as H, jobs, loeschen as L

INI = "[*]\nctx-size = 8192\n\n[Qwen4]\nmodel = /models/gguf/q4.gguf\n"


class LogNameMitSchraegstrich(unittest.TestCase):
    def setUp(self):
        self.alt = jobs._state
        jobs._state = {"jobs": [], "angehalten": True}
        self.addCleanup(setattr, jobs, "_state", self.alt)
        p = mock.patch.object(jobs, "_save")
        p.start()
        self.addCleanup(p.stop)

    def test_lograum_ohne_schraegstrich(self):
        j = jobs._einreihen(["loeschen", "--model=unsloth/Qwen3-8B-GGUF:Q4_K_M"], "löschen · unsloth/Qwen3-8B-GGUF:Q4_K_M")
        self.assertNotIn("/", j["log"])
        self.assertNotIn("\\", j["log"])

    def test_startfehler_blockiert_nicht(self):
        jobs._state = {"jobs": [{"id": "a", "argv": ["loeschen"], "name": "x", "status": "wartet", "log": "a.log"},
                                {"id": "b", "argv": ["parcours"], "name": "y", "status": "wartet", "log": "b.log"}],
                       "angehalten": False}
        with mock.patch.object(jobs, "_launch", side_effect=FileNotFoundError("weg")), \
             mock.patch.object(jobs, "_load", side_effect=lambda: jobs._state), \
             mock.patch.object(jobs, "lock_holder", return_value=None):
            jobs.tick()
        self.assertEqual(jobs._state["jobs"][0]["status"], "Fehler")
        self.assertIn("weg", jobs._state["jobs"][0].get("fehler", ""))


class ImportSchreibfehler(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp())
        self.ini = self.d / "models.ini"
        self.ini.write_bytes(INI.encode())
        self.vorschlag = self.d / "neu.ini"
        self.vorschlag.write_text("[Neu]\nhf = org/repo:Q4\n", encoding="utf-8")
        self.neu = mock.Mock()
        for p in (mock.patch.dict(os.environ, {"BEARMETAL_MODELS_INI": str(self.ini)}),
                  mock.patch.object(H, "_compose_args", lambda c: "args"),
                  mock.patch.object(H, "_neu_starten", self.neu), mock.patch.object(H, "WARTEN_S", 0),
                  mock.patch.object(H, "_live", lambda port: []), mock.patch("time.sleep", lambda s: None)):
            p.start()
            self.addCleanup(p.stop)

    def test_schreiben_bricht_ab_ini_bleibt(self):
        echt = os.replace

        def kaputt(a, b):
            raise OSError(28, "No space left on device")
        with mock.patch("os.replace", kaputt), self.assertRaises(SystemExit):
            H.main(["--datei", str(self.vorschlag)])
        self.assertEqual(self.ini.read_bytes(), INI.encode())
        self.assertEqual(self.neu.call_count, 0)  # nichts geändert: kein unnötiger Neustart
        self.assertTrue(echt)


class OptionenAlsModell(unittest.TestCase):
    def test_minus_abgelehnt(self):
        with self.assertRaises(ValueError):
            jobs.build_argv({"befehl": "parcours", "models": ["Qwen4", "--out", "/models"], "backends": ["vulkan"]})


from tests import test_loeschen as TL  # noqa: E402


class LoeschenNeustartScheitert(TL.JobDatei):
    test_datei_fehlt = None

    def test_exitcode(self):
        self.neu.side_effect = [None, SystemExit("compose kaputt")]  # 1. nach dem Eintrag ok, 2. nach der Datei kaputt
        with mock.patch.object(H, "_live", lambda port: ["Qwen4"]), self.assertRaises(SystemExit) as cm:
            L.main(["--model", "Solo", "--ini", "--datei"])
        self.assertNotIn(cm.exception.code, (0, None))
        self.assertFalse((self.m / "solo.gguf").exists())


class Kleinigkeiten(unittest.TestCase):
    def test_name_mit_leerzeichen(self):
        with self.assertRaises(ValueError):
            H.pruefen("[ B ]\nhf = a/b:Q4\n", [])

    def test_eigene_sicherungen_bleiben(self):
        d = pathlib.Path(tempfile.mkdtemp())
        ini = d / "models.ini"
        ini.write_text(INI, encoding="utf-8")
        eigene = d / "models.ini.bak-1"
        eigene.write_text("meins", encoding="utf-8")
        for i in range(12):
            (d / f"models.ini.bak-20200101-0000{i:02d}").write_text("x", encoding="utf-8")
        H.sicherung(ini)
        self.assertTrue(eigene.exists())
        self.assertEqual(len([p for p in d.glob("models.ini.bak-2*")]), H.SICHERUNGEN)

    def test_gestoppt_aber_fertig(self):
        jid = "20990101-000000"
        (jobs.JOBS).mkdir(parents=True, exist_ok=True)
        rcf = jobs.JOBS / f"{jid}.rc"
        rcf.write_text("0")
        self.addCleanup(rcf.unlink, missing_ok=True)
        j = {"id": jid, "argv": ["parcours"], "stopp": True, "log": "x.log"}
        jobs._finish(j)
        self.assertEqual(j["status"], "fertig")

    def test_cache_ordner_nur_models(self):
        d = pathlib.Path(tempfile.mkdtemp())
        fremd = d / "eigene" / "snapshots" / "x"
        fremd.mkdir(parents=True)
        datei = fremd / "a.gguf"
        datei.write_bytes(b"x")
        (d / "eigene" / "wichtig.txt").write_text("bleibt", encoding="utf-8")
        with mock.patch.object(pathlib.Path, "is_symlink", lambda self: self == datei):
            L._dateien_loeschen([datei])
        self.assertTrue((d / "eigene" / "wichtig.txt").exists())


class NurErgebnisseBehaeltAuswahl(TL.Job):
    def test_auswahl_bleibt(self):
        from bearmetal_lib import modelle
        modelle.setzen("Qwen4 - Fast", False)
        with mock.patch.object(H, "_live", lambda port: ["Qwen4", "Qwen4 - Fast"]):
            L.main(["--model", "Qwen4 - Fast", "--ergebnisse"])
        self.assertIn("Qwen4 - Fast", modelle._laden())

    test_erfolg = test_llama_kommt_nicht_hoch_nichts_geloescht = test_nur_ergebnisse_ohne_neustart = None
    test_nichts_gewaehlt_oder_unbekannt = None
