"""Funde aus dem Code-Review zu 0.6.1: Jobs, Schreibzugriffe und Messen."""
import contextlib
import io
import json
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.request
from unittest import mock

from bearmetal_lib import (aufgabenlauf, common, hf_import as H, jobs, korrektheit as K, loeschen, modellinfo as MI, serve,
                           vergleich as V)
from bearmetal_lib import aufgaben as A
from bearmetal_lib.aufgaben import eigene, sandbox


def ordner(test) -> pathlib.Path:
    t = tempfile.TemporaryDirectory()
    test.addCleanup(t.cleanup)
    return pathlib.Path(t.name)


class Modellinfo(unittest.TestCase):
    def test_sampling_ohne_trennzeichen(self):
        w = MI._sampling_aus_text("Use Temperature=0.6, TopP=0.95, TopK=20, MinP=0 and PresencePenalty=1.5")
        self.assertEqual({k: v["erste"] for k, v in w.items()},
                         {"temperature": 0.6, "top_p": 0.95, "top_k": 20, "min_p": 0, "presence_penalty": 1.5})

    def test_unbegrenztes_n_predict_gibt_keinen_unsinnigen_vorschlag(self):
        mess = {"vram": {}, "vram_veraltet": False, "kv": {}, "abbrueche": 5, "laeufe": 10}
        with mock.patch.object(MI, "_messungen", return_value=mess), \
                mock.patch.object(MI, "preset_von", return_value=({"n-predict": "-1", "ctx-size": "8192"}, True)):
            vs = MI.vorschlaege("Qwen4", {"hf": {}, "gguf": {}}, "x")
        z = next(v["zeilen"] for v in vs if v["art"] == "tokens")
        self.assertEqual(z, [f"n-predict = {MI.STANDARD_GRENZE * 2}"])


class Import(unittest.TestCase):
    def test_zahlen_bleiben_genau(self):
        self.assertEqual([H._zahl(x) for x in (0.001, 0.975, 1.005, 1.0, 0.6)], ["0.001", "0.975", "1.005", "1.0", "0.6"])

    def test_drafter_sind_keine_quantisierung(self):
        api = {"siblings": [{"rfilename": "X-Q8_0.gguf", "size": 29e9}, {"rfilename": "dflash-X-Q8_0.gguf", "size": 2e9},
                            {"rfilename": "dspark-X-Q5_K_M.gguf", "size": 1e9}]}
        with mock.patch.object(H, "_hole", return_value=api):
            self.assertEqual([(q["quant"], q["gb"]) for q in H.quantisierungen("a/X")["quants"]], [("Q8_0", 29.0)])

    def test_name_muss_sich_testen_lassen(self):
        for name in ("Qwen & Co #1", "-x", "a|b"):
            with self.assertRaises(ValueError, msg=name):
                H.pruefen(f"[{name}]\nhf = a/b:Q4\n", [])
        self.assertEqual(H.pruefen("[Qwen4 · Test 1]\nhf = a/b:Q4\n", []), "Qwen4 · Test 1")


class Jobs(unittest.TestCase):
    def setUp(self):
        self.st = {"jobs": [], "angehalten": False}
        for p in (mock.patch.object(jobs, "_load", lambda: self.st), mock.patch.object(jobs, "_save"),
                  mock.patch.object(jobs, "tick"), mock.patch.object(jobs, "job_view", lambda i: i)):
            p.start()
            self.addCleanup(p.stop)

    def test_abweichender_container_gilt_fuer_alle_jobs(self):
        with mock.patch.dict(jobs.CONFIG, {"container": "anders", "llama_port": 9000}):
            jobs._einreihen(["loeschen", "--model=Q"], "x")
            jobs._einreihen(["vergleichen", "--aufraeumen"], "x")
            jobs._einreihen(["parcours", "--container", "anders", "--port", "9000"], "x")
        self.assertEqual([j["argv"] for j in self.st["jobs"]],
                         [["loeschen", "--model=Q", "--container", "anders", "--port", "9000"],
                          ["vergleichen", "--aufraeumen", "--container", "anders", "--port", "9000"],
                          ["parcours", "--container", "anders", "--port", "9000"]])

    def test_uebernommene_aenderungen_bleiben_bekannt(self):
        self.st["jobs"] = [{"id": "alt", "argv": ["anpassen", "--model=Q"], "status": "fertig"}] + [
            {"id": f"p{i}", "argv": ["parcours"], "status": "fertig"} for i in range(60)]
        jobs._einreihen(["parcours"], "x")
        ids = [j["id"] for j in self.st["jobs"]]
        self.assertIn("alt", ids)
        self.assertEqual(sum(i.startswith("p") for i in ids), 50)

    def test_fremder_prozess_mit_gleicher_nummer(self):
        proc = ordner(self)
        for pid, zeile in ((7, b"python\0-c\0x\0/data/results/jobs/20261201-1000-p.log\0"), (8, b"/usr/sbin/cron\0-f\0")):
            (proc / str(pid)).mkdir()
            (proc / str(pid) / "cmdline").write_bytes(zeile)
        self.assertTrue(jobs._ist_job(7, "20261201-1000", proc))
        self.assertFalse(jobs._ist_job(8, "20261201-1000", proc))
        self.assertFalse(jobs._ist_job(9, "20261201-1000", proc))


