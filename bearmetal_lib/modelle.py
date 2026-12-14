"""Alle verfügbaren Modelle (models.ini und /v1/models) und der Schalter „in Testauswahl“.

Einträge der models.ini sind standardmäßig in der Testauswahl, reine /v1/models-Einträge (HF-Cache, „org/repo:quant“)
nicht. Der Schalter wirkt nur auf die Modellauswahl der Lauf-Seite und den Assistenten, nicht auf die Rangliste.
"""
import json
import threading

from .common import RESULTS

_lock = threading.Lock()  # Lesen-Ändern-Schreiben, sonst überschreiben sich gleichzeitige Klicks


def _datei():
    return RESULTS / "modelle" / "auswahl.json"


def _laden() -> dict:
    try:
        d = json.loads(_datei().read_text(encoding="utf-8"))
        return {k: bool(v) for k, v in d.items() if isinstance(k, str)} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def ini_namen(container=None) -> list:
    """Abschnitte der models.ini ohne [*]; leer, wenn die Datei nicht lesbar ist."""
    from . import jobs, modellinfo
    try:
        p, _, _ = modellinfo.presets(container or jobs.CONFIG["container"])
    except (Exception, SystemExit):  # Container fehlt, kein --models-preset, Datei unlesbar
        return []
    return [n for n in p if n != "*"]


def in_auswahl(model: str, quelle: str) -> bool:
    return _laden().get(model, quelle == "ini")


def setzen(model: str, an: bool) -> None:
    _aendern(lambda d: d.__setitem__(model, bool(an)))


def vergessen(model: str) -> None:
    """Schalter eines gelöschten Modells entfernen."""
    _aendern(lambda d: d.pop(model, None))


def _aendern(f_aendern) -> None:
    with _lock:
        d = _laden()
        f_aendern(d)
        f = _datei()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(f)


def alle(ini: list, live: list) -> list:
    """Einträge {model, quelle: ini|cache, in_auswahl}; models.ini zuerst, dann der Rest aus /v1/models."""
    gespeichert = _laden()
    ini_set = set(ini)
    out = [{"model": m, "quelle": "ini"} for m in sorted(set(ini), key=str.lower)]
    out += [{"model": m, "quelle": "cache"} for m in sorted(set(live) - ini_set, key=str.lower)]
    for e in out:
        e["in_auswahl"] = gespeichert.get(e["model"], e["quelle"] == "ini")
    return out


def testauswahl(live: list):
    """Namen in der Testauswahl; None, wenn weder models.ini noch llama-server lesbar sind (dann nicht filtern)."""
    ini = ini_namen()
    if not ini and not live:
        return None
    return [e["model"] for e in alle(ini, live) if e["in_auswahl"]]
