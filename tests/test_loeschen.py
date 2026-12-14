import csv
import json
import pathlib
import tempfile
import unittest

from bearmetal_lib import loeschen as L

INI = ("[*]\r\nctx-size = 8192\r\n\r\n"
       "[Qwen4]\r\nmodel = /m/q4.gguf\r\n\r\n"
       "# Nanbeige mit Thinking\r\n[Nanbeige]\r\nhf = b/n:Q4\r\ntemp = 0.6\r\n\r\n"
       "; schnelle Variante\r\n[Qwen4 - Fast]\r\nmodel = /m/q4.gguf\r\nreasoning = off\r\n")


class AbschnittEntfernen(unittest.TestCase):
    def test_mitte_mit_kommentar(self):
        neu = L.abschnitt_entfernen(INI, "Nanbeige")
        self.assertNotIn("Nanbeige", neu)
        self.assertIn("[Qwen4]\r\nmodel = /m/q4.gguf\r\n\r\n; schnelle Variante\r\n[Qwen4 - Fast]", neu)
        self.assertNotIn("\r\n\r\n\r\n", neu)

    def test_letzter_und_erster(self):
        neu = L.abschnitt_entfernen(INI, "Qwen4 - Fast")
        self.assertTrue(neu.endswith("temp = 0.6\r\n"))
        self.assertNotIn("schnelle Variante", neu)
        neu = L.abschnitt_entfernen(INI, "Qwen4")
        self.assertIn("ctx-size = 8192\r\n\r\n# Nanbeige mit Thinking\r\n[Nanbeige]", neu)
        self.assertIn("[Qwen4 - Fast]", neu)

    def test_unbekannt_und_stern(self):
        with self.assertRaises(ValueError):
            L.abschnitt_entfernen(INI, "Gibtsnicht")
        with self.assertRaises(ValueError):
            L.abschnitt_entfernen(INI, "*")


def _lauf(base, art, name):
    d = base / art / name
    d.mkdir(parents=True)
    return d


def baue_ergebnisse(base: pathlib.Path):
    d = _lauf(base, "lachsfang", "20261214-1532")
    (d / "results.json").write_text(json.dumps(
        [{"model": "Qwen4 - Fast", "backend": "vulkan"}, {"model": "Qwen4", "backend": "vulkan"}]), "utf-8")
    (d / "ratings.json").write_text(json.dumps({"Qwen4 - Fast|vulkan": 4, "Qwen4|vulkan": 5}), "utf-8")
    with open(d / "results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["backend", "model", "tg"])
        w.writeheader()
        w.writerow({"backend": "vulkan", "model": "Qwen4 - Fast", "tg": "80"})
        w.writerow({"backend": "vulkan", "model": "Qwen4", "tg": "90"})
    (d / "vulkan").mkdir()
    for n in ("Qwen4_-_Fast.md", "Qwen4_-_Fast.html", "Qwen4.md"):
        (d / "vulkan" / n).write_text("x", "utf-8")
    (d / "vs_Qwen4_-_Fast.html").write_text("x", "utf-8")
    (d / "vs_Qwen4.html").write_text("x", "utf-8")
    (d / "index.html").write_text("x", "utf-8")
    a = _lauf(base, "aufgaben", "20261214-0937")
    (a / "results.json").write_text(json.dumps([{"model": "Qwen4", "aufgabe": "code"}]), "utf-8")
    (a / "antworten" / "vulkan" / "Qwen4_-_Fast").mkdir(parents=True)
    (a / "antworten" / "vulkan" / "Qwen4_-_Fast" / "c-1.md").write_text("x", "utf-8")
    k = _lauf(base, "korrektheit", "20261214-1123")
    (k / "summary.json").write_text(json.dumps([{"model": "Qwen4 - Fast", "kv": "f16"}]), "utf-8")
    (k / "logs").mkdir()
    for n in ("Qwen4_-_Fast_vulkan_f16.log", "Qwen4_vulkan_f16.log"):
        (k / "logs" / n).write_text("x", "utf-8")
    return d


class Ergebnisse(unittest.TestCase):
    def setUp(self):
        self.base = pathlib.Path(tempfile.mkdtemp())
        self.lauf = baue_ergebnisse(self.base)

    def test_findet_nur_dieses_modell(self):
        t = L.ergebnisse("Qwen4 - Fast", self.base)
        pfade = {x["pfad"].relative_to(self.base).as_posix(): x for x in t}
        self.assertEqual(pfade["lachsfang/20261214-1532/results.json"]["anzahl"], 1)
        self.assertEqual(pfade["lachsfang/20261214-1532/ratings.json"]["art"], "bewertungen")
        self.assertEqual(pfade["lachsfang/20261214-1532/results.csv"]["anzahl"], 1)
        for p in ("lachsfang/20261214-1532/vulkan/Qwen4_-_Fast.md", "lachsfang/20261214-1532/vulkan/Qwen4_-_Fast.html",
                  "lachsfang/20261214-1532/vs_Qwen4_-_Fast.html", "aufgaben/20261214-0937/antworten/vulkan/Qwen4_-_Fast",
                  "korrektheit/20261214-1123/summary.json", "korrektheit/20261214-1123/logs/Qwen4_-_Fast_vulkan_f16.log"):
            self.assertIn(p, pfade)
        for p in ("lachsfang/20261214-1532/vulkan/Qwen4.md", "lachsfang/20261214-1532/vs_Qwen4.html",
                  "lachsfang/20261214-1532/index.html", "aufgaben/20261214-0937/results.json",
                  "korrektheit/20261214-1123/logs/Qwen4_vulkan_f16.log"):
            self.assertNotIn(p, pfade)

    def test_umfang(self):
        u = L.umfang(L.ergebnisse("Qwen4 - Fast", self.base))
        self.assertEqual(u, {"laeufe": 3, "zeilen": 3, "bewertungen": 1, "dateien": 5})


if __name__ == "__main__":
    unittest.main()