class Sperre(unittest.TestCase):
    def setUp(self):
        self.datei = ordner(self) / ".lauf.lock"
        self.fcntl = types.SimpleNamespace(LOCK_EX=2, LOCK_NB=4, LOCK_UN=8, flock=lambda fh, was: None)
        for p in (mock.patch.object(common, "LOCK_FILE", self.datei), mock.patch.dict(sys.modules, {"fcntl": self.fcntl}),
                  mock.patch.object(common, "_lock_fh", None)):
            p.start()
            self.addCleanup(p.stop)

    def test_sperrdatei_von_root_blockiert_die_warteschlange_nicht(self):
        self.datei.write_text("1")
        self.datei.chmod(0o444)
        self.addCleanup(self.datei.chmod, 0o666)
        self.assertIsNone(common.lock_holder())

    def test_sperrdatei_gehoert_dem_eigentlichen_benutzer(self):
        with mock.patch.object(common, "owner_ids", return_value=(1000, 1000)), \
                mock.patch.object(common.os, "chown", create=True) as chown:
            common.bench_lock()
            common._lock_fh.close()
        chown.assert_called_once_with(self.datei, 1000, 1000)

    def test_derselbe_prozess_sperrt_sich_nicht_selbst_aus(self):
        common.bench_lock()
        self.addCleanup(common._lock_fh.close)
        self.fcntl.flock = mock.Mock(side_effect=BlockingIOError)
        common.bench_lock()

    def test_ohne_recht_zum_uebergeben_laeuft_der_benchmark_trotzdem(self):
        with mock.patch.object(common, "owner_ids", return_value=(1000, 1000)), \
                mock.patch.object(common.os, "chown", create=True, side_effect=PermissionError):
            common.bench_lock()
        common._lock_fh.close()

    def test_schreibende_befehle_nehmen_die_sperre(self):
        class Gesperrt(Exception):
            pass
        for fn, argv in ((H.main, ["--datei", "x"]), (H.anpassen_main, ["--model", "Q", "--setzen=temp=1"]),
                         (loeschen.main, ["--model", "Q", "--ini"]), (V.main, ["--aufraeumen"])):
            m = sys.modules[fn.__module__]
            with self.subTest(fn=f"{fn.__module__}.{fn.__name__}"), \
                    mock.patch.object(m, "bench_lock", side_effect=Gesperrt, create=True), self.assertRaises(Gesperrt):
                fn(argv)


