import unittest

from bearmetal_lib import korrektheit as K


class WieF16(unittest.TestCase):
    rows = [{"model": "g", "backend": "vulkan", "kv": "f16", "ppl": 9.0, "kld_ref": True, "ctk": "f16"},
            {"model": "g", "backend": "rocm", "kv": "f16", "ppl": 9.5, "kld": 0.3, "top_gleich": 88.0, "ctk": "f16",
             "stufe": "deutlich", "auffaellig": True}]

    def test_preset_f16_uebernimmt(self):
        r = K.wie_f16("preset", {"cache-type-k": "f16", "cache-type-v": "f16"}, self.rows, "g", "rocm")
        self.assertEqual((r["kv"], r["kld"], r["seconds"]), ("preset", 0.3, 0.0))
        self.assertNotIn("auffaellig", r)

    def test_referenz_wird_null(self):
        r = K.wie_f16("preset", {}, self.rows, "g", "vulkan")
        self.assertEqual((r["kld"], r["top_gleich"]), (0.0, 100.0))
        self.assertNotIn("kld_ref", r)

    def test_q8_wird_gemessen(self):
        self.assertIsNone(K.wie_f16("preset", {"cache-type-k": "q8_0", "cache-type-v": "q8_0"}, self.rows, "g", "rocm"))
        self.assertIsNone(K.wie_f16("f16", {}, self.rows, "g", "rocm"))

    def test_ohne_f16_zeile(self):
        self.assertIsNone(K.wie_f16("preset", {}, [], "g", "rocm"))
