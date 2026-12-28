"""Neue Fassung laden: Fortsetzen, Prüfsumme, Umstellen der models.ini und Rückweg."""
import http.server
import pathlib
import threading
import unittest
from unittest import mock

from bearmetal_lib import aktualisieren as U, fassungen as F, hf_import as H, jobs, modellinfo
from tests.test_fassungen import ORDNER, TEIL, Umgebung, sha

REV = "a" * 40


class Server(http.server.BaseHTTPRequestHandler):
    inhalt, bereiche, abbruch = {}, [], 0

    def do_GET(self):
        b = self.inhalt.get(self.path.split("/resolve/" + REV + "/")[-1])
        if b is None:
            return self.send_error(404)
        r = self.headers.get("Range")
        type(self).bereiche.append(r)
        ab = int(r[6:-1]) if r else 0
        self.send_response(206 if r else 200)
        self.send_header("Content-Length", str(len(b) - ab))
        self.end_headers()
        if type(self).abbruch:  # Verbindung bricht nach der Hälfte ab
            type(self).abbruch -= 1
            self.wfile.write(b[ab:ab + (len(b) - ab) // 2])
            return self.close_connection
        self.wfile.write(b[ab:])

    def log_message(self, *a):
        pass


class Laden(Umgebung):
    def setUp(self):
        super().setUp()
        Server.inhalt, Server.bereiche, Server.abbruch = self.fern, [], 0
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.neu, self.geladen = mock.Mock(), mock.Mock()
        for p in (mock.patch.object(U, "HF", f"http://127.0.0.1:{srv.server_port}"),
                  mock.patch.object(U, "PAUSE_S", 0), mock.patch.object(U, "_heute", lambda: "20261228"),
                  mock.patch.object(H, "_compose_args", lambda c: "args"), mock.patch.object(H, "_neu_starten", self.neu),
                  mock.patch.object(H, "_live", lambda port: ["M", "M - Fast"]), mock.patch.object(H, "_vorladen", self.geladen),
                  mock.patch.object(H, "WARTEN_S", 0), mock.patch.object(jobs, "live_models", lambda *a: [])):
            p.start()
            self.addCleanup(p.stop)
        self.ziel = self.m / "gguf/M-GGUF/UD-Q4_K_M-20261228"
        self.vorher = self.ini.read_bytes()

    def lauf(self):
        U.main(["--model=M", f"--revision={REV}"])

    def test_erfolg(self):
        self.lauf()
        self.assertEqual((self.ziel / TEIL.format(1)).read_bytes(), b"neu-1")
        self.assertEqual((self.ordner / TEIL.format(1)).read_bytes(), b"alt-1")  # alte Datei bleibt
        self.assertTrue((self.ziel / TEIL.format(2)).samefile(self.ordner / TEIL.format(2)))  # gleicher Teil nicht geladen
        self.assertEqual(len(Server.bereiche), 1)
        p = modellinfo.presets()[0]
        self.assertEqual({p["M"]["model"], p["M - Fast"]["model"]}, {f"/models/{ORDNER}-20261228/{TEIL.format(1)}"})
        self.assertEqual(p["M - Fast"]["reasoning"], "off")
        self.assertEqual(len(list(self.m.glob("models.ini.bak-*"))), 1)
        self.geladen.assert_called_once()
        self.assertTrue(F.pruefer()("M - Fast", "20261224-1000"))

    def test_abbruch_wird_fortgesetzt(self):
        self.fern["UD-Q4_K_M/" + TEIL.format(1)] = b"x" * 1000
        Server.abbruch = 1
        self.lauf()
        self.assertEqual(Server.bereiche, [None, "bytes=500-"])
        self.assertEqual((self.ziel / TEIL.format(1)).stat().st_size, 1000)

    def test_falsche_pruefsumme(self):
        self.fern = dict(self.fern)  # Hugging Face nennt weiter die richtige Summe, der Server liefert anderes
        Server.inhalt = {**self.fern, "UD-Q4_K_M/" + TEIL.format(1): b"boese"}
        with self.assertRaises(SystemExit):
            self.lauf()
        self.assertEqual(self.ini.read_bytes(), self.vorher)
        self.assertFalse((self.ziel / TEIL.format(1)).exists())
        self.assertEqual(list(self.ziel.glob("*.teil")), [])
        self.neu.assert_not_called()

    def test_modell_laedt_nicht_zurueck(self):
        self.geladen.side_effect = OSError("HTTP 500")
        with self.assertRaises(SystemExit):
            self.lauf()
        self.assertEqual(self.ini.read_bytes(), self.vorher)
        self.assertEqual(self.neu.call_count, 2)
        self.assertEqual(F.laden()["modelle"].get("M"), None)

    def test_zu_wenig_platz(self):
        with mock.patch.object(U.shutil, "disk_usage", return_value=mock.Mock(free=U.RESERVE)), self.assertRaises(SystemExit):
            self.lauf()
        self.assertEqual(Server.bereiche, [])

    def anderer_tag(self):
        p = mock.patch.object(U, "_heute", lambda: "20261230")
        p.start()
        self.addCleanup(p.stop)

    def gross(self):
        self.fern["UD-Q4_K_M/" + TEIL.format(1)] = b"x" * 1000

    def test_fortsetzen_an_einem_anderen_tag(self):
        self.gross()
        Server.abbruch = 99
        with mock.patch.object(U, "VERSUCHE", 1), mock.patch.object(U, "laden", side_effect=KeyboardInterrupt), self.assertRaises(SystemExit):
            self.lauf()
        Server.abbruch = 0
        (self.ziel / U.teilname(TEIL.format(1), sha(b"x" * 1000))).write_bytes(b"x" * 600)
        F.lokal_pruefen()
        F.hf_pruefen()
        self.anderer_tag()
        p = U.plan("M")
        self.assertEqual((p["bytes"], p["ordner"]), (400, self.ziel.name))
        self.lauf()
        self.assertEqual(Server.bereiche, ["bytes=600-"])

    def test_nach_gescheiterter_probe_nicht_neu_laden(self):
        self.geladen.side_effect = OSError("HTTP 500")
        with self.assertRaises(SystemExit):
            self.lauf()
        self.geladen.side_effect = None
        self.anderer_tag()
        self.lauf()
        self.assertEqual(len(Server.bereiche), 1)
        self.assertIn(self.ziel.name, modellinfo.presets()[0]["M"]["model"])

    def test_dritte_fassung_am_selben_tag_ueberschreibt_nichts(self):
        self.lauf()
        for inhalt in (b"neu-2", b"neu-3"):
            self.fern["UD-Q4_K_M/" + TEIL.format(1)] = inhalt
            self.lauf()
        self.assertEqual((self.ziel / TEIL.format(1)).read_bytes(), b"neu-1")
        self.assertIn(self.ziel.name + "-3", modellinfo.presets()[0]["M"]["model"])

    def test_schreibfehler_verdirbt_nichts(self):
        self.gross()
        ziel = self.m / "x.gguf"
        teil = ziel.with_name(U.teilname(ziel.name, sha(b"x" * 1000)))
        url = f"{U.HF}/r/resolve/{REV}/UD-Q4_K_M/{TEIL.format(1)}"
        echt, n = open, []

        class Halb:  # schreibt die Hälfte und meldet dann einen Fehler
            def __init__(self, f): self.f = f
            def __enter__(self): return self
            def __exit__(self, *a): self.f.close()
            def write(self, b):
                self.f.write(b[:len(b) // 2])
                raise OSError(5, "E/A-Fehler")
        def oeffnen(p, mode="r", *a, **k):
            f = echt(p, mode, *a, **k)
            if pathlib.Path(p) == teil and mode in ("wb", "ab") and not n:
                n.append(1)
                return Halb(f)
            return f
        with mock.patch.object(U, "open", oeffnen, create=True):
            U.laden(url, ziel, 1000, sha(b"x" * 1000))
        self.assertEqual(ziel.read_bytes(), b"x" * 1000)

    def test_ordner_ohne_quant_findet_repo(self):
        self.assertEqual(modellinfo.repos_fuer("M", {"model": "/models/gguf/M-GGUF/fassung-20261228/M-qat.gguf"}), ["ggml-org/M-GGUF", "unsloth/M-GGUF"])

    def test_plan_nennt_mitbenutzer(self):
        F.lokal_pruefen()
        F.hf_pruefen()
        p = U.plan("M")
        self.assertEqual((p["bytes"], p["eintraege"], p["revision"]), (5, ["M", "M - Fast"], REV))
        self.assertTrue(p["laden"])

    def test_plan_ohne_neue_fassung(self):
        with self.assertRaises(ValueError):
            U.plan("M")


class Ziel(unittest.TestCase):
    def test_ordner(self):
        z = lambda p: U.zielordner(pathlib.PurePosixPath(p), "20261228").as_posix()
        self.assertEqual(z("/g/R-GGUF/UD-Q4_K_M/R-UD-Q4_K_M-00001-of-00002.gguf"), "/g/R-GGUF/UD-Q4_K_M-20261228")
        self.assertEqual(z("/g/R-GGUF/UD-Q4_K_M-20261201/R-UD-Q4_K_M.gguf"), "/g/R-GGUF/UD-Q4_K_M-20261228")
        self.assertEqual(z("/g/R-GGUF/UD-Q4_K_M-20261228/R-UD-Q4_K_M.gguf"), "/g/R-GGUF/UD-Q4_K_M-20261228-2")
        self.assertEqual(z("/g/R-GGUF/R-UD-Q8_K_XL.gguf"), "/g/R-GGUF/UD-Q8_K_XL-20261228")


class Einreihen(unittest.TestCase):
    def test_nur_mit_bestaetigter_revision(self):
        argv = []
        plan = {"revision": REV, "laden": True, "eintraege": ["M"], "platz_ok": True}
        with mock.patch.object(jobs, "import_schreibbar", return_value={"ok": True}), mock.patch.object(U, "plan", return_value=plan), \
                mock.patch.object(jobs, "_load", return_value={"jobs": []}), \
                mock.patch.object(jobs, "_einreihen", side_effect=lambda a, n: argv.append(a) or {"name": n}):
            with self.assertRaises(ValueError):
                jobs.enqueue_aktualisieren("M", "b" * 40)
            jobs.enqueue_aktualisieren("M", REV)
        self.assertEqual(argv, [["aktualisieren", "--model=M", f"--revision={REV}"]])


if __name__ == "__main__":
    unittest.main()