class Ruecksicherung(unittest.TestCase):
    def test_zweiter_stopp_unterbricht_sie_nicht(self):
        alt = signal.getsignal(signal.SIGINT)
        self.addCleanup(signal.signal, signal.SIGINT, alt)
        d = ordner(self)
        ini, neu = d / "models.ini", d / "neu.txt"
        ini.write_text("[Q]\nhf = a/b:Q4\n", "utf-8")
        neu.write_text("[N]\nhf = a/n:Q4\n", "utf-8")
        faelle = {"anpassen": lambda: H.anpassen_main(["--model", "Q", "--setzen=temp=1"]),
                  "import": lambda: H.main(["--datei", str(neu)]),
                  "loeschen": lambda: loeschen._ini_entfernen("Q", ini, K.load_presets(ini), None, 1)}
        for name, fn in faelle.items():
            signal.signal(signal.SIGINT, signal.default_int_handler)
            gesehen = []
            with self.subTest(name), mock.patch.object(H, "_ini_pfad", return_value=ini), \
                    mock.patch.object(H, "_compose_args"), \
                    mock.patch.object(H, "_neu_starten", side_effect=RuntimeError("kaputt")), \
                    mock.patch.object(H, "zurueckspielen", lambda *a: gesehen.append(signal.getsignal(signal.SIGINT))):
                try:
                    fn()
                except SystemExit:
                    pass
                self.assertEqual(gesehen, [signal.SIG_IGN])
            ini.write_text("[Q]\nhf = a/b:Q4\n", "utf-8")


class Loeschen(unittest.TestCase):
    def test_messzeit_bleibt_beim_umschreiben(self):
        f = ordner(self) / "summary.json"
        f.write_text("[]", "utf-8")
        os.utime(f, (1_700_000_000, 1_700_000_000))
        loeschen._json_schreiben(f, [1])
        self.assertEqual((json.loads(f.read_text("utf-8")), int(f.stat().st_mtime)), ([1], 1_700_000_000))


class Server(unittest.TestCase):
    def test_nur_json_anfragen(self):
        srv = serve.http.server.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def senden(typ):
            r = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/api/queue/pause", b'{"an": true}',
                                       {"Content-Type": typ})
            try:
                return urllib.request.urlopen(r, timeout=10).status
            except urllib.error.HTTPError as e:
                e.close()
                return e.code
        with mock.patch.object(jobs, "pause") as pause, mock.patch.object(jobs, "queue_view", return_value={}):
            self.assertEqual(senden("text/plain"), 400)
            pause.assert_not_called()
            self.assertEqual(senden("application/json; charset=utf-8"), 200)
            pause.assert_called_once_with(True)


class Vergleich(unittest.TestCase):
    def test_aus_geht_nicht_wenn_es_global_eingestellt_ist(self):
        with self.assertRaisesRegex(ValueError, r"\[\*\]"):
            V.varianten("mtp", ["aus"], {"spec-type": "draft-mtp"}, None, {"spec-type": "draft-mtp"})
        self.assertEqual(len(V.varianten("mtp", ["aus"], {"spec-type": "draft-mtp"}, None, {"ctx-size": "8192"})), 2)

    def test_dauer_nur_aus_vollstaendigen_laeufen(self):
        r = ordner(self)

        def lauf(name, bereiche, sek, profil="schnell"):
            (r / "aufgaben" / name).mkdir(parents=True)
            (r / "aufgaben" / name / "results.json").write_text(json.dumps(
                [{"model": "Q", "backend": "vulkan", "aufgabe": b, "profil": profil, "wall_s": sek, "modell_load_s": 20,
                  "suite": A.VERSIONEN[b], "n": A.anzahl("schnell", b)}
                 for b in bereiche]), "utf-8")
        lauf("20261201-1000", V.BEREICHE_SCHNELL, 100)
        lauf("20261202-1000", ["kontext"], 60)
        (r / "jobs").mkdir()
        (r / "jobs" / "queue.json").write_text(json.dumps({"jobs": [
            {"argv": ["parcours", "--models", "Q", "--backends", "vulkan"], "status": "fertig", "start": 1, "ende": 401},
            {"argv": ["parcours", "--models", "Q", "--backends", "vulkan", "--only", "chat"], "status": "fertig",
             "start": 1, "ende": 11}]}), "utf-8")
        with mock.patch.object(V, "RESULTS", r):
            self.assertEqual(V._aufgaben_s("Q", "vulkan", False), len(V.BEREICHE_SCHNELL) * 100 + 20)
            self.assertIsNone(V._aufgaben_s("Q", "vulkan", True))  # kein Lauf mit Code
            self.assertEqual(V._parcours_s("Q", "vulkan"), 400)


