import unittest
from unittest import mock

from bearmetal_lib import rangliste as R


def eintrag(model, backend, aufgaben, dauer=None, ci=None, n=3, antwort=None, wh=5.0, tempo=80.0, gesamt=80.0, eff=50.0,
            q=None, q_ci=0.1):
    return {"model": model, "backend": backend, "aufgaben": aufgaben, "dauer": dauer or {t: 1.0 for t in aufgaben},
            "ci": ci or {t: 0.0 for t in aufgaben}, "n_aufgaben": {t: 1 for t in aufgaben},
            "n_faelle": {t: n for t in aufgaben}, "profil": {t: "schnell" for t in aufgaben},
            "antwort_s": antwort, "wh_avg": wh, "tempo": tempo, "gesamt": gesamt, "effizienz": eff, "vram_gb": 20.0,
            "qualitaet": q if q is not None else sum(aufgaben.values()) / len(aufgaben), "qualitaet_ci": q_ci, "wh": {t: wh for t in aufgaben},
            "perf": {}, "kld": None, "ppl_delta": None}


def gebiet(entries, key):
    return next(r for r in R.empfehlungen(entries) if r["key"] == key)


class Gleichstand(unittest.TestCase):
    def test_zaehlt_gleich_gute_modelle(self):
        r = gebiet([eintrag("A", "vulkan", {"agent": 5.0}, {"agent": 0.5}), eintrag("B", "vulkan", {"agent": 5.0}),
                    eintrag("C", "vulkan", {"agent": 5.0}), eintrag("D", "vulkan", {"agent": 3.0})], "agenten")
        self.assertEqual(r["best"]["model"], "A")
        self.assertIn("gleichauf mit 2 weiteren Modellen", r["hinweis"])
        self.assertIn("nur 3 Aufgaben", r["hinweis"])

    def test_klarer_sieger_ohne_gleichstand(self):
        r = gebiet([eintrag("A", "vulkan", {"agent": 5.0}, n=18), eintrag("B", "vulkan", {"agent": 3.0}, n=18),
                    eintrag("C", "vulkan", {"agent": 2.0}, n=18)], "agenten")
        self.assertEqual(r["hinweis"], "")

    def test_anderes_backend_weicht_bei_wenigen_aufgaben_ab(self):
        r = gebiet([eintrag("A", "rocm", {"agent": 5.0}), eintrag("A", "vulkan", {"agent": 3.0}),
                    eintrag("B", "rocm", {"agent": 2.0})], "agenten")
        self.assertIn("vulkan 3.0 ★", r["hinweis"])
        self.assertIn("Zufall", r["hinweis"])

    @mock.patch.object(R, "SATZ_AKTIV", ["v3"])  # im aktuellen Satz ist die Qualität beider Backends dieselbe Messung
    def test_allrounder_backend_in_der_schwankung(self):
        r = gebiet([eintrag("A", "rocm", {"agent": 4.8}, gesamt=86, q_ci=0.05),
                    eintrag("A", "vulkan", {"agent": 4.4}, gesamt=80, q_ci=0.57)], "allrounder")
        self.assertIn("Backend", r["hinweis"])


class Ueberschrift(unittest.TestCase):
    @mock.patch.object(R, "SATZ_AKTIV", ["v3"])
    def test_nennt_kein_backend_bei_gleichstand(self):
        from bearmetal_lib import start
        a = eintrag("A", "rocm", {"agent": 4.8}, gesamt=86, q_ci=0.05)
        knapp = eintrag("A", "vulkan", {"agent": 4.4}, gesamt=80, q_ci=0.57)
        klar = eintrag("A", "vulkan", {"agent": 3.0}, gesamt=60, q_ci=0.1)
        self.assertNotIn("Rocm", start._held(R.empfehlungen([a, knapp]))[0])
        self.assertIn("auf Rocm", start._held(R.empfehlungen([a, klar]))[0])


class Chat(unittest.TestCase):
    def test_denkzeit_zaehlt(self):
        r = gebiet([eintrag("Denker", "rocm", {"agent": 4.0}, antwort=35.0, tempo=95),
                    eintrag("Fix", "vulkan", {"agent": 4.1}, antwort=1.8, tempo=78),
                    eintrag("Klug", "vulkan", {"agent": 4.8}, antwort=8.0, tempo=80)], "chat")
        self.assertEqual(r["best"]["model"], "Fix")
        self.assertIn("1.8 s je Antwort", r["wert"])
        self.assertEqual(r["alt"]["model"], "Klug")

    def test_zu_schlecht_oder_ungemessen_zaehlt_nicht(self):
        r = gebiet([eintrag("Schlecht", "rocm", {"agent": 3.0}, antwort=1.0), eintrag("Ohne", "rocm", {"agent": 5.0})], "chat")
        self.assertIsNone(r["best"])


class Sparsam(unittest.TestCase):
    def test_nennt_den_kleinsten_verbrauch(self):
        r = gebiet([eintrag("Gut", "rocm", {"agent": 4.8}, wh=9.0, eff=69), eintrag("Klein", "vulkan", {"agent": 4.1}, wh=1.3, eff=60),
                    eintrag("Schlecht", "vulkan", {"agent": 2.5}, wh=0.9, eff=None)], "sparsam")
        self.assertEqual(r["best"]["model"], "Gut")
        self.assertIn("Klein | vulkan", r["hinweis"])
        self.assertIn("1.3 Wh", r["hinweis"])

    def test_text_behauptet_nicht_den_kleinsten_verbrauch(self):
        from bearmetal_lib import start
        self.assertNotIn("am wenigsten", start.SAGT["sparsam"])


if __name__ == "__main__":
    unittest.main()
