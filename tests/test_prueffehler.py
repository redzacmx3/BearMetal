"""Prüffehler, die 0.8.0 behebt (Schreiben, eigene Fälle), und Vergleiche über alle Aufgaben zusammen."""
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from bearmetal_lib import aufgaben as A, ratings as rt, schreiben as S, vergleich as V
from bearmetal_lib.aufgaben import eigene


def ordner(t):
    d = tempfile.TemporaryDirectory()
    t.addCleanup(d.cleanup)
    return pathlib.Path(d.name)


class Schreiben(unittest.TestCase):
    def deckel(self, kopf="Der Bär in der Backstube", ende="„Komm morgen wieder, aber durch die Tür.“"):
        t = S._referenzen()["geschichte"].split("\n")
        return S.pruefen(S.FALL["geschichte"], "\n".join([kopf, *t[1:-1], ende]))["deckel"]

    def test_ueberschrift_als_frage_oder_ausruf(self):
        self.assertEqual([self.deckel(k) for k in ("Wer klaut den Zimt?", "Ein Bär!", "Ein Satz.", "Titel:")], [5, 5, 3, 3])

    def test_satzzeichen_nach_dem_schlusszeichen(self):
        enden = ["„Komm wieder“.", "„Komm wieder“!", "»Komm wieder«?", "„Komm wieder“ …", "„Komm wieder“, sagte sie.", "Er ging."]
        self.assertEqual([self.deckel(ende=e) for e in enden], [5, 5, 5, 5, 3, 3])

    def test_alte_texte_werden_neu_geprueft(self):
        d = ordner(self)
        text = S._referenzen()["geschichte"].replace("Der Bär in der Backstube", "Wer klaut den Zimt?")
        (d / "g.md").write_text(text, encoding="utf-8")
        alt = {"model": "A", "backend": "vulkan", "aufgabe": "schreiben", "fall": "geschichte", "datei": "g.md", "deckel": 3, "vorgaben": []}
        fehlt = {**alt, "model": "B", "datei": "weg.md"}
        (d / "results.json").write_text(json.dumps([alt, fehlt]), encoding="utf-8")
        a, b = rt.load_rows(d)
        self.assertEqual(rt.effective(a, {"A|vulkan|geschichte": 5}), (5, "manuell"))
        self.assertEqual(len(a["vorgaben"]), 4)
        self.assertEqual(b["deckel"], 3)  # Text weg: alte Prüfung gilt
        self.assertEqual(json.loads((d / "results.json").read_text("utf-8"))[0]["deckel"], 3)  # Datei bleibt, wie sie war


class Eigene(unittest.TestCase):
    def test_tausenderpunkt_oder_komma(self):
        for wert in (1234, 1.234):
            for p in ({"art": "zahl", "wert": wert}, {"art": "json", "erwartet": {"x": wert}}):
                antwort = '{"x": "1.234"}' if p["art"] == "json" else "Es sind 1.234."
                self.assertEqual(eigene.make_check(p)(antwort, None)[0], 1.0, p)
        self.assertEqual(eigene.make_check({"art": "zahl", "wert": 1234})("12.34", None)[0], 0.0)
        self.assertEqual(eigene.make_check({"art": "zahl", "wert": -1234567})("-1.234.567", None)[0], 1.0)

    def test_pruefer_geht_in_die_version_ein(self):
        d = ordner(self)
        (d / "a.json").write_text("{}", encoding="utf-8")
        with mock.patch.object(eigene, "ORDNER", d):
            alt = eigene.version()
            with mock.patch.object(eigene, "PRUEFER", eigene.PRUEFER + 1):
                self.assertNotEqual(eigene.version(), alt)


class Vergleich(unittest.TestCase):
    def test_sterne_ueber_alle_aufgaben_zusammen(self):
        # eine einzige Werkstatt-Aufgabe daneben, elf richtig: kein klarer Unterschied
        def rows(w):
            return [{"aufgabe": "werkstatt", "stars_auto": 5.0 * w, "punkte": {"w/1": [w]}},
                    {"aufgabe": "extraktion", "stars_auto": 5.0, "ci95": 0.0, "punkte": {f"e/{i}": [1.0] for i in range(11)}}]
        ref, neu = V.messwerte({}, rows(1.0)), V.messwerte({}, rows(0.0))
        self.assertAlmostEqual(neu["sterne"], 5 * 11 / 12, 2)
        self.assertGreater(neu["sterne_pm"], 0.5)
        self.assertFalse(V._besser("sterne", ref, neu))

    def _res(self, zeilen):
        r = ordner(self)
        for i, z in enumerate(zeilen):
            (r / "aufgaben" / f"2026122{i}-1000").mkdir(parents=True)
            (r / "aufgaben" / f"2026122{i}-1000" / "results.json").write_text(json.dumps(z), "utf-8")
        return mock.patch.object(V, "RESULTS", r)

    def zeilen(self, profil, je_versuch, versionen=A.VERSIONEN):
        return [{"model": "Q", "backend": "vulkan", "aufgabe": b, "suite": versionen[b], "profil": profil, "modell_load_s": 20,
                 "n": n, "wall_s": n * je_versuch} for b in A.BEREICHE for n in [A.anzahl(profil, b) * A.PROFILES[profil]["wiederholungen"]]]

    def test_zeit_aus_voll_auf_schnell_umgerechnet(self):
        n = sum(A.anzahl("schnell", b) for b in V.BEREICHE_SCHNELL)
        with self._res([self.zeilen("voll", 30)]):
            self.assertAlmostEqual(V._aufgaben_s("Q", "vulkan", False), n * 30 + 20)
            self.assertAlmostEqual(V._aufgaben_s("Q", "vulkan", True), (n + A.anzahl("schnell", "code")) * 30 + 20)

    def test_alter_satz_zaehlt_nicht_fuer_die_zeit(self):
        with self._res([self.zeilen("schnell", 30, A.VERSIONEN_V3)]):
            self.assertIsNone(V._aufgaben_s("Q", "vulkan", False))

    def test_ohne_vorlauf_feste_obergrenze(self):
        grenzen = []
        a = mock.Mock(container="c", port=1)
        with mock.patch.object(V, "_teillauf", lambda art, argv, g: grenzen.append((art, g)) or (0, False)):
            V._messen("Q", "vulkan", "qualitaet", False, ordner(self), a, None, 32.0)
        self.assertEqual(grenzen, [("parcours", None), ("aufgaben", 3600)])


if __name__ == "__main__":
    unittest.main()
