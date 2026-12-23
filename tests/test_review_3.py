"""Funde aus dem Code-Review zu 0.6.1: Rangliste, Assistent, Bewertungen und Seiten."""
import json
import pathlib
import tempfile
import threading
import unittest
from unittest import mock

from bearmetal_lib import (aufgaben as A, assistent, common, jobs, lauf_page, modell_page, modelle, modelle_page, modellinfo,
                           rangliste as R, ratings as rt, serve, start, stats)


class Basis(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.res = pathlib.Path(t.name)
        for m in (R, rt, assistent, stats, common, serve):
            p = mock.patch.object(m, "RESULTS", self.res)
            p.start()
            self.addCleanup(p.stop)
        for p in (mock.patch.object(jobs, "live_models", lambda *a: []),
                  mock.patch.object(jobs, "_load", lambda: {"jobs": [], "angehalten": False}),
                  mock.patch.object(modelle, "testauswahl", lambda live: None)):
            p.start()
            self.addCleanup(p.stop)

    def schreiben(self, pfad, daten):
        f = self.res / pfad
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(daten if isinstance(daten, str) else json.dumps(daten), encoding="utf-8")
        return f

    def aufgaben(self, lauf, modelle_, profil="schnell"):
        self.schreiben(f"aufgaben/{lauf}/results.json", [
            {"model": m, "backend": "vulkan", "aufgabe": b, "suite": A.VERSIONEN[b], "profil": profil, "stars_auto": 4.0,
             "energy_wh": 5.0, "n": 3, "wall_s": 60, "load_s": 5} for m in modelle_ for b in A.BEREICHE])

    def lachsfang(self, lauf, modelle_, sterne=()):
        self.schreiben(f"lachsfang/{lauf}/results.json", [
            {"model": m, "backend": "vulkan", "html": "x.html"} for m in modelle_])
        self.schreiben(f"lachsfang/{lauf}/ratings.json", {f"{m}|vulkan": 4 for m in sterne})


class KaputteDateien(Basis):
    def test_eine_kaputte_datei_nimmt_nur_ihren_lauf_heraus(self):
        self.aufgaben("20261201-1000", ["A"], "voll")
        self.schreiben("aufgaben/20261202-1000/results.json", '[{"model": "A"')
        self.schreiben("parcours/20261202-1000/summary.json", "[{")
        self.schreiben("korrektheit/20261202-1000/summary.json", "[{")
        self.lachsfang("20261201-1000", ["A"])
        self.schreiben("lachsfang/20261201-1000/ratings.json", "{")
        self.assertEqual([e["model"] for e in R.collect()], ["A"])
        self.assertIn("Statistik", stats.render_html(stats.compute()))
        assistent.plan()

    def test_bewerten_ueberschreibt_keine_kaputte_datei(self):
        f = self.schreiben("lachsfang/20261201-1000/ratings.json", '{"A|vulkan": 4')
        with self.assertRaises(ValueError):
            rt.save(f.parent, "B", "vulkan", 3)
        self.assertEqual(f.read_text("utf-8"), '{"A|vulkan": 4')

    def test_gleichzeitige_bewertungen_gehen_nicht_verloren(self):
        d = self.res / "lachsfang" / "20261201-1000"
        d.mkdir(parents=True)
        ts = [threading.Thread(target=rt.save, args=(d, f"M{i}", "vulkan", 3)) for i in range(24)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(len(rt.load(d)), 24)
        self.assertEqual([p.name for p in d.iterdir()], ["ratings.json"])


class Gleichzeitig(Basis):
    def test_andere_abfrage_aendert_die_seite_nicht_waehrend_des_aufbaus(self):
        self.aufgaben("20261201-1000", ["A"])
        self.aufgaben("20261202-1000", ["A"], "voll")
        echt, fertig = R.rank, []

        def rank(*a, **k):
            if not fertig:
                t = threading.Thread(target=assistent.plan, daemon=True)
                fertig.append(t)
                t.start()
                t.join(0.5)
            return echt(*a, **k)
        with mock.patch.object(R, "rank", rank):
            seite = serve.ranking_page("profil=voll")
        fertig[0].join(10)
        self.assertIn("Profil voll:", seite)


class Rangliste(Basis):
    def test_reste_nach_dem_loeschen_der_letzten_aufgaben(self):
        self.aufgaben("20261201-1000", ["A"])
        R.collect(satz="v3", profil="schnell")
        (self.res / "aufgaben/20261201-1000/results.json").unlink()
        self.lachsfang("20261201-1000", ["B"], ["B"])
        self.assertEqual([e["model"] for e in R.collect(satz="v3", profil="schnell")], ["B"])

    def test_filter_und_sieger_behalten_das_profil(self):
        self.aufgaben("20261201-1000", ["A"], "voll")
        seite = serve.ranking_page("profil=voll&backend=vulkan")
        form = seite.split("<form method=get class=flt>")[1].split("</form>")[0]
        self.assertIn("name=profil value='voll'", form)
        sieger = seite.split("<h2>Sieger je Wertung</h2>")[1].split("</table>")[0]
        self.assertIn("profil=voll", sieger)
        self.assertIn("backend=vulkan", sieger)

    def test_startseite_verlinkt_ihr_profil(self):
        self.aufgaben("20261201-1000", ["A"], "voll")
        self.lachsfang("20261201-1000", ["A"], ["A"])
        seite = start.page()
        self.assertNotIn("profil=None", seite)
        self.assertIn("/rangliste?profil=", seite)


class Assistent(Basis):
    def test_modell_nur_mit_lachsfang_bekommt_die_aufgaben_angeboten(self):
        self.lachsfang("20261201-1000", ["A"], ["A"])
        k = {x["key"]: x for x in assistent.plan()["kategorien"]}
        self.assertTrue(any(e.startswith("A | vulkan") for e in k["aufgaben"]["eintraege"]))

    def test_offene_bewertungen_werden_einzeln_gezaehlt(self):
        self.schreiben("schreiben/20261202-1000/results.json", [
            {"model": "Aus", "backend": "vulkan", "fall": "brief", "datei": "x"}])
        self.schreiben("schreiben/20261201-1000/results.json", [
            {"model": "A", "backend": "vulkan", "fall": f, "datei": "x"} for f in ("gedicht", "brief", "werbung")])
        with mock.patch.object(modelle, "testauswahl", lambda live: ["A"]):
            b = assistent.plan()["bewertung"]
        self.assertEqual([(x["anzahl"], x["eintraege"], x["link"]) for x in b],
                         [(3, ["A | vulkan"], "/schreiben/20261201-1000/")])


class Seiten(Basis):
    def test_modellseite_ohne_lesbare_ini(self):
        self.aufgaben("20261201-1000", ["A"])
        with mock.patch.object(modellinfo, "preset_von", side_effect=OSError("kein Docker")), \
                mock.patch.object(modell_page, "_angebotene", lambda: ["A"]):
            seite = modell_page.page("A")
        self.assertIn("Teststand", seite)
        self.assertIn("Auto-Tuning…", seite)

    def test_lauf_seite_fragt_nach_einem_fehler_weiter(self):
        js = lauf_page.LAUF_PAGE if hasattr(lauf_page, "LAUF_PAGE") else serve.LAUF_PAGE
        r = js.split("async function refresh(){")[1].split("\n}\n")[0]
        self.assertIn("finally", r)
        self.assertGreater(r.index("setTimeout(refresh"), r.index("finally"))

    def test_versteckte_zeile_im_loeschdialog_bleibt_versteckt(self):
        self.assertIn("#loeschdialog label[hidden]{display:none}", modelle_page.page([]))


if __name__ == "__main__":
    unittest.main()
