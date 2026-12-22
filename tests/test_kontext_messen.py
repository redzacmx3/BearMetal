import json
import unittest
from unittest import mock

from bearmetal_lib import modell_page, modellinfo as M

GESAMT = 31.86
INKLING = {"vulkan": {131072: 24.03, 262144: 24.8}, "rocm": {131072: 25.27, 262144: 30.86}}


def arten(vs):
    return [(v["art"], v["zeilen"]) for v in vs]


class KontextRegel(unittest.TestCase):
    def test_inkling_512k_passt_nicht_auf_rocm(self):
        vs = M._kontext_regel(524288, 1048576, INKLING, GESAMT)
        self.assertEqual(arten(vs), [("kontext", ["ctx-size = 262144"])])
        self.assertIn("rocm", vs[0]["text"])
        self.assertNotIn("vulkan etwa", vs[0]["text"])

    def test_inkling_256k_kein_groesserer_kontext(self):  # 30,9 von 31,9 GB: nur die Warnung „fast voll“
        self.assertEqual(arten(M._kontext_regel(262144, 1048576, INKLING, GESAMT)), [("kontext", ["ctx-size = 131072"])])

    def test_nur_vulkan_rechnet_hoch(self):
        vs = M._kontext_regel(262144, 1048576, {"vulkan": INKLING["vulkan"]}, GESAMT)
        self.assertEqual(arten(vs), [("kontext", ["ctx-size = 524288"])])
        self.assertIn("26,3 GB", vs[0]["text"])

    def test_backend_ohne_messung_beim_neuen_kontext(self):
        vs = M._kontext_regel(262144, 1048576, {"vulkan": {131072: 24.0, 262144: 24.8}, "rocm": {131072: 25.3}}, GESAMT)
        self.assertEqual(arten(vs), [("messen", [])])
        self.assertIn("rocm", vs[0]["text"])

    def test_eine_messung_braucht_reserve(self):
        self.assertEqual(arten(M._kontext_regel(65536, 262144, {"vulkan": {65536: 20.0}}, GESAMT)),
                         [("kontext", ["ctx-size = 131072"])])
        self.assertEqual(M._kontext_regel(65536, 262144, {"vulkan": {65536: 28.5}}, GESAMT), [])

    def test_trainiert_erreicht(self):
        self.assertEqual(M._kontext_regel(262144, 262144, {"vulkan": {262144: 20.0}}, GESAMT), [])


class CtxZurZeit(unittest.TestCase):
    verlauf = [(100, 131072, 262144), (200, 262144, 524288)]

    def test_zeiten(self):
        self.assertEqual(M._ctx_zur_zeit(self.verlauf, 50, 524288), 131072)
        self.assertEqual(M._ctx_zur_zeit(self.verlauf, 150, 524288), 262144)
        self.assertEqual(M._ctx_zur_zeit(self.verlauf, 250, 524288), 524288)
        self.assertEqual(M._ctx_zur_zeit([], 50, 65536), 65536)
        self.assertIsNone(M._ctx_zur_zeit([(100, None, 262144)], 50, 262144))


class ParcoursMitCtx(unittest.TestCase):
    def test_ctx_aus_summary(self):
        d = M.RESULTS / "parcours" / "20990101-0000"
        d.mkdir(parents=True, exist_ok=True)
        try:
            (d / "summary.json").write_text(json.dumps([
                {"model": "Ink", "backend": "vulkan", "ctx": 131072, "vram_peak_mib": 24 * 1024, "errors": []},
                {"model": "Ink", "backend": "rocm", "ctx": 131072, "vram_peak_mib": 30 * 1024, "errors": ["load: x"]}]))
            with mock.patch.object(M, "_ctx_verlauf", return_value=[]):
                m = M._messungen("Ink", aktuell_ctx=262144)
        finally:
            (d / "summary.json").unlink()
            d.rmdir()
        self.assertEqual(m["vram"], {"vulkan": {131072: 24.0}})


class HinweisOhneKnopf(unittest.TestCase):
    def test_messen_ohne_uebernehmen(self):
        vs = [{"art": "messen", "titel": "Nach der Änderung erst messen", "text": "t", "zeilen": [], "quelle": "q"}]
        with mock.patch.object(M, "vorschlaege", return_value=vs), \
             mock.patch.object(M, "preset_von", return_value=({}, True)), \
             mock.patch("bearmetal_lib.jobs.import_schreibbar", return_value={"ok": True, "grund": ""}):
            html = modell_page._vorschlaege_html("Ink", {"x": 1})
        self.assertNotIn("uebernehmen(this)", html)
        self.assertIn("/lauf", html)


class VramVoll(unittest.TestCase):
    abbruch = {"rocm": {"ctx": 65536, "vram": 31.85, "zeit": 2, "fehler": ["agent: HTTP 500: proxy error"]}}
    vram = {"vulkan": {65536: 31.69}}

    def test_warnung_mit_halbem_kontext(self):
        vs = M._kontext_regel(65536, 262144, self.vram, GESAMT, self.abbruch)
        self.assertEqual(arten(vs), [("kontext", ["ctx-size = 32768"])])
        self.assertIn("rocm", vs[0]["text"])
        self.assertEqual(vs[0]["titel"], "VRAM voll, Parcours abgebrochen")

    def test_fehler_ohne_vollen_vram_zaehlt_nicht(self):
        abbruch = {"rocm": {"ctx": 65536, "vram": 25.0, "zeit": 2, "fehler": ["agent: timeout"]}}
        self.assertEqual(M._kontext_regel(65536, 262144, {"vulkan": {65536: 29.0}}, GESAMT, abbruch), [])

    def test_alter_kontext_zaehlt_nicht(self):
        abbruch = {"rocm": {**self.abbruch["rocm"], "ctx": 131072}}
        self.assertEqual(M._kontext_regel(65536, 262144, {"vulkan": {65536: 29.0}}, GESAMT, abbruch), [])

    def test_messungen_merkt_abbruch(self):
        d = M.RESULTS / "parcours" / "20990101-0001"
        d.mkdir(parents=True, exist_ok=True)
        try:
            (d / "summary.json").write_text(json.dumps([
                {"model": "G", "backend": "rocm", "ctx": 65536, "vram_peak_mib": 31.85 * 1024, "errors": ["agent: x"]}]))
            with mock.patch.object(M, "_ctx_verlauf", return_value=[]):
                m = M._messungen("G", aktuell_ctx=65536)
        finally:
            (d / "summary.json").unlink()
            d.rmdir()
        self.assertEqual((m["abbruch"]["rocm"]["ctx"], round(m["abbruch"]["rocm"]["vram"], 2)), (65536, 31.85))
        self.assertEqual(m["vram"], {})

    def test_spaeter_sauber_gelaufen(self):
        import os, time
        alt, neu = M.RESULTS / "parcours" / "20990101-0002", M.RESULTS / "parcours" / "20990101-0003"
        try:
            for d, err in ((alt, ["agent: x"]), (neu, [])):
                d.mkdir(parents=True, exist_ok=True)
                (d / "summary.json").write_text(json.dumps([{"model": "G", "backend": "rocm", "ctx": 65536,
                                                             "vram_peak_mib": 31.8 * 1024, "errors": err}]))
            os.utime(alt / "summary.json", (time.time() - 100, time.time() - 100))
            with mock.patch.object(M, "_ctx_verlauf", return_value=[]):
                m = M._messungen("G", aktuell_ctx=65536)
        finally:
            for d in (alt, neu):
                (d / "summary.json").unlink()
                d.rmdir()
        self.assertEqual(m["abbruch"], {})
