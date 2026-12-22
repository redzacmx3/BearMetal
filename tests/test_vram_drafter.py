import unittest
from unittest import mock

from bearmetal_lib import modellinfo as M
from bearmetal_lib import vergleich as V

KARTE = 31.86


def e(gen, pp, antwort, vram, **k):
    return dict({"gen": gen, "pp": pp, "antwort_s": antwort, "vram_gb": vram, "energie_wh": 30.0, "abgebrochen": None}, **k)


# echte Werte vom 21.12.: Muse Glimmer, Referenz 4096, dann 512, 1024, 2048
MUSE = {0: {"vulkan": e(36.782, 1178, 50.7, 25.33), "rocm": e(33.993, 1310, 52.7, 28.35)},
        1: {"vulkan": e(36.765, 1138, 51.1, 23.11), "rocm": e(34.07, 1334, 51.6, 23.44)},
        2: {"vulkan": e(36.734, 1186, 50.6, 23.79), "rocm": e(34.035, 1387, 51.6, 24.13)},
        3: {"vulkan": e(36.743, 1189, 50.6, 25.16), "rocm": e(33.975, 1376, 51.8, 25.53)}}


class WenigerVram(unittest.TestCase):
    def test_gleich_schnell_mit_weniger_vram_gewinnt(self):
        s = V.sieger("ubatch", MUSE, KARTE, ["vulkan", "rocm"])
        self.assertEqual(s["nr"], 2)
        self.assertIn("weniger VRAM", s["grund"])
        self.assertIn("rocm 24.1 statt 28.4 GB", s["grund"])

    def test_langsameres_einlesen_zaehlt_nicht_als_gleich(self):
        erg = {0: {"rocm": e(86, 3298, 21.5, 28.2)}, 1: {"rocm": e(86, 2777, 21.6, 26.1)}}
        self.assertIsNone(V.sieger("ubatch", erg, KARTE)["nr"])

    def test_unter_einem_gb_ist_kein_grund(self):
        erg = {0: {"rocm": e(86, 3298, 21.5, 28.2)}, 1: {"rocm": e(86, 3298, 21.5, 27.5)}}
        self.assertIsNone(V.sieger("ubatch", erg, KARTE)["nr"])

    def test_nicht_bei_qualitaet(self):
        erg = {0: {"rocm": e(86, 3298, 21.5, 28.2, sterne=5.0, sterne_pm=0.1)},
               1: {"rocm": e(86, 3298, 21.5, 24.0, sterne=5.0, sterne_pm=0.1)}}
        self.assertIsNone(V.sieger("kv", erg, KARTE)["nr"])


class AufgabenZeilen(unittest.TestCase):
    def test_echte_zeilen_heissen_aufgabe(self):
        rows = [{"aufgabe": "agent", "stars_auto": 5.0, "ci95": 0.2}, {"aufgabe": "kontext", "stars_auto": 4.0, "ci95": 0.4}]
        self.assertAlmostEqual(V.messwerte({}, rows)["sterne"], 4.6)


class VramKnapp(unittest.TestCase):
    INKLING = {"vulkan": {262144: 23.3, 524288: 28.7}, "rocm": {262144: 24.8, 524288: 31.5}}

    def test_warnt_trotz_fehlerfreiem_lauf(self):
        v = M._kontext_regel(524288, 1048576, self.INKLING, KARTE, None, 1024)
        self.assertEqual(v[0]["titel"], "VRAM fast voll")
        self.assertEqual(v[0]["zeilen"], ["ctx-size = 262144"])
        self.assertIn("rocm 31,5 GB", v[0]["text"])

    def test_grosser_batch_wird_zuerst_verkleinert(self):
        v = M._kontext_regel(131072, 262144, {"rocm": {131072: 30.9}}, KARTE, None, 4096)
        self.assertEqual(v[0]["zeilen"], ["ubatch-size = 1024", "batch-size = 1024"])

    def test_genug_frei_keine_warnung(self):
        self.assertEqual(M._kontext_regel(262144, 262144, self.INKLING, KARTE, None, 1024), [])


class Drafter(unittest.TestCase):
    GLIMMER = ["Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf", "dflash-Muse-Glimmer-1.5-30B-Q4_K_M.gguf", "dflash/dflash-x-Q8_0.gguf"]

    def test_erkennt_dflash_und_mtp(self):
        self.assertEqual(M.drafter(self.GLIMMER)["spec-type"], "draft-dflash2")
        self.assertEqual(M.drafter(["MTP/mtp-Gemma.gguf"])["spec-type"], "draft-mtp")
        self.assertEqual(M.drafter(["dspark-Inkling-Q8_0.gguf"])["spec-type"], "draft-dspark")
        self.assertIsNone(M.drafter(["modell.gguf", "dflash.md"]))

    def test_anleitung_geht_vor_dateiliste(self):
        d = M.drafter(["MTP/dflash-Qwen4.gguf", "MTP/mtp-Qwen4.gguf"], {"spec-type": "draft-mtp", "spec-draft-n-max": "2"})
        self.assertEqual(d, {"spec-type": "draft-mtp", "spec-draft-n-max": "2"})

    def test_ohne_hf_kein_automatischer_drafter(self):
        d = M.drafter(self.GLIMMER)
        self.assertNotIn("mtp", V.verfuegbar({"model": "/models/x.gguf"}, d))

    def test_vergleich_ohne_spec_type(self):
        d = M.drafter(self.GLIMMER)
        self.assertIn("mtp", V.verfuegbar({"hf": "a/b"}, d))
        v = V.varianten("mtp", ["an"], {"hf": "a/b"}, d)
        self.assertEqual(v[1]["werte"], d)

    def test_ohne_drafter_bleibt_es_aus(self):
        self.assertNotIn("mtp", V.verfuegbar({"hf": "a/b"}))


