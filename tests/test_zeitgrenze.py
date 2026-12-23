"""Zeitgrenzen: 15 Minuten je Antwort, 30 je Werkzeug-Aufgabe. Abgebrochenes zählt 0, die Zeit bleibt erhalten."""
import argparse
import http.server
import json
import pathlib
import tempfile
import threading
import time
import unittest
from unittest import mock

from bearmetal_lib import aufgabenlauf as L
from bearmetal_lib.aufgaben import Task


class Llama(http.server.BaseHTTPRequestHandler):
    """Antwortet auf „schnell“ sofort, auf „hängt“ erst nach 5 s, mit Werkzeugen immer mit einem Aufruf nach 0,2 s."""
    getrennt = []

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = d["messages"][0]["content"]
        m = {"content": "ok"}
        if d.get("tools"):
            time.sleep(0.2)
            m = {"content": "", "tool_calls": [{"id": "1", "function": {"name": "x", "arguments": "{}"}}]}
        elif "hängt" in text:
            self.connection.settimeout(5)
            try:
                if self.connection.recv(1) == b"":
                    Llama.getrennt.append(text)
            except OSError:
                pass
            return
        out = json.dumps({"choices": [{"message": m, "finish_reason": "stop"}], "timings": {"predicted_n": 7}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


class Welt:
    def call(self, name, args):
        return {"ok": 1}


def aufgabe(name, prompt, tools=None):
    t = Task(id=f"code/{name}", bereich="code", prompt=prompt, check=lambda a, env: (1.0, "gut"), reference="", seed=1,
             tools=tools, world_factory=lambda **_: Welt())
    t.meta = {"max_schritte": 25}
    return t


class Zeitgrenze(unittest.TestCase):
    def setUp(self):
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Llama)
        self.srv.handle_error = lambda *a: None  # der Abbruch ist hier gewollt
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = pathlib.Path(tmp.name)

    def lauf(self, aufgaben, **grenzen):
        args = argparse.Namespace(port=self.srv.server_address[1], timeout=30, greedy=False, ohne_neustart=True, bereiche=["code"], limits={},
                                  max_tokens=100, profil="schnell", seed=1, models=["M"], **grenzen)
        with mock.patch.object(L, "all_tasks", lambda a, b: [(0, t) for t in aufgaben]):
            rows, attempts = L.run_combo(args, None, "vulkan", "M", self.out, L.Env(None))
        L.write_report(rows, attempts, self.out, args)
        return rows[0], {a["aufgabe"]: a for a in attempts}

    def test_antwort_zu_langsam(self):
        Llama.getrennt.clear()
        row, a = self.lauf([aufgabe("lang", "hängt"), aufgabe("kurz", "schnell")], antwort_s=0.5, aufgabe_s=5)
        self.assertEqual((a["code/lang"]["status"], a["code/lang"]["score"]), ("Zeitlimit", 0.0))
        self.assertGreaterEqual(a["code/lang"]["wall_s"], 0.5)
        self.assertEqual(a["code/kurz"]["status"], "ok")
        self.assertEqual((row["score"], row["zeitlimit"]), (0.5, 1))
        self.assertGreaterEqual(row["wall_s"], 0.5)
        self.assertNotIn("error", row)
        time.sleep(0.2)
        self.assertEqual(Llama.getrennt, ["hängt"])  # Verbindung ist zu, llama kann aufhören
        self.assertIn("Zeitlimit", (self.out / "index.html").read_text(encoding="utf-8"))

    def test_werkzeug_aufgabe_ueber_alle_schritte(self):
        _, a = self.lauf([aufgabe("viele", "schnell", tools=[{}])], antwort_s=5, aufgabe_s=1)
        x = a["code/viele"]
        self.assertEqual((x["status"], x["score"]), ("Zeitlimit", 0.0))
        self.assertTrue(0.9 <= x["wall_s"] < 3, x["wall_s"])
        self.assertGreater(x["gen_tok"], 7)
        self.assertIn("1. `x({})`", (self.out / x["datei"]).read_text(encoding="utf-8"))

    def test_v2_behaelt_seine_grenze(self):
        args = argparse.Namespace(satz="v2", timeout=3600)
        L.zeitgrenzen(args)
        self.assertEqual((args.antwort_s, args.aufgabe_s), (3600, None))
        args = argparse.Namespace(satz="aktuell", timeout=3600)
        L.zeitgrenzen(args)
        self.assertEqual((args.antwort_s, args.aufgabe_s), (900, 1800))


if __name__ == "__main__":
    unittest.main()
