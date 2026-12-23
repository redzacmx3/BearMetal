"""Wertungsfehler aus dem Code-Review zu 0.6.1 (Rangliste und Aufgabenlauf)."""
import contextlib
import io
import types
import unittest
import urllib.error
from unittest import mock

from bearmetal_lib import aufgaben as A, aufgabenlauf, rangliste as R
from tests.test_review_3 import Basis
from tests.test_review_4 import ordner


def lauf(bereich, antworten, meta=None):
    """run_combo mit vorgegebenen Antworten (Text oder Ausnahme); (Zeile, Versuche)."""
    task = types.SimpleNamespace(tools=None, prompt="p", max_tokens=10, seed=1, id=f"{bereich}/x", meta=meta or {},
                                 check=lambda text, env: (1.0, ""))
    args = types.SimpleNamespace(ohne_neustart=True, models=["Q"], bereiche=[bereich], limits={}, max_tokens=10,
                                 profil="schnell", seed=1, greedy=False)
    gut = {"content": "x", "finish": "stop", "wall_s": 1.0, "gen_tok": 5, "reasoning": "", "prompt_tok": 5,
           "tg_tok_s": 50.0, "pp_tok_s": 500.0}
    folge = [gut] + [gut if a == "ok" else a for a in antworten]  # zuerst das Laden
    test = unittest.TestCase()
    try:
        with mock.patch.object(aufgabenlauf, "ask", side_effect=folge), contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(aufgabenlauf, "all_tasks", return_value=[(i, task) for i in range(len(antworten))]):
            zeilen, versuche = aufgabenlauf.run_combo(args, None, "vulkan", "Q", ordner(test),
                                                      types.SimpleNamespace(sandbox=None))
    finally:
        test.doCleanups()
    return zeilen[0], versuche


ZU_LANG = RuntimeError('HTTP 400: {"error":{"message":"request exceeds the available context size"}}')


class Aufgabenlauf(unittest.TestCase):
    def test_absturz_von_llama_ist_keine_schlechte_antwort(self):
        for fehler in (urllib.error.URLError(ConnectionRefusedError(111, "Connection refused")),
                       ConnectionResetError(104, "Connection reset by peer"),
                       RuntimeError("HTTP 500: proxy error: Failed to read connection")):
            with self.subTest(str(fehler)):
                z, v = lauf("agent", ["ok", fehler])
                self.assertEqual(v[1]["status"], "llama ausgefallen")
                self.assertNotIn("score", v[1])
                self.assertIn("1 von 2", z["error"])
                from bearmetal_lib import ratings
                self.assertTrue(ratings.ungemessen(z))

    def test_zeitlimit_und_antwortfehler_zaehlen_weiter_als_falsch(self):
        for fehler in (TimeoutError("timed out"), urllib.error.URLError(TimeoutError("timed out")),
                       RuntimeError("HTTP 500: Failed to parse tool call")):
            with self.subTest(str(fehler)):
                z, _ = lauf("agent", ["ok", fehler])
                self.assertEqual((z["stars_auto"], z["n"], z.get("error")), (2.5, 2, None))

    def test_zu_kleiner_kontext_zaehlt_ausserhalb_der_kontextleiter_als_falsch(self):
        z, v = lauf("agent", ["ok", ZU_LANG, ZU_LANG])
        self.assertEqual((z["stars_auto"], z["n"], z["zu_lang"]), (1.67, 3, 2))
        self.assertEqual(v[1]["status"], "zu lang")

    def test_kontextleiter_laesst_zu_lange_stufen_weiter_aus(self):
        z, _ = lauf("kontext", ["ok", ZU_LANG], {"laenge_k": 120})
        self.assertEqual((z["stars_auto"], z["n"], z["zu_lang"]), (5.0, 1, 1))


