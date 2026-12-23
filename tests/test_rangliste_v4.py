"""Rangliste ab 0.8.0: feste Versionen je Satz, leerer Start, Qualität von Vulkan auch für ROCm, Strom dort geschätzt."""
import math
import unittest

from bearmetal_lib import aufgaben as A, assistent, rangliste as R, serve, start
from tests.test_review_3 import Basis

CSV = "backend,discipline,model,run,gen_tok\n"


class Daten(Basis):
    def voll(self, lauf="20261224-1000", modell="A", backend="vulkan", sterne=4.0, versionen=None, profil="voll", ohne=(), **mehr):
        v = versionen or A.VERSIONEN
        self.schreiben(f"aufgaben/{lauf}/results.json", [
            {"model": modell, "backend": backend, "aufgabe": b, "suite": v[b], "profil": profil, "stars_auto": sterne, "ci95": 0.4,
             "konstant": 0.8, "energy_wh": 10.0, "n": 8, "wall_s": 620, "load_s": 20, **mehr} for b in A.BEREICHE if b not in ohne])

    def parcours(self, lauf="20261224-1100", modell="A", rocm=True, energie=True, csv=True):
        def s(b, tg, agent, wh_gen, wh_agent):
            e = lambda x: {"energy_wh": x} if energie else {}
            return {"model": modell, "backend": b, "errors": [], "chat": {"ttft_s": 0.2}, "pp16384": {"pp_tok_s": 1000},
                    "gen": {"tg_tok_s": tg, "gen_tok": 2048, **e(wh_gen)}, "agent": {"total_s": agent, **e(wh_agent)}}
        # ROCm: Generierung 2-mal so viel Strom je Token (4 Wh auf 1000 statt 4 auf 2000), Agent 4,5-mal je Durchgang
        zeilen = [s("vulkan", 50, 20, 4.0, 2.0)] + ([s("rocm", 40, 25, 4.0, 4.5)] if rocm else [])
        self.schreiben(f"parcours/{lauf}/summary.json", zeilen)
        if csv:
            self.schreiben(f"parcours/{lauf}/runs.csv", CSV + "".join(
                [f"vulkan,gen,{modell},{i},1000\n" for i in range(2)] + [f"rocm,gen,{modell},0,1000\n"]
                + [f"vulkan,agent,{modell},{i},\n" for i in range(2)] + [f"rocm,agent,{modell},0,\n"]))

    def eintraege(self, **k):
        es = R.collect(**k)
        R.add_indices(es)
        return {(e["model"], e["backend"]): e for e in es}


