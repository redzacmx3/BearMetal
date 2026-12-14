import unittest


from bearmetal_lib import assistent, modelle_page


class ModellePageTest(unittest.TestCase):
    def test_ungetestetes_modell_hat_karte(self):
        k = {x["model"]: x for x in assistent.karten(["Neu"])}
        self.assertIn("Neu", k)
        self.assertEqual(k["Neu"]["fertig"], 0)
        self.assertEqual(k["Neu"]["backends"], ["vulkan", "rocm"])

    def test_page_listet_cache_mit_schalter_aus(self):
        h = modelle_page.page(["unsloth/x:Q4"])
        self.assertIn("unsloth/x:Q4", h)
        i = h.index('data-model="unsloth/x:Q4"')
        schalter = h[i:h.index(">", h.index("class=auswahl", i))]
        self.assertNotIn("checked", schalter)

    def test_page_listet_ini_modelle_ohne_daten(self):
        h = modelle_page.page([])
        self.assertIn('data-model="Qwen4"', h)
        self.assertIn('data-model="gemma-chat"', h)


if __name__ == "__main__":
    unittest.main()


class AssistentAuswahlTest(unittest.TestCase):
    def test_plan_nur_testauswahl(self):
        from unittest import mock
        from bearmetal_lib import jobs
        with mock.patch.object(jobs, "live_models", return_value=["Qwen4", "unsloth/x:Q4"]):
            p = assistent.plan()
        eintraege = [e for k in p["kategorien"] for e in k["eintraege"]]
        self.assertTrue(any(e.startswith("Qwen4 | ") for e in eintraege))
        self.assertFalse(any(e.startswith("unsloth/x:Q4") for e in eintraege))
