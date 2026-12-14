import os
import pathlib
import tempfile
import unittest
from unittest import mock

from bearmetal_lib import hf_import as H, jobs, modell_page

INI = "[*]\r\nctx-size = 8192\r\n\r\n[Qwen4]\r\nmodel = /m/q.gguf\r\ntemp = 0.8\r\n# top-k = 5\r\n\r\n[Andere]\r\nmodel = /m/a.gguf\r\n"


class Sicherung(unittest.TestCase):
    def test_nur_zehn_neueste(self):
        d = pathlib.Path(tempfile.mkdtemp())
        ini = d / "models.ini"
        ini.write_text("x", "utf-8")
        for i in range(12):
            (d / f"models.ini.bak-20261201-0000{i:02d}").write_text("alt", "utf-8")
        neu = H.sicherung(ini)
        reste = sorted(p.name for p in d.glob("models.ini.bak-*"))
        self.assertEqual(len(reste), 10)
        self.assertIn(neu.name, reste)
        self.assertNotIn("models.ini.bak-20261201-000000", reste)


class WerteSetzen(unittest.TestCase):
    def test_ersetzen_und_ergaenzen(self):
        neu = H.werte_setzen(INI, "Qwen4", {"temp": "1", "top-k": "20"})
        self.assertIn("[Qwen4]\r\nmodel = /m/q.gguf\r\ntemp = 1\r\ntop-k = 20\r\n# top-k = 5\r\n\r\n[Andere]", neu)
        self.assertTrue(neu.endswith("[Andere]\r\nmodel = /m/a.gguf\r\n"))

    def test_unbekannt_und_stern(self):
        for name in ("Gibtsnicht", "*"):
            with self.assertRaises(ValueError):
                H.werte_setzen(INI, name, {"temp": "1"})


class Job(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp())
        self.ini = self.d / "models.ini"
        self.ini.write_bytes(INI.encode())
        self.neu = mock.Mock()
        for p in (mock.patch.dict(os.environ, {"BEARMETAL_MODELS_INI": str(self.ini)}),
                  mock.patch.object(H, "_compose_args", lambda c: "args"),
                  mock.patch.object(H, "_neu_starten", self.neu), mock.patch.object(H, "WARTEN_S", 0),
                  mock.patch("time.sleep", lambda s: None)):
            p.start()
            self.addCleanup(p.stop)

    def test_erfolg(self):
        with mock.patch.object(H, "_live", lambda port: ["Qwen4"]):
            H.anpassen_main(["--model=Qwen4", "--setzen=temp=1", "--setzen=top-k=20"])
        t = self.ini.read_text("utf-8")
        self.assertIn("temp = 1", t)
        self.assertIn("top-k = 20", t)
        self.assertEqual(self.neu.call_count, 1)
        self.assertEqual(len(list(self.d.glob("models.ini.bak-*"))), 1)

    def test_llama_kommt_nicht_hoch(self):
        with mock.patch.object(H, "_live", lambda port: []), self.assertRaises(SystemExit):
            H.anpassen_main(["--model=Qwen4", "--setzen=temp=1"])
        self.assertEqual(self.ini.read_bytes(), INI.encode())
        self.assertEqual(self.neu.call_count, 2)


class Einreihen(unittest.TestCase):
    VS = [{"art": "sampling", "titel": "S", "zeilen": ["temp = 1", "top-k = 20"]},
          {"art": "vision", "titel": "V", "zeilen": ["mmproj = <Pfad zur mmproj-Datei>"]}]

    def setUp(self):
        self.argv = []
        for p in (mock.patch.object(jobs, "import_schreibbar", return_value={"ok": True, "datei": "", "grund": ""}),
                  mock.patch.object(jobs, "_einreihen", side_effect=lambda a, n: self.argv.append(a) or {"name": n}),
                  mock.patch.object(jobs, "_load", return_value={"jobs": []}),
                  mock.patch("bearmetal_lib.modellinfo.vorschlaege", return_value=self.VS),
                  mock.patch("bearmetal_lib.modellinfo.gespeichert", return_value={"x": 1}),
                  mock.patch("bearmetal_lib.modellinfo.preset_von", return_value=({}, True))):
            p.start()
            self.addCleanup(p.stop)

    def test_vorschlag_vom_server(self):
        jobs.enqueue_anpassen("Qwen4", "sampling", "S")
        self.assertEqual(self.argv[-1], ["anpassen", "--model=Qwen4", "--setzen=temp=1", "--setzen=top-k=20"])

    def test_platzhalter_und_unbekannt(self):
        for art, titel in (("vision", "V"), ("sampling", "falsch")):
            with self.assertRaises(ValueError):
                jobs.enqueue_anpassen("Qwen4", art, titel)

    def test_ohne_eigenen_eintrag(self):
        with mock.patch("bearmetal_lib.modellinfo.preset_von", return_value=({}, False)), self.assertRaises(ValueError):
            jobs.enqueue_anpassen("Qwen4", "sampling", "S")


