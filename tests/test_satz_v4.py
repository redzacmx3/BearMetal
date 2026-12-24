"""Satz v4: Jede Aufgabe hat eine Referenz mit vollen Punkten, und typische Fehler bekommen sie nicht."""
import collections
import concurrent.futures
import datetime
import os
import unittest

from bearmetal_lib import aufgaben as A, aufgabenlauf
from bearmetal_lib.aufgaben.sandbox import Sandbox

VOLL = os.environ.get("BEARMETAL_ALLE_SEEDS") == "1"
SEEDS = range(1, 21)
SEEDS_SANDBOX = SEEDS if VOLL else range(1, 4)  # jede Prüfung startet hier Prozesse


class Aufbau(unittest.TestCase):
    def test_versionen(self):
        self.assertEqual({b: A.VERSIONEN[b] for b in A.BEREICHE},
                         {"code": "4", "extraktion": "5", "kontext": "4", "agent": "5", "anweisungen": "3", "werkstatt": "4"})

    def test_umfang(self):
        je = {b: len(A.generate(b, "voll", 1)) for b in A.BEREICHE}
        self.assertEqual(je, {"werkstatt": 5, "agent": 6, "code": 4, "extraktion": 4, "kontext": 3, "anweisungen": 4})
        self.assertEqual(je, {b: A.anzahl("voll", b) for b in A.BEREICHE})
        self.assertEqual(A.PROFILES["voll"]["wiederholungen"], 2)
        self.assertEqual(sum(len(A.generate(b, "schnell", 1)) for b in A.BEREICHE), 13)
        self.assertEqual(A.PROFILES["schnell"]["wiederholungen"], 1)

    def test_gleicher_seed_gleiche_aufgaben_anderer_seed_andere(self):
        for b in A.BEREICHE:
            eins, nochmal, zwei = (A.generate(b, "voll", s) for s in (1, 1, 2))
            self.assertEqual([t.prompt for t in eins], [t.prompt for t in nochmal])
            for x, y in zip(eins, zwei):
                if x.id == "werkstatt/ablage":  # gleicher Auftrag, andere Dateien
                    x, y = (t.world_factory(sandbox=None) for t in (x, y))
                    self.assertNotEqual(*({p.name for p in (w.dir / "eingang").rglob("*")} for w in (x, y)))
                    continue
                self.assertNotEqual((x.prompt, x.reference), (y.prompt, y.reference), x.id)

    def test_ids_eindeutig_und_mindestens_zwei_fehler(self):
        for b in A.BEREICHE:
            ts = A.generate(b, "voll", 1)
            self.assertEqual(max(collections.Counter(t.id for t in ts).values()), 1)
            for t in ts:
                self.assertGreaterEqual(len(t.falsche), 2, t.id)


class Pruefer(unittest.TestCase):
    def alle(self, bereich, seeds):
        env = aufgabenlauf.Env(Sandbox("lokal"))
        ts = [t for s in seeds for t in A.generate(bereich, "voll", s)]
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            for t, erg in zip(ts, pool.map(lambda t: aufgabenlauf.pruefe_aufgabe(t, env), ts)):
                for name, ok, detail in erg:
                    with self.subTest(aufgabe=t.id, seed=t.seed, pruefung=name):
                        self.assertTrue(ok, detail)

    def test_code(self):
        self.alle("code", SEEDS_SANDBOX)

    def test_extraktion(self):
        self.alle("extraktion", SEEDS)

    def test_kontext(self):
        self.alle("kontext", SEEDS if VOLL else range(1, 6))

    def test_agent(self):
        self.alle("agent", SEEDS)

    def test_anweisungen(self):
        self.alle("anweisungen", SEEDS)

    def test_werkstatt(self):
        self.alle("werkstatt", SEEDS_SANDBOX)

    def test_unsinnige_antworten_brechen_nicht_ab(self):
        env = aufgabenlauf.Env(Sandbox("lokal"))
        for b in ("extraktion", "kontext", "anweisungen", "agent"):
            for t in A.generate(b, "voll", 1):
                for unsinn in ("", "[]", "```json\n[1, 2]\n```", "```json\n{}\n```", '{"antwort1": [1], "positionen": 3, "angaben": 7}'):
                    if t.tools:
                        env = aufgabenlauf.Env(None, t.world_factory())
                    p, _ = t.check(unsinn, env)
                    self.assertLess(p, 1, (t.id, unsinn))


