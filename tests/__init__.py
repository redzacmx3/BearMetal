"""Tests laufen gegen einen leeren Datenordner und eine kleine models.ini (ohne Docker)."""
import os
import pathlib
import tempfile

_TMP = pathlib.Path(tempfile.mkdtemp(prefix="bearmetal-test-"))
(_TMP / "results").mkdir()
INI = _TMP / "models.ini"
INI.write_text("[*]\nctx-size = 8192\n\n[Qwen4]\nmodel = /models/gguf/q4.gguf\n\n[gemma-chat]\nhf = unsloth/gemma:Q4\n",
               encoding="utf-8")
os.environ.setdefault("BEARMETAL_DATA", str(_TMP))
os.environ.setdefault("BEARMETAL_MODELS_INI", str(INI))
