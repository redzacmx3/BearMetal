"""Stufe 3: Einstellungen vergleichen (reine Funktionen)."""
import unittest

from bearmetal_lib import loeschen as L, vergleich as V

P = {"hf": "a/b:Q4", "ubatch-size": "2048", "batch-size": "2048", "ctx-size": "65536",
     "spec-type": "draft-mtp", "cache-type-k": "q8_0", "cache-type-v": "q8_0"}


class Varianten(unittest.TestCase):
    def test_ubatch_setzt_beide(self):
        v = V.varianten("ubatch", ["1024", "4096"], P)
        self.assertEqual([x["nr"] for x in v], [0, 1, 2])
        self.assertEqual(v[1]["werte"], {"ubatch-size": "1024", "batch-size": "1024"})

    def test_referenzwert_und_doppelte_fallen_weg(self):
        v = V.varianten("ubatch", ["2048", "1024", "1024"], P)
        self.assertEqual([x["werte"].get("ubatch-size") for x in v[1:]], ["1024"])

    def test_hoechstens_vier(self):
        with self.assertRaises(ValueError):
            V.varianten("top-k", ["1", "2", "3", "4", "5"], P)

    def test_mtp_aus_entfernt_zeile(self):
        v = V.varianten("mtp", ["aus"], P)
        self.assertEqual(v[1]["werte"], {"spec-type": None, "spec-draft-n-max": None})

    def test_mtp_nur_mit_spec_type(self):
        self.assertNotIn("mtp", V.verfuegbar({"hf": "a/b:Q4"}))
        self.assertIn("mtp", V.verfuegbar(P))

    def test_entwurfsmodus(self):
        self.assertEqual(V.varianten("draft-art", ["greedy", "probabilistic"], P)[1:],
                         [{"nr": 1, "werte": {"spec-draft-sampling": "probabilistic"}}])  # greedy ist der Standard
        self.assertEqual(V.werte_vorschlag("draft-art", P), ["probabilistic"])
        with self.assertRaises(ValueError):
            V.varianten("draft-art", ["zufall"], P)

    def test_entwurf_mindestwahrscheinlichkeit(self):
        self.assertEqual([v["werte"] for v in V.varianten("p-min", ["0", "0.4"], P)[1:]], [{"spec-draft-p-min": "0.4"}])
        self.assertEqual(V.werte_vorschlag("p-min", P), ["0.2", "0.4", "0.6"])
        with self.assertRaises(ValueError):
            V.varianten("p-min", ["1.5"], P)

    def test_entwurfs_optionen_nur_mit_spec_type(self):
        for k in ("draft-art", "p-min"):
            self.assertNotIn(k, V.verfuegbar({"hf": "a/b:Q4"}))
            self.assertIn(k, V.verfuegbar(P))

    def test_kv_setzt_k_und_v(self):
        self.assertEqual(V.varianten("kv", ["f16"], P)[1]["werte"], {"cache-type-k": "f16", "cache-type-v": "f16"})

    def test_ctx_vorschlag_nur_was_passt(self):
        self.assertEqual(V.werte_vorschlag("ctx", P, ctx_passt=[32768, 65536]), ["32768"])

    def test_ungueltiger_wert(self):
        with self.assertRaises(ValueError):
            V.varianten("ubatch", ["viel"], P)

    def test_testname(self):
        self.assertEqual(V.testname("Qwen4 - Fast", 2), "Qwen4 - Fast · Test 2")
        self.assertTrue(V.ist_testname("Qwen4 - Fast · Test 2"))
        self.assertFalse(V.ist_testname("Qwen4 - Fast"))

    def test_zahlen_gleich_referenz(self):
        v = V.varianten("temp", ["1", "0.7"], {"hf": "a/b:Q4", "temp": "1.0"})
        self.assertEqual([x["werte"]["temp"] for x in v[1:]], ["0.7"])

    def test_unbekannte_einstellung(self):
        with self.assertRaises(ValueError):
            V.varianten("ngl", ["1"], P)


def m(gen=40, pp=900, sterne=None, pm=None, vram=20, fehler=(), ab=None, ctx=65536):
    return {"gen": gen, "pp": pp, "antwort_s": 30, "vram_gb": vram, "energie_wh": 10, "sterne": sterne,
            "sterne_pm": pm, "ctx": ctx, "fehler": list(fehler), "abgebrochen": ab}


