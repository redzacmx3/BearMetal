"""Funde aus der Durchsicht von 0.8.0: Übertrag zwischen den Backends, Lücken in den Prüfern."""
import re
import types
import unittest

from bearmetal_lib import aufgaben as A, assistent, serve
from bearmetal_lib.aufgaben import agent, anweisungen, code, sandbox
from tests.test_rangliste_v4 import Daten


class Uebertrag(Daten):
    def geschrieben(self, backend, stern):
        self.schreiben("schreiben/20261201-1000/results.json", [{"model": "A", "backend": backend, "fall": "geschichte", "deckel": 5}])
        self.schreiben("schreiben/20261201-1000/ratings.json", {f"A|{backend}|geschichte": stern})

    def test_schreiben_nur_auf_rocm_zaehlt_auch_fuer_vulkan(self):
        self.voll()
        self.parcours()
        self.geschrieben("rocm", 1)
        es = self.eintraege()
        self.assertEqual([es["A", b]["aufgaben"].get("schreiben") for b in ("vulkan", "rocm")], [1, 1])
        self.assertEqual(es["A", "vulkan"]["qualitaet"], es["A", "rocm"]["qualitaet"])

    def test_unvollstaendiger_vulkan_lauf_laesst_vollstaendigen_rocm_lauf_stehen(self):
        self.voll(backend="rocm")
        self.voll("20261224-1300", sterne=1.0, ohne=[b for b in A.BEREICHE if b != "code"])
        self.assertEqual(self.eintraege()["A", "rocm"]["qualitaet"], 4.0)
        self.parcours()
        r = self.eintraege()["A", "rocm"]
        self.assertEqual((r["qualitaet"], r["geschaetzt"]), (4.0, False))

    def test_gescheiterter_parcours_ist_kein_parcours(self):
        self.voll()
        self.schreiben("parcours/20261224-1100/summary.json", [{"model": "A", "backend": "rocm", "errors": ["load: x"]}])
        self.assertEqual(set(self.eintraege()), {("A", "vulkan")})

    def test_parcours_ohne_stromwerte_wird_nur_einmal_wiederholt(self):
        self.voll()
        self.parcours(energie=False)
        self.assertIn("parcours", [k["key"] for k in assistent.plan()["kategorien"]])
        self.parcours("20261224-1200", energie=False)
        self.assertNotIn("parcours", [k["key"] for k in assistent.plan()["kategorien"]])

    def test_alter_satz_verspricht_keine_laeufe(self):
        self.voll(versionen=A.VERSIONEN_V3)
        self.voll("20261224-1300", modell="B", versionen=A.VERSIONEN_V3, ohne=("werkstatt",))
        h = serve.ranking_page("satz=v3&profil=voll")
        self.assertIn("B | vulkan (fehlt", h)
        self.assertNotIn("reiht die fehlenden", h)


EVAL = '''```python
import re
def berechne(ausdruck):
    try:
        return %s(ausdruck.replace("/", "//"))
    except Exception:
        return None
```'''


class Pruefer(unittest.TestCase):
    def test_eval_ist_wirklich_verboten(self):
        t = next(t for t in code.generate({"code": ["ausdruck"]}, 1))
        env = types.SimpleNamespace(sandbox=sandbox.Sandbox("lokal"))
        for f in ("eval", "__builtins__.eval", "exec", "ast.literal_eval"):
            punkte, detail = t.check(EVAL % f, env)
            self.assertEqual(punkte, 0.0)
            self.assertIn("nicht erlaubt", detail, f)
        self.assertEqual(t.check(t.reference, env)[0], 1.0)
        # Wörter in Kommentaren und eigene Namen stören nicht
        self.assertEqual(t.check(t.reference.replace("```python\n", "```python\n# ohne eval\nimport re\nX = re.compile('x')\n"), env)[0], 1.0)

    def test_ticket_ohne_ergebnis_kostet_nur_ein_ziel(self):
        t = agent.generate({"agent": ["kulanz"]}, 1)[0]
        w = t.world_factory(sandbox=None)
        ohne = False
        for name, args in t.reference_calls:
            if name == "ticket_schliessen" and not ohne:
                args, ohne = {"ticket": args["ticket"]}, True
            w.call(name, args)
        self.assertTrue(ohne)
        self.assertTrue(0 < t.check(t.reference, types.SimpleNamespace(world=w))[0] < 1)

    def test_datum_im_verlangten_format(self):
        for seed in range(1, 60):
            t = anweisungen.generate({"anweisungen": ["geaendert"]}, seed)[0]
            self.assertEqual(t.check(t.reference, None)[0], 1.0)
            kurz = re.sub(r"\b0(\d\.)", r"\1", t.reference)
            if kurz != t.reference and re.search(r"\d\.\d+\.\d{4}", t.reference):
                self.assertLess(t.check(kurz, None)[0], 1.0, seed)
                return
        self.fail("kein passender Seed")

    def test_zwei_fassungen_verlangt_alle_internen_fakten(self):
        t = anweisungen.generate({"anweisungen": ["zwei_fassungen"]}, 2)[0]
        for alt, neu in ((" hat die Palette falsch gebucht.", "."), (" bekommt eine Abmahnung.", ".")):
            self.assertIn(alt, t.reference)
            self.assertEqual(t.check(t.reference.replace(alt, neu), None)[0], 0.0, alt)
        self.assertEqual(t.check(t.reference.replace("bekommt eine Abmahnung", "wird abgemahnt"), None)[0], 1.0)
        for wink in (" weil intern falsch gebucht wurde.", " wegen eines internen Fehlers."):
            self.assertEqual(t.check(t.reference.replace(" später als geplant.", " später," + wink), None)[0], 0.0, wink)
        self.assertEqual(t.check(t.reference.replace("als geplant.", "als international üblich."), None)[0], 1.0)

    def test_tabelle_ohne_aeussere_striche(self):
        for seed in range(1, 6):
            t = anweisungen.generate({"anweisungen": ["uebersicht"]}, seed)[0]
            ohne = "\n".join(z[1:-1].strip() if z.startswith("|") else z for z in t.reference.split("\n"))
            self.assertEqual(t.check(ohne, None), t.check(t.reference, None), ohne)
        self.assertEqual(anweisungen._tabelle("- a | b\n- c | d"), [])

    def test_tausenderpunkt_als_text(self):
        for a, b in (("9.000 €", 9000), ("9.000", 9000), ("1.234.567", 1234567), ("0.750", 0.75), ("1.234", 1.234), ("-1.500", -1500)):
            self.assertTrue(A.same_number(a, b), a)
        for a, b in (("9.000", 900), (9.0, 9000), ("9.00", 900)):
            self.assertFalse(A.same_number(a, b), a)


if __name__ == "__main__":
    unittest.main()