class Satz(Daten):
    def test_alter_stand_zaehlt_nur_unter_v3(self):
        self.voll(versionen=A.VERSIONEN_V3, profil="schnell")
        self.assertEqual(self.eintraege(), {})
        self.assertEqual(self.eintraege(satz="v3", profil="schnell")["A", "vulkan"]["qualitaet"], 4.0)

    def test_neuer_stand_aendert_v3_nicht(self):
        self.voll("20261201-1000", versionen=A.VERSIONEN_V3, sterne=3.0, profil="schnell")
        self.voll(sterne=5.0)
        self.assertEqual(self.eintraege(satz="v3")["A", "vulkan"]["qualitaet"], 3.0)
        self.assertEqual(self.eintraege()["A", "vulkan"]["qualitaet"], 5.0)

    def test_nur_voll_mit_allen_sechs_bereichen(self):
        self.voll(profil="schnell")
        self.assertEqual(self.eintraege(profil="schnell"), {})
        self.voll("20261224-1200", modell="B", ohne=("werkstatt",))
        self.assertEqual(self.eintraege(), {})
        self.assertIn("B | vulkan (fehlt werkstatt)", R.unvollstaendig_text())

    def test_qualitaet_gilt_auf_rocm_sobald_der_parcours_da_ist(self):
        self.voll()
        self.lachsfang("20261201-1000", ["A"], ["A"])  # Vulkan 4 Sterne
        self.schreiben("lachsfang/20261202-1000/results.json", [{"model": "A", "backend": "rocm", "html": "x.html"}])
        self.schreiben("lachsfang/20261202-1000/ratings.json", {"A|rocm": 1})
        self.assertEqual(set(self.eintraege()), {("A", "vulkan")})
        self.parcours()
        v, r = (self.eintraege()["A", b] for b in ("vulkan", "rocm"))
        self.assertEqual(r["aufgaben"], v["aufgaben"])
        self.assertEqual((r["qualitaet_ci"], r["konstant"], r["n_faelle"]), (v["qualitaet_ci"], v["konstant"], v["n_faelle"]))

    def test_strom_und_dauer_auf_rocm_geschaetzt(self):
        self.voll()
        self.parcours()
        es = self.eintraege()
        v, r = es["A", "vulkan"], es["A", "rocm"]
        self.assertAlmostEqual(r["wh"]["agent"], 10 * math.sqrt(2 * 4.5))
        self.assertAlmostEqual(r["dauer"]["agent"], 10 * math.sqrt(25 / 20 * 50 / 40))
        self.assertTrue(r["geschaetzt"])
        self.assertFalse(v["geschaetzt"])
        self.assertLess(r["effizienz"], v["effizienz"])
        self.assertIsNotNone(r["gesamt"])
        self.assertIn("≈", dict(R.COLS)["Ø Wh"](r))
        self.assertNotIn("≈", dict(R.COLS)["Ø Wh"](v))
        self.assertIn("geschätzt", serve.ranking_page(""))

    def test_ohne_angaben_kein_gesamt_und_der_assistent_hilft(self):
        for k in ({"energie": False}, {"csv": False}):
            with self.subTest(k):
                self.voll()
                self.parcours(**k)
                (self.res / "parcours/20261224-1100/runs.csv").unlink(missing_ok=not k.get("csv", True))
                r = self.eintraege()["A", "rocm"]
                self.assertEqual((r["wh"], r["wh_avg"], r["gesamt"], r["effizienz"]), ({}, None, None, None))
                self.assertEqual(r["qualitaet"], 4.0)
                p = {x["key"]: x for x in assistent.plan()["kategorien"]}["parcours"]["jobs"]
                self.assertEqual([(j["models"], j["backends"]) for j in p], [(["A"], ["vulkan", "rocm"])])

    def test_modell_nur_auf_rocm_erscheint(self):
        self.voll(backend="rocm")
        self.assertEqual(self.eintraege()["A", "rocm"]["wh"]["agent"], 10.0)

    def test_leere_seiten_erklaeren_den_neuanfang(self):
        self.voll(versionen=A.VERSIONEN_V3, profil="schnell")
        for seite in (serve.ranking_page(""), start.page()):
            self.assertIn("satz=v3", seite)
            self.assertIn("neuen", seite)
        self.assertIn(">A<", serve.ranking_page("satz=v3"))

    def test_startseite_ohne_alles_verweist_nicht_auf_alte_ergebnisse(self):
        self.assertNotIn("satz=v3", start.page())


class Assistent(Daten):
    def jobs(self):
        return {k["key"]: k["jobs"] for k in assistent.plan()["kategorien"]}

    def test_schlaegt_nur_vor_was_zaehlt(self):
        self.voll(versionen=A.VERSIONEN_V3, profil="schnell")
        j = self.jobs()
        self.assertEqual(set(j), {"aufgaben", "lachsfang", "schreiben", "parcours"})
        self.assertEqual([(x["profil"], x["backends"], x["bereiche"]) for x in j["aufgaben"]], [("voll", ["vulkan"], A.BEREICHE)])
        self.assertEqual([x["backends"] for k in ("lachsfang", "schreiben", "parcours") for x in j[k]],
                         [["vulkan"], ["vulkan"], ["vulkan", "rocm"]])

    def test_modell_nur_auf_rocm_wird_dort_gemessen(self):
        self.voll(backend="rocm", versionen=A.VERSIONEN_V3, profil="schnell")
        self.assertEqual({k: v[0]["backends"] for k, v in self.jobs().items()},
                         {"aufgaben": ["rocm"], "lachsfang": ["rocm"], "schreiben": ["rocm"], "parcours": ["rocm"]})

    def test_karte_zeigt_vulkan_ergebnis_auf_rocm_als_geteilt(self):
        self.voll()
        self.parcours()
        z = {x["test"]: [c["s"] for c in x["zellen"]] for x in assistent.karten()[0]["zeilen"]}
        self.assertEqual((z["aufgaben"], z["parcours"], z["lachsfang"]), (["ok", "geteilt"], ["ok", "ok"], ["offen", "geteilt"]))
        von = {x["test"]: x["zellen"][1].get("von") for x in assistent.karten()[0]["zeilen"]}
        self.assertEqual((von["aufgaben"], von["lachsfang"]), ("ok", "offen"))  # kein Haken, solange Vulkan fehlt
        import bearmetal_lib.modelle_page as mp
        self.assertIn("class='z geteilt'", mp.zelle({"s": "geteilt", "von": "offen", "info": "x"}))
        self.assertIn("○", mp.zelle({"s": "geteilt", "von": "offen", "info": "x"}))


if __name__ == "__main__":
    unittest.main()
