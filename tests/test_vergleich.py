"""Stufe 3: Einstellungen vergleichen (reine Funktionen)."""
import unittest

from bearmetal_lib import vergleich as V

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


if __name__ == "__main__":
    unittest.main()