class Seite(unittest.TestCase):
    def test_bleibt_im_reiter_modelle(self):
        h = modell_page.page("Qwen4")
        self.assertIn("/modelle", h)
        self.assertNotIn("← Berichte", h)
        self.assertIn("<a href='/modelle' class=on>", h)


if __name__ == "__main__":
    unittest.main()


from bearmetal_lib import modellinfo  # noqa: E402

TABELLE = """We recommend:

| Scenario | Temperature | Top_p | Max New Tokens |
|---|---:|---:|---:|
| Agentic and tool-use tasks | 1.0 | 0.95 | 65,536 |
| Reasoning and chat tasks | 0.6 | 0.95 | 262,144 |
"""


class ModellkarteTest(unittest.TestCase):
    def test_sampling_tabelle(self):
        s = modellinfo._sampling_aus_text(TABELLE)
        self.assertEqual(s["temperature"], {"erste": 1.0, "alle": [0.6, 1.0]})
        self.assertEqual(s["top_p"], {"erste": 0.95, "alle": [0.95]})
        self.assertNotIn("max_new_tokens", s)

    def test_basis_aus_karte_vor_gguf_kopf(self):
        antworten = {"/api/models/b/N-GGUF": {"siblings": [], "cardData": {"base_model": "N/N-33B"}},
                     "/b/N-GGUF/raw/main/README.md": "",
                     "/N/N-33B/raw/main/generation_config.json": {"temperature": 0.6},
                     "/N/N-33B/raw/main/README.md": TABELLE}
        with mock.patch.object(modellinfo, "_hole",
                               lambda url, als_json=True: antworten[url.replace(modellinfo.HF, "")]):
            i = modellinfo.hf_info("b/N-GGUF", "N/N-33B-Base")
        self.assertEqual(i["basis"], "N/N-33B")
        self.assertEqual(i["generation_config"], {"temperature": 0.6})


class SchonGesetzt(unittest.TestCase):
    """Ein übernommener Vorschlag darf nicht weiter angeboten werden."""

    def _vs(self, preset):
        mess = {"kv": {"vulkan": {"typ": "q8_0", "kld": 0.13, "rauschen": 0.0}}, "vram_gb": None, "vram": {}, "vram_veraltet": False, "abbruch": {},
                "abbrueche": 0, "laeufe": 0}
        with mock.patch.object(modellinfo, "preset_von", return_value=(preset, True)), \
             mock.patch.object(modellinfo, "_messungen", return_value=mess), \
             mock.patch.object(modellinfo, "_vram_gesamt", return_value=None):
            return [v["art"] for v in modellinfo.vorschlaege("gemma-chat", {})]

    def test_kv_noch_offen(self):
        self.assertIn("kv", self._vs({"hf": "x", "cache-type-k": "q8_0", "cache-type-v": "q8_0"}))

    def test_kv_schon_uebernommen(self):
        self.assertNotIn("kv", self._vs({"hf": "x", "cache-type-k": "f16", "cache-type-v": "f16"}))

    def test_zahl_gleich(self):
        with mock.patch.object(modellinfo, "preset_von", return_value=({"hf": "x", "spec-type": "draft-mtp", "temp": "1"}, True)), \
             mock.patch.object(modellinfo, "_messungen", return_value={"kv": {}, "vram_gb": None, "vram": {}, "vram_veraltet": False, "abbruch": {}, "abbrueche": 0, "laeufe": 0}), \
             mock.patch.object(modellinfo, "_vram_gesamt", return_value=None):
            vs = modellinfo.vorschlaege("m", {"hf": {"generation_config": {"temperature": 1.0}}})
        self.assertNotIn("sampling", [v["art"] for v in vs])