class Projektordner(unittest.TestCase):
    """datei_schreiben schreibt nur in den Projektordner."""
    def setUp(self):
        from bearmetal_lib.aufgaben.werkstatt import Werkstatt
        self.w = Werkstatt({"shop/a.py": "1"}, None)

    def schreibe(self, pfad, inhalt="neu"):
        return self.w.call("datei_schreiben", {"pfad": pfad, "inhalt": inhalt})

    def test_pfade_im_projekt(self):
        for pfad in ("shop/a.py", "./shop/a.py", "/w/shop/a.py", "shop\\a.py"):
            self.w.schreiben("shop/a.py", "alt")
            self.assertEqual(self.schreibe(pfad).get("pfad"), "shop/a.py")
            self.assertEqual(self.w.lesen("shop/a.py"), "neu")
        self.assertEqual(self.schreibe(".gitignore")["pfad"], ".gitignore")

    def test_andere_pfade_geben_einen_fehler(self):
        for pfad in ("/tmp/a.py", "/home/x/shop/a.py", "C:/x/a.py", "../a.py", "", "shop"):
            self.assertIn("fehler", self.schreibe(pfad), pfad)
        self.assertEqual(sorted(p.name for p in self.w.dir.rglob("*")), ["a.py", "shop"])

    def test_verweis_nach_draussen(self):
        import tempfile
        with tempfile.TemporaryDirectory() as fremd:
            try:
                os.symlink(fremd, self.w.dir / "raus", target_is_directory=True)
            except OSError:
                self.skipTest("Symlinks nicht erlaubt")
            self.assertIn("fehler", self.schreibe("raus/a.py"))
            self.assertEqual(os.listdir(fremd), [])


class Einzelheiten(unittest.TestCase):
    def test_werkzeug_nennt_was_erhalten_bleibt(self):
        from bearmetal_lib.aufgaben import werkstatt
        self.assertIn("/tmp ist danach wieder leer", werkstatt.TOOLS[0]["function"]["description"])

    def test_zwischenspeicher_nimmt_andere_richtige_loesungen(self):
        """Der versteckte Test darf den Speicher nicht selbst ungültig machen, indem er Funktionen austauscht oder _SPEICHER leert."""
        t = next(t for t in A.generate("werkstatt", "voll", 1) if t.id == "werkstatt/zwischenspeicher")
        (_, args), = t.reference_calls
        code = args["inhalt"]
        grenze = "MAX_RABATT, tuple(map(tuple, preise.STAFFEL))"
        treffer = "    if schluessel in _SPEICHER:\n"
        self.assertEqual((code.count(grenze), code.count(treffer)), (1, 1))
        varianten = {"Preisfunktion im Schlüssel": code.replace(grenze, grenze + ", preise.endpreis"),
                     "zweites Verzeichnis daneben": code.replace(treffer, treffer + "        _SEIT[schluessel] += 1\n")
                     .replace("    _SPEICHER[schluessel] = ergebnis\n", "    _SPEICHER[schluessel] = ergebnis\n    _SEIT[schluessel] = 1\n")
                     .replace("\n\ndef listenpreis", "\n_SEIT = {}\n\n\ndef listenpreis", 1),
                     "beim Import übernommen": code.replace("from . import geld, preise\n", "from . import geld, preise\nfrom .preise import endpreis\n")
                     .replace("preise.endpreis(", "endpreis(")}
        sandbox = Sandbox("lokal")
        for name, inhalt in varianten.items():
            with self.subTest(name):
                self.assertNotEqual(inhalt, code)
                env = aufgabenlauf.Env(sandbox, t.world_factory(sandbox=sandbox))
                env.world.call("datei_schreiben", {**args, "inhalt": inhalt})
                punkte, detail = t.check("erledigt", env)
                self.assertEqual(punkte, 1.0, detail)

    def test_arbeitstage(self):
        from bearmetal_lib.aufgaben.anweisungen import arbeitstage
        fr = datetime.date(2027, 3, 5)
        for tage, soll in ((0, 0), (1, 0), (2, 0), (3, 1), (7, 5), (-1, -1), (-7, -5), (-6, -5)):
            self.assertEqual(arbeitstage(fr, fr + datetime.timedelta(days=tage)), soll, tage)
        sa = fr + datetime.timedelta(days=1)  # Frist am Wochenende
        self.assertEqual(arbeitstage(sa + datetime.timedelta(days=3), sa), -2)

    def test_kulanz_nennt_die_grenze_des_kunden(self):
        details = []
        for seed in range(1, 9):
            t = next(t for t in A.generate("agent", "voll", seed) if t.id == "agent/kulanz")
            for _, aufrufe, antwort in t.falsche:
                env = aufgabenlauf.Env(None, t.world_factory())
                for name, args in aufrufe:
                    env.world.call(name, args)
                details.append(t.check(antwort(env) if callable(antwort) else antwort, env)[1])
        self.assertTrue(any("nach Eingang bearbeitet" in d for d in details), details[:4])


if __name__ == "__main__":
    unittest.main()
