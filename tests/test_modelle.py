import pathlib
import tempfile
import unittest
from unittest import mock

from bearmetal_lib import modelle


class ModelleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(modelle, "RESULTS", pathlib.Path(self.tmp.name))
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_alle_mischt_quellen(self):
        e = {x["model"]: x for x in modelle.alle(["Qwen4", "gemma-chat"], ["Qwen4", "unsloth/x:Q4"])}
        self.assertEqual(len(e), 3)
        self.assertEqual(e["unsloth/x:Q4"]["quelle"], "cache")
        self.assertIs(e["unsloth/x:Q4"]["in_auswahl"], False)
        self.assertEqual(e["Qwen4"]["quelle"], "ini")
        self.assertIs(e["Qwen4"]["in_auswahl"], True)

    def test_setzen_ueberschreibt_standard(self):
        modelle.setzen("unsloth/x:Q4", True)
        self.assertIs(modelle.in_auswahl("unsloth/x:Q4", "cache"), True)
        modelle.setzen("Qwen4", False)
        self.assertIs(modelle.in_auswahl("Qwen4", "ini"), False)

    def test_setzen_gleichzeitig_verliert_nichts(self):
        import threading
        ts = [threading.Thread(target=modelle.setzen, args=(f"m{i}", True)) for i in range(30)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(sum(modelle.in_auswahl(f"m{i}", "cache") for i in range(30)), 30)

    def test_testauswahl_filtert(self):
        with mock.patch.object(modelle, "ini_namen", return_value=["Qwen4"]):
            self.assertEqual(modelle.testauswahl(["Qwen4", "unsloth/x:Q4"]), ["Qwen4"])


if __name__ == "__main__":
    unittest.main()