UNSLOTH = """
| `temperature`        |           1.0 |               0.7 |

```bash
export LLAMA_CACHE="x"
./llama.cpp/llama-cli \\
    -hf unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL \\
    --spec-type draft-mtp --spec-draft-n-max 2 \\
    --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU \\
    --temp 1.0 --port 8001
```

```bash
hf download x --local-dir y --spec-type falsch
```
"""


class UnslothDoku(unittest.TestCase):
    def test_link_aus_der_karte(self):
        k = ("[a](https://unsloth.ai/docs/models/qwen4/train) [b](https://unsloth.ai/docs/models/qwen4) "
             "[c](https://unsloth.ai/docs/models/qwen4#mtp) https://unsloth.ai/docs/desktop")
        self.assertEqual(M.doku_link(k), "https://unsloth.ai/docs/models/qwen4")
        self.assertIsNone(M.doku_link("https://evil.example/docs/models/qwen4"))

    def test_optionen_nur_aus_llama_befehlen_und_ohne_pfade(self):
        self.assertEqual(M.doku_optionen(UNSLOTH), {"spec-type": "draft-mtp", "spec-draft-n-max": "2", "load-mode": "mmap",
                                                    "lazy-mode": "on", "override-tensor": "per_layer_token_embd=CPU"})

    def vorschlaege(self, preset, hf):
        with mock.patch.object(M, "preset_von", return_value=(preset, True)), \
             mock.patch.object(M, "_messungen", return_value={"abbrueche": 0, "laeufe": 0, "kv": {}, "vram": {}, "vram_veraltet": False}), \
             mock.patch.object(M, "_vram_gesamt", return_value=KARTE):
            return M.vorschlaege("X", {"hf": hf, "gguf": {}})

    def test_vorschlag_nennt_quelle_und_nur_fehlendes(self):
        hf = {"repo": "unsloth/x", "doku_quelle": "https://unsloth.ai/docs/models/qwen4", "doku_optionen": M.doku_optionen(UNSLOTH)}
        v = [x for x in self.vorschlaege({"load-mode": "mmap", "lazy-mode": "on"}, hf) if x["art"] == "doku"]
        self.assertEqual(v[0]["zeilen"], ["override-tensor = per_layer_token_embd=CPU"])
        self.assertIn("unsloth.ai/docs/models/qwen4", v[0]["quelle"])
        self.assertEqual([x for x in self.vorschlaege(M.doku_optionen(UNSLOTH), hf) if x["art"] == "doku"], [])

    def test_tabelle_mit_einer_zeile_je_wert(self):
        s = M._sampling_aus_text("set `presence_penalty=1.5` for small quants\n\n| Setting | Thinking | Fast |\n|---|--:|--:|\n"
                                 "| `temperature` | 1.0 | 0.7 |\n| `presence_penalty` | 0.0 (Off) | 1.5 |\n")
        self.assertEqual(s["temperature"], {"erste": 1.0, "alle": [0.7, 1.0]})
        self.assertEqual(s["presence_penalty"]["erste"], 0.0)

    def test_genauigkeitstabelle_ist_kein_sampling(self):
        s = M._sampling_aus_text("| Quant | Top-P |\n|---|---|\n| Q4 | 66.257 |\n| Q5 | 0.95 |\n")
        self.assertEqual(s["top_p"]["alle"], [0.95])

    def test_drafter_bei_fester_datei_ohne_zeilen_zum_uebernehmen(self):
        v = [x for x in self.vorschlaege({"model": "/m/i.gguf"}, {"repo": "unsloth/i", "dateien": ["dspark-I-Q8_0.gguf"]}) if x["art"] == "mtp"]
        self.assertEqual(v[0]["zeilen"], [])
        self.assertIn("model-draft", v[0]["text"])

    def test_dflash_vorschlag(self):
        v = self.vorschlaege({"hf": "unsloth/g"}, {"repo": "unsloth/g", "dateien": Drafter.GLIMMER})
        self.assertIn("spec-type = draft-dflash2", v[0]["zeilen"])


if __name__ == "__main__":
    unittest.main()