class Korrektheit(unittest.TestCase):
    def test_drafter_ist_nicht_das_modell(self):
        c = ordner(self)
        s = c / "models--a--X" / "snapshots" / "1"
        s.mkdir(parents=True)
        for n in ("X-35B-A3B-UD-Q4_K_M.gguf", "mtp-X-35B.gguf", "dflash-X.gguf"):
            (s / n).write_text("")
        info = types.SimpleNamespace(env={"LLAMA_CACHE": str(c)}, to_host=pathlib.Path, to_container=str)
        self.assertEqual(pathlib.Path(K.resolve_model({"hf": "a/X"}, info)).name, "X-35B-A3B-UD-Q4_K_M.gguf")


class Aufgaben(unittest.TestCase):
    def _lauf(self, pruefung) -> list:
        out = ordner(self)
        task = types.SimpleNamespace(id="agent/x", tools=None, prompt="p", max_tokens=10, seed=1, meta={}, check=pruefung)
        args = types.SimpleNamespace(ohne_neustart=True, models=["Q"], bereiche=["agent"], limits={}, max_tokens=10,
                                     profil="schnell", satz="aktuell", seed=1, greedy=False)
        antwort = {"content": '{"nummern": 1001}', "finish": "stop", "wall_s": 1.0, "gen_tok": 5, "reasoning": "",
                   "prompt_tok": 5, "tg_tok_s": 50.0, "pp_tok_s": 500.0}
        with mock.patch.object(aufgabenlauf, "ask", return_value=antwort), \
                mock.patch.object(aufgabenlauf, "all_tasks", return_value=[(0, task)]), \
                contextlib.redirect_stdout(io.StringIO()):
            return aufgabenlauf.run_combo(args, None, "vulkan", "Q", out, types.SimpleNamespace(sandbox=None))[1]

    def test_unpassende_antwort_bricht_den_lauf_nicht_ab(self):
        versuche = self._lauf(lambda text, env: (1.0, ", ".join(map(str, json.loads(text)["nummern"]))))
        self.assertEqual((versuche[0]["score"], versuche[0]["status"]), (0.0, "falsch"))
        self.assertIn("TypeError", versuche[0]["detail"])

    def test_fehlendes_docker_zaehlt_nicht_als_falsche_antwort(self):
        def pruefung(text, env):
            raise FileNotFoundError("docker")
        with self.assertRaises(FileNotFoundError):
            self._lauf(pruefung)

    def test_ungueltiges_muster_wird_benannt(self):
        f = ordner(self) / "a.json"
        fall = {"frage": "x", "referenz": "x", "pruefung": {"art": "regex", "muster": "("}}
        f.write_text(json.dumps(fall), "utf-8")
        with self.assertRaisesRegex(ValueError, "a.json"):
            eigene.lade(f)


class Sandbox(unittest.TestCase):
    def test_zeitlimit_raeumt_den_container_weg(self):
        for aufruf in (lambda s: s.shell("/w", "x"), lambda s: s.run_tests("def f(): pass", "f", [])):
            rufe = []

            def run(cmd, **k):
                rufe.append(cmd)
                if cmd[1] == "run":
                    raise subprocess.TimeoutExpired(cmd, 1)
            with mock.patch.object(sandbox.subprocess, "run", run):
                aufruf(sandbox.Sandbox("docker", 1))
            name = rufe[0][rufe[0].index("--name") + 1]
            self.assertEqual(rufe[1], ["docker", "rm", "-f", name])
            # als Prozess 1 ignoriert das Programm das SIGTERM von timeout: eine Shell muss davor stehen
            i = rufe[0].index(sandbox.IMAGE)
            self.assertEqual(rufe[0][i + 1:i + 3], ["sh", "-c"])
            self.assertIn("timeout", rufe[0][i + 3])

    def test_beendet_durch_timeout_heisst_zeitlimit(self):
        r = subprocess.CompletedProcess([], 143, "", "")
        with mock.patch.object(sandbox.subprocess, "run", return_value=r):
            self.assertIn("Zeitlimit", sandbox.Sandbox("docker", 1).run_tests("x", "f", [])["fehler"])
            self.assertIn("Zeit-", sandbox.Sandbox("docker", 1).shell("/w", "x")["ausgabe"])


if __name__ == "__main__":
    unittest.main()