class Auswertung(unittest.TestCase):
    def test_messwerte_aus_parcours(self):
        s = {"chat": {"tg_tok_s": 40}, "gen": {"tg_tok_s": 41.5}, "pp16384": {"pp_tok_s": 950},
             "agent": {"total_s": 12}, "vram_peak_mib": 20480, "energy_wh": 3.2, "ctx": 65536, "errors": []}
        w = V.messwerte(s, None)
        self.assertEqual((w["gen"], w["pp"], w["vram_gb"], w["antwort_s"]), (41.5, 950, 20.0, 12))
        self.assertIsNone(w["abgebrochen"])

    def test_messwerte_sterne_gewichtet(self):
        rows = [{"bereich": "agent", "stars_auto": 5.0, "ci95": 0.2},
                {"bereich": "kontext", "stars_auto": 4.0, "ci95": 0.4}]
        w = V.messwerte(None, rows)
        self.assertAlmostEqual(w["sterne_pm"], 0.3)
        self.assertTrue(4.0 < w["sterne"] < 5.0)

    def test_messwerte_laden_fehlgeschlagen(self):
        w = V.messwerte({"errors": ["load: HTTP Error 500"], "vram_peak_mib": 18000}, None)
        self.assertEqual(w["abgebrochen"], "Laden fehlgeschlagen")

    def test_messwerte_vram_voll(self):
        w = V.messwerte({"errors": ["agent: proxy error"], "vram_peak_mib": 32200, "gen": {"tg_tok_s": 30}},
                        None, karte_gb=32)
        self.assertEqual(w["abgebrochen"], "VRAM voll")

    def test_gleichauf_tempo_fuenf_prozent(self):
        self.assertTrue(V.gleichauf("gen", m(gen=40), m(gen=41.9)))
        self.assertFalse(V.gleichauf("gen", m(gen=40), m(gen=42.1)))

    def test_gleichauf_sterne_mit_streuung(self):
        self.assertTrue(V.gleichauf("sterne", m(sterne=4.5, pm=0.3), m(sterne=4.7, pm=0.1)))
        self.assertFalse(V.gleichauf("sterne", m(sterne=4.2, pm=0.1), m(sterne=4.7, pm=0.1)))

    def test_vram_nie_gleichauf(self):
        self.assertFalse(V.gleichauf("vram_gb", m(vram=20), m(vram=20.1)))

    def test_sieger_muss_alle_backends_schlagen(self):
        e = {0: {"vulkan": m(pp=900), "rocm": m(pp=900)}, 1: {"vulkan": m(pp=1200), "rocm": m(pp=910)}}
        self.assertIsNone(V.sieger("ubatch", e, 32)["nr"])

    def test_sieger_klar(self):
        e = {0: {"vulkan": m(pp=900)}, 1: {"vulkan": m(pp=1200)}, 2: {"vulkan": m(pp=1000)}}
        self.assertEqual(V.sieger("ubatch", e, 32)["nr"], 1)

    def test_abgebrochen_nie_sieger(self):
        e = {0: {"vulkan": m(pp=900)}, 1: {"vulkan": m(pp=1200, ab="VRAM voll")}}
        self.assertIsNone(V.sieger("ubatch", e, 32)["nr"])

    def test_kein_sieger_heisst_behalten(self):
        e = {0: {"vulkan": m(gen=40)}, 1: {"vulkan": m(gen=40.5)}}
        self.assertIn("behalten", V.sieger("draft", e, 32)["grund"])

    def test_ctx_groesster_der_passt(self):
        e = {0: {"vulkan": m(ctx=65536, vram=22)}, 1: {"vulkan": m(ctx=131072, vram=26)},
             2: {"vulkan": m(ctx=262144, vram=31)}}
        self.assertEqual(V.sieger("ctx", e, 32)["nr"], 1)

    def test_qualitaet_sterne_klar_schlechter_verliert(self):
        e = {0: {"vulkan": m(sterne=4.8, pm=0.1)}, 1: {"vulkan": m(sterne=4.2, pm=0.1)}}
        self.assertIsNone(V.sieger("kv", e, 32)["nr"])

    def test_qualitaet_sterne_klar_besser_gewinnt(self):
        e = {0: {"vulkan": m(sterne=4.2, pm=0.1)}, 1: {"vulkan": m(sterne=4.8, pm=0.1)}}
        self.assertEqual(V.sieger("kv", e, 32)["nr"], 1)

    def test_referenz_abgebrochen_kein_vergleich(self):
        e = {0: {"vulkan": m(ab="Laden fehlgeschlagen")}, 1: {"vulkan": m(pp=1200)}}
        self.assertIsNone(V.sieger("ubatch", e, 32)["nr"])


INI = ("[*]\nctx-size = 8192\n\n[Qwen4 - Fast]\nhf = a/b:Q4\nspec-type = draft-mtp\ntemp = 0.7\n\n"
       "# Kommentar\n[Andere]\nmodel = /m/a.gguf\n")


class Testeintrag(unittest.TestCase):
    def test_kopie_mit_werten(self):
        t = V.testabschnitt(INI, "Qwen4 - Fast", 1, {"temp": "1.0", "spec-type": None})
        self.assertTrue(t.startswith("[Qwen4 - Fast · Test 1]\n"))
        self.assertIn("temp = 1.0", t)
        self.assertNotIn("spec-type", t)
        self.assertIn("hf = a/b:Q4", t)
        self.assertNotIn("Kommentar", t)
        self.assertNotIn("Andere", t)

    def test_neuer_schluessel_wird_ergaenzt(self):
        self.assertIn("top-k = 40", V.testabschnitt(INI, "Qwen4 - Fast", 1, {"top-k": "40"}))

    def test_crlf(self):
        t = V.testabschnitt(INI.replace("\n", "\r\n"), "Qwen4 - Fast", 2, {"temp": "1.0"})
        self.assertTrue(t.startswith("[Qwen4 - Fast · Test 2]\n"))
        self.assertNotIn("\r", t)

    def test_unbekanntes_modell(self):
        with self.assertRaises(ValueError):
            V.testabschnitt(INI, "Fehlt", 1, {"temp": "1"})

    def test_reste(self):
        text = INI + "\n[Qwen4 - Fast · Test 3]\nhf = a/b:Q4\n"
        self.assertEqual(V.reste(text), ["Qwen4 - Fast · Test 3"])

    def test_entfernen_trifft_nur_testabschnitt(self):
        text = INI + "\n[Qwen4 - Fast · Test 1]\nhf = a/b:Q4\n"
        self.assertEqual(L.abschnitt_entfernen(text, "Qwen4 - Fast · Test 1").strip(), INI.strip())

    def test_vergleich_ordner_wird_beim_loeschen_nicht_durchsucht(self):
        self.assertIn("vergleich", L.NICHT_DURCHSUCHEN)


if __name__ == "__main__":
    unittest.main()
