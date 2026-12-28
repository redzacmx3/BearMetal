"""Neue Fassungen von Modelldateien: Prüfsummen, Verlauf je Modell, Vergleich mit Hugging Face, Wertung alter Läufe."""
import hashlib
import json
import os
import pathlib
import tempfile
import time
import unittest
from unittest import mock

from bearmetal_lib import aufgaben as A, assistent, fassungen as F, modellinfo, rangliste as R
from tests.test_rangliste_v4 import Daten

ORDNER = "gguf/M-GGUF/UD-Q4_K_M"
TEIL = "M-UD-Q4_K_M-0000{}-of-00002.gguf"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def zeit(p, text):
    t = time.mktime(time.strptime(text, "%Y%m%d-%H%M"))
    os.utime(p, (t, t))


class Umgebung(unittest.TestCase):
    """Eigener Modellordner mit einem zweiteiligen Modell; Hugging Face ist nachgestellt."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = pathlib.Path(t.name)
        self.m = self.d / "models"
        self.ordner = self.m / ORDNER
        self.ordner.mkdir(parents=True)
        for i, inhalt in ((1, b"alt-1"), (2, b"gleich")):
            (self.ordner / TEIL.format(i)).write_bytes(inhalt)
            zeit(self.ordner / TEIL.format(i), "20261204-2200")
        self.ini = self.m / "models.ini"
        self.ini.write_text(f"[*]\nctx-size = 8192\n\n[M]\nmodel = /models/{ORDNER}/{TEIL.format(1)}\n\n"
                            f"[M - Fast]\nmodel = /models/{ORDNER}/{TEIL.format(1)}\nreasoning = off\n", "utf-8")
        self.fern = {"UD-Q4_K_M/" + TEIL.format(1): b"neu-1", "UD-Q4_K_M/" + TEIL.format(2): b"gleich", "mmproj-F16.gguf": b"m"}
        self.anfragen, self.anderes = [], {}
        for p in (mock.patch.dict(os.environ, {"BEARMETAL_MODELS_INI": str(self.ini), "BEARMETAL_MODELS_MAP": f"/models={self.m}"}),
                  mock.patch.object(F, "RESULTS", self.d / "results"),
                  mock.patch.object(modellinfo, "ZUORDNUNG", self.d / "zuordnung.json"),
                  mock.patch.object(modellinfo, "_hole", self.hole)):
            p.start()
            self.addCleanup(p.stop)

    def hole(self, url, als_json=True):
        self.anfragen.append(url)
        if "?search=" in url:
            return [{"id": "ggml-org/M-GGUF"}, {"id": "unsloth/M-GGUF"}] if "search=M-GGUF&" in url else []
        if "ggml-org" in url:  # gleicher Repo-Name, sonst ohne diese Datei
            return [{"type": "file", "path": n, "size": 1, "lfs": {"oid": sha(b), "size": len(b)}} for n, b in self.anderes.items()] if "/tree/" in url else {"sha": "b" * 40}
        if "/tree/" in url:
            return [{"type": "file", "path": n, "size": len(b), "lfs": {"oid": sha(b), "size": len(b)},
                     **({"lastCommit": {"date": "2026-12-28T10:00:00.000Z"}} if "expand" in url else {})}
                    for n, b in self.fern.items()]
        return {"sha": "a" * 40}


class Lokal(Umgebung):
    def test_erste_sichtung_gilt_ab_dateizeit(self):
        F.lokal_pruefen()
        alt = F.pruefer()
        self.assertTrue(alt("M", "20261204-1000"))   # lief, bevor es die Datei gab
        self.assertFalse(alt("M", "20261224-1000"))

    def test_unbekanntes_modell_ist_nie_frueher(self):
        self.assertFalse(F.pruefer()("X", "20200101-0000"))

    def test_wechsel_und_rueckkehr(self):
        F.vermerken(["M"], "s1", "20261201-0000")
        F.vermerken(["M"], "s2", "20261210-0000")
        alt = F.pruefer()
        self.assertTrue(alt("M", "20261205-0000"))
        self.assertFalse(alt("M", "20261211-0000"))
        F.vermerken(["M"], "s1", "20261220-0000")  # zurück zur alten Datei
        alt = F.pruefer()
        self.assertFalse(alt("M", "20261205-0000"))
        self.assertTrue(alt("M", "20261211-0000"))

    def test_gemerkte_pruefsumme_geht_vor(self):
        F.vermerken(["M"], "s2", "20261210-1005")
        self.assertFalse(F.pruefer()("M", "20261210-1000", "s2"))  # llama hat sie erst im Lauf geholt
        self.assertTrue(F.pruefer()("M", "20261211-1000", "s1"))

    def test_verschobene_datei_ist_kein_wechsel(self):
        F.lokal_pruefen()
        neu = self.m / "gguf/M-GGUF/UD-Q4_K_M-20261228"
        self.ordner.rename(neu)
        self.ini.write_text(self.ini.read_text("utf-8").replace("UD-Q4_K_M/", "UD-Q4_K_M-20261228/"), "utf-8")
        F.lokal_pruefen()
        self.assertEqual(len(F.laden()["modelle"]["M"]["stand"]), 1)

    def test_wechsel_waehrend_der_pruefung(self):
        F.lokal_pruefen()
        echt = F.sha_datei

        def dazwischen(p, *a):  # der Job stellt um, während serve noch die alte Datei ansieht
            s = echt(p, *a)
            self.ini.write_text(self.ini.read_text("utf-8").replace(TEIL.format(1), "neu.gguf"), "utf-8")
            F.vermerken(["M"], "neu", "20261228-1800")
            return s
        with mock.patch.object(F, "sha_datei", dazwischen):
            F.lokal_pruefen()
        self.assertEqual(F.laden()["modelle"]["M"]["stand"][-1]["sha"], "neu")

    def test_rechnet_nicht_waehrend_ein_job_laeuft(self):
        F.lokal_pruefen(darf=lambda: False)
        self.assertEqual(F.laden()["modelle"], {})

    def test_pruefsumme_nur_einmal(self):
        F.lokal_pruefen()
        with mock.patch.object(F, "_rechnen", side_effect=AssertionError):
            F.lokal_pruefen()


class HuggingFace(Umgebung):
    def test_neue_fassung(self):
        F.lokal_pruefen()
        F.hf_pruefen()
        h = F.hinweis("M")
        self.assertTrue(h["neu"])
        self.assertEqual((h["repo"], h["revision"], h["bytes"], h["datum"]), ("unsloth/M-GGUF", "a" * 40, 5, "2026-12-28"))

    def test_gleiche_datei_kein_hinweis(self):
        self.fern["UD-Q4_K_M/" + TEIL.format(1)] = b"alt-1"
        F.lokal_pruefen()
        F.hf_pruefen()
        self.assertFalse((F.hinweis("M") or {}).get("neu"))

    def test_hinweis_verfaellt_nach_dem_wechsel(self):
        F.lokal_pruefen()
        F.hf_pruefen()
        F.vermerken(["M"], "ganz-neu", "20261229-0000")
        self.assertFalse((F.hinweis("M") or {}).get("neu"))

    def test_datierter_ordner_findet_das_repo(self):
        p = {"model": "/models/gguf/M-GGUF/UD-Q4_K_M-20261228/x.gguf"}
        self.assertEqual(modellinfo.repo_fuer("M", p, None)[0], "unsloth/M-GGUF")

    def test_repo_mit_der_datei_gewinnt(self):
        self.ordner.rename(self.ordner.with_name("Q4_K_M"))  # ohne „UD“ steht ggml-org vorn
        for i in (1, 2):
            (self.m / "gguf/M-GGUF/Q4_K_M" / TEIL.format(i)).rename(self.m / "gguf/M-GGUF/Q4_K_M" / f"M-Q4_K_M-0000{i}-of-00002.gguf")
        self.ini.write_text(self.ini.read_text("utf-8").replace("UD-Q4_K_M", "Q4_K_M"), "utf-8")
        self.fern = {"M-Q4_K_M.gguf": b"neu"}
        self.assertEqual(modellinfo.repos_fuer("M", {"model": "/models/gguf/M-GGUF/Q4_K_M/x.gguf"})[0], "ggml-org/M-GGUF")
        F.lokal_pruefen()
        F.hf_pruefen()
        self.assertEqual(F.hinweis("M")["repo"], "unsloth/M-GGUF")

    def einteilig(self):
        for i in (1, 2):
            (self.ordner / TEIL.format(i)).unlink()
        (self.m / "gguf/M-GGUF/M-Q8_0.gguf").write_bytes(b"alt")
        self.ini.write_text("[M]\nmodel = /models/gguf/M-GGUF/M-Q8_0.gguf\n", "utf-8")

    def test_andere_anbieter_sind_keine_neue_fassung(self):
        self.einteilig()
        self.anderes, self.fern = {"M-Q8_0.gguf": b"fremd"}, {"M-Q8_0.gguf": b"alt"}
        F.lokal_pruefen()
        F.hf_pruefen()
        self.assertEqual((F.hinweis("M")["repo"], F.hinweis("M")["neu"]), ("unsloth/M-GGUF", False))
        self.fern = {"M-Q8_0.gguf": b"neu"}  # das Repo ist jetzt bekannt
        F.hf_pruefen()
        self.assertEqual((F.hinweis("M")["repo"], F.hinweis("M")["neu"]), ("unsloth/M-GGUF", True))

    def test_mehrdeutig_bietet_nichts_an(self):
        self.einteilig()
        self.anderes, self.fern = {"M-Q8_0.gguf": b"fremd"}, {"M-Q8_0.gguf": b"neu"}
        F.lokal_pruefen()
        F.hf_pruefen()
        h = F.hinweis("M")
        self.assertFalse(h["neu"])
        self.assertEqual(sorted(h["mehrdeutig"]), ["ggml-org/M-GGUF", "unsloth/M-GGUF"])

    def test_gescheiterte_pruefung_gilt_nicht(self):
        F.lokal_pruefen()
        with mock.patch.object(modellinfo, "_hole", side_effect=OSError("weg")):
            F.hf_pruefen()
        d = F.laden()
        self.assertEqual((d["geprueft"], d["offen"]["M"]), (0, "Hugging Face nicht erreichbar"))
        F.hf_pruefen()
        self.assertTrue(F.laden()["geprueft"])
        self.assertEqual(F.laden()["offen"], {})

    def test_pruefung_waehrend_job_gilt_nicht(self):
        F.hf_pruefen(darf=lambda: False)
        self.assertEqual((F.laden()["geprueft"], F.laden()["offen"]["M"]), (0, "ein Job läuft"))

    def test_unsichtbare_datei_wird_gemeldet(self):
        self.ini.write_text("[M]\nmodel = /models/weg.gguf\n\n[H]\nhf = a/b:Q4_K_M\n", "utf-8")
        F.hf_pruefen()
        self.assertEqual((F.laden()["geprueft"], F.laden()["offen"]), (0, {"M": "Modelldatei nicht gefunden"}))

    def test_datei_fehlt_im_repo(self):
        self.fern = {"anderes-Q8_0.gguf": b"x"}
        F.lokal_pruefen()
        F.hf_pruefen()
        self.assertFalse((F.hinweis("M") or {}).get("neu"))

    def test_netzfehler_behaelt_alten_hinweis(self):
        F.lokal_pruefen()
        F.hf_pruefen()
        with mock.patch.object(modellinfo, "_hole", side_effect=OSError("weg")):
            F.hf_pruefen()
        self.assertTrue(F.hinweis("M")["neu"])

    def test_drafter_nur_als_hinweis(self):
        self.fern["dspark-M-Q8_0.gguf"] = b"d"
        F.lokal_pruefen()
        F.hf_pruefen()
        self.assertEqual(F.hinweis("M")["drafter"], "DSpark")
        self.ini.write_text(self.ini.read_text("utf-8").replace("[M]\n", "[M]\nspec-type = draft-mtp\n"), "utf-8")
        F.hf_pruefen()
        self.assertIsNone(F.hinweis("M")["drafter"])

    def test_ein_repo_wird_einmal_gefragt(self):
        F.lokal_pruefen()
        F.hf_pruefen()
        self.assertEqual(sum("recursive" in u and "unsloth" in u for u in self.anfragen), 1)


class Wertung(Daten):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(F, "RESULTS", self.res)
        p.start()
        self.addCleanup(p.stop)
        F.vermerken(["A"], "s1", "20261201-0000")
        F.vermerken(["A"], "s2", "20261228-1600")

    def test_alte_zaehlen_bis_neue_da_sind(self):
        self.voll("20261224-1000", sterne=3.0)
        e = self.eintraege()["A", "vulkan"]
        self.assertEqual(e["qualitaet"], 3.0)
        self.assertIn("aufgaben", e["frueher"])

    def test_nie_gemittelt(self):
        self.voll("20261224-1000", sterne=3.0)
        self.voll("20261228-1700", sterne=5.0)
        e = self.eintraege()["A", "vulkan"]
        self.assertEqual(e["qualitaet"], 5.0)
        self.assertEqual(e["frueher"], [])

    def test_unvollstaendiger_neuer_lauf_mischt_nicht(self):
        self.voll("20261224-1000", sterne=3.0)
        self.voll("20261228-1700", sterne=5.0, ohne=("code",))
        self.assertEqual(self.eintraege()["A", "vulkan"]["qualitaet"], 3.0)

    def test_laeufe_gleicher_fassung_werden_weiter_gemittelt(self):
        self.voll("20261228-1700", sterne=5.0)
        self.voll("20261228-1900", sterne=4.0)
        self.assertEqual(self.eintraege()["A", "vulkan"]["qualitaet"], 4.5)

    def test_rocm_uebernimmt_die_markierung(self):
        self.voll("20261224-1000")
        self.parcours("20261228-1700")
        self.assertEqual(self.eintraege()["A", "rocm"]["frueher"], ["aufgaben"])

    def test_parcours_markiert(self):
        self.voll("20261228-1700")
        self.parcours("20261224-1100")
        self.assertEqual(self.eintraege()["A", "vulkan"]["frueher"], ["parcours"])

    def texte(self, lauf, sterne):
        self.schreiben(f"schreiben/{lauf}/results.json", [
            {"model": "A", "backend": "vulkan", "aufgabe": "schreiben", "fall": f, "stars_auto": s, "energy_wh": 5.0} if s is not None else
            {"model": "A", "backend": "vulkan", "aufgabe": "schreiben", "fall": f, "energy_wh": 50.0} for f, s in sterne.items()])

    def werte(self):
        e = R._leerer_eintrag("A", "vulkan")
        with mock.patch("bearmetal_lib.schreiben.neu_pruefen", lambda d, r: r):
            items = R._lade_zeilen(self.res)
        R._sammle_qualitaet(R.fassung_waehlen(items, F.zuordnung()), lambda m, b: e)
        return e

    def test_ein_neuer_text_ersetzt_nicht_alle(self):
        self.texte("20261224-1000", {"a": 4, "b": 4, "c": 4})
        self.texte("20261228-1700", {"a": 1, "b": None})
        e = self.werte()
        self.assertEqual(sorted(e["stars"]["schreiben"]), [4, 4, 4])
        self.assertEqual((e["unrated"], e["wh"]["schreiben"], e["frueher"]), (1, [5.0] * 3, {"schreiben"}))
        self.texte("20261228-1800", {"a": 1, "b": 2, "c": 3})
        self.assertEqual(sorted(self.werte()["stars"]["schreiben"]), [1, 2, 3])

    def test_rueckkehr_bringt_alte_werte_zurueck(self):
        self.texte("20261224-1000", {"a": 4})
        self.texte("20261228-1700", {"a": 1})
        self.voll("20261224-1000", sterne=3.0)
        self.voll("20261228-1700", sterne=5.0)
        self.parcours("20261224-1100")
        self.parcours("20261228-1800")
        F.vermerken(["A"], "s1", "20261229-0000")
        self.assertEqual(self.werte()["stars"]["schreiben"], [4])
        e = self.eintraege()["A", "vulkan"]
        self.assertEqual((e["perf"]["_run"], e["frueher"]), ("20261224-1100", []))
        self.assertEqual(e["aufgaben"]["code"], 3.0)

    def test_eigene_halten_neue_werte_nicht_auf(self):
        self.voll("20261224-1000", sterne=3.0)
        f = self.res / "aufgaben/20261224-1000/results.json"
        z = json.loads(f.read_text("utf-8"))
        items = lambda: [(self.res / "aufgaben", {}, {**r, "_lauf": l}) for l, r in
                         [("20261224-1000", x) for x in z + [{**z[0], "aufgabe": "eigene"}]]
                         + [("20261228-1700", {**x, "stars_auto": 5.0}) for x in z]]
        out = R.fassung_waehlen(items(), F.zuordnung())
        self.assertEqual({r["stars_auto"] for _, _, r in out if r["aufgabe"] != "eigene"}, {5.0})
        self.assertEqual(sum(r["aufgabe"] == "eigene" for _, _, r in out), 1)

    def test_zwei_fruehere_fassungen_nicht_gemittelt(self):
        self.voll("20261224-1000", sterne=3.0)
        self.voll("20261228-1700", sterne=5.0)
        F.vermerken(["A"], "s3", "20261229-0000")
        self.assertEqual(self.eintraege()["A", "vulkan"]["qualitaet"], 5.0)

    def test_korrektheit_markiert(self):
        self.voll("20261228-1700")
        self.schreiben("korrektheit/20261224-1000/summary.json", [{"model": "A", "backend": "vulkan", "kv": "preset", "ppl": 5.0, "kld": 0.01}])
        self.assertEqual(self.eintraege()["A", "vulkan"]["frueher"], ["korrektheit"])
        self.assertEqual(assistent._korrektheit(), set())

    def test_text_nennt_modell(self):
        self.voll("20261224-1000")
        self.assertIn("A", R.frueher_text(list(self.eintraege().values())))

    def test_assistent_sieht_luecke(self):
        self.voll("20261224-1000")
        self.assertEqual(assistent._aufgaben_stand(), set())
        z = next(r for r in assistent.karten()[0]["zeilen"] if r["test"] == "aufgaben")["zellen"][0]
        self.assertEqual(z["s"], "offen")
        self.assertIn("früheren Fassung", z["info"])
        self.voll("20261228-1700")
        self.assertEqual(len(assistent._aufgaben_stand()), len(A.BEREICHE))


if __name__ == "__main__":
    unittest.main()