class Rangliste(Basis):
    """Regeln für den Satz v3 (bis 0.7.0); für den aktuellen siehe test_rangliste_v4."""
    def aufgaben(self, *a, **k):
        with mock.patch.object(A, "VERSIONEN", {**A.VERSIONEN, **A.VERSIONEN_V3}):
            super().aufgaben(*a, **k)

    def eintrag(self, satz="v3", **k):
        k["satz"] = satz
        return next(e for e in R.collect(**k) if e["model"] == "A")

    def zeile(self, bereich, sterne=4.0, suite=None, **mehr):
        return {"model": "A", "backend": "vulkan", "aufgabe": bereich, "suite": suite or A.VERSIONEN_V3[bereich],
                "profil": "schnell", "stars_auto": sterne, "n": 3, **mehr}

    def test_fehlgeschlagener_start_zaehlt_nicht(self):
        self.schreiben("aufgaben/20261201-1000/results.json", [self.zeile("agent")])
        self.schreiben("aufgaben/20261202-1000/results.json", [
            {"model": "A", "backend": "vulkan", "aufgabe": "agent", "error": "load: timed out"},
            self.zeile("agent", 5.0, error="llama ausgefallen bei 1 von 4 Aufgaben", ausfall=1)])
        for profil in ("schnell", None):
            self.assertEqual(self.eintrag(profil=profil)["aufgaben"], {"agent": 4.0})

    def test_ganz_zu_langer_kontext_bleibt_null_sterne(self):
        self.schreiben("aufgaben/20261201-1000/results.json", [
            self.zeile("kontext", 0.0, error="keine auswertbare Antwort", zu_lang=4) | {"n": 0}])
        self.assertEqual(self.eintrag(profil="schnell")["aufgaben"], {"kontext": 0})

    def test_ausfall_ist_eine_luecke_fuer_den_assistenten(self):
        from bearmetal_lib import assistent
        self.schreiben("aufgaben/20261201-1000/results.json", [self.zeile("agent", error="x", ausfall=1)])
        self.schreiben("parcours/20261201-1000/summary.json", [
            {"model": "A", "backend": "vulkan", "errors": ["load: timed out"]}])
        self.assertEqual((assistent._aufgaben_stand(), assistent._parcours()), (set(), set()))

    def test_nach_agent_sortiert_nach_sternen(self):
        self.schreiben("aufgaben/20261201-1000/results.json", [self.zeile("agent")])
        self.schreiben("parcours/20261201-1000/summary.json", [
            {"model": "A", "backend": "vulkan", "agent": {"total_s": 20.0}, "errors": []}])
        es = R.collect(satz="v3", profil="schnell")
        R.add_indices(es)
        c = R.criteria(es)
        self.assertEqual((c["agent"][0], c["agent"][1](es[0])), ("Sterne agent", 4.0))
        self.assertEqual(c["agent-zeit"][1](es[0]), 20.0)
        self.assertEqual(R.parser().parse_args(["--nach", "agent-zeit"]).nach, "agent-zeit")

    def test_auto_ist_ohne_volle_laeufe_schnell(self):
        self.aufgaben("20261201-1000", ["A"])
        self.assertEqual(R.standard_profil(satz="v3"), "schnell")
        self.schreiben("aufgaben/20261202-1000/results.json", [self.zeile("code", profil="voll")])
        self.assertEqual(R.standard_profil(satz="v3"), "schnell")
        self.aufgaben("20261203-1000", ["A"], "voll")
        self.assertEqual(R.standard_profil(satz="v3"), "voll")

    def test_v2_kennt_nur_bereiche_von_v2(self):
        self.schreiben("aufgaben/20261201-1000/results.json", [
            self.zeile("agent", 3.0, "2"), self.zeile("werkstatt", 5.0, "2"), self.zeile("agent", 5.0)])
        self.assertEqual(self.eintrag(satz="v2", profil=None)["aufgaben"], {"agent": 3.0})

    def test_abgebrochener_parcours_verdeckt_den_guten_nicht(self):
        gut = {"model": "A", "backend": "vulkan", "errors": [], "gen": {"tg_tok_s": 50}, "agent": {"total_s": 20.0},
               "pp16384": {"pp_tok_s": 1000}, "chat": {"ttft_s": 0.2}}
        self.schreiben("parcours/20261201-1000/summary.json", [gut])
        self.schreiben("parcours/20261202-1000/summary.json", [
            {k: v for k, v in gut.items() if k != "agent"} | {"errors": ["agent: HTTP 500: proxy error: x"]}])
        self.schreiben("parcours/20261203-1000/summary.json", [{"model": "A", "backend": "vulkan", "errors": ["load: x"]}])
        self.schreiben("parcours/20261204-1000/summary.json", [  # nur eine Disziplin (--only)
            {"model": "A", "backend": "vulkan", "errors": [], "gen": {"tg_tok_s": 99}}])
        self.assertEqual(self.eintrag(profil=None)["perf"]["_run"], "20261201-1000")
        # ohne Bildeingabe oder mit kleinem Kontext fehlt eine Disziplin immer: das ist kein Abbruch
        self.schreiben("parcours/20261205-1000/summary.json", [gut | {"errors": ["vision: HTTP 500: image input is not supported"]}])
        self.assertEqual(self.eintrag(profil=None)["perf"]["_run"], "20261205-1000")

    def test_strom_und_dauer_ohne_schreiben(self):
        self.schreiben("aufgaben/20261201-1000/results.json", [self.zeile("agent", energy_wh=4.0, wall_s=60, load_s=0)])
        self.schreiben("schreiben/20261201-1000/results.json", [
            {"model": "A", "backend": "vulkan", "fall": "brief", "datei": "x", "energy_wh": 40.0, "wall_s": 600, "load_s": 0}])
        self.schreiben("schreiben/20261201-1000/ratings.json", {"A|vulkan|brief": 4})
        es = R.collect(satz="v3", profil=None)
        R.add_indices(es)
        self.assertEqual((es[0]["wh_avg"], es[0]["dauer_avg"]), (4.0, 1.0))


if __name__ == "__main__":
    unittest.main()
