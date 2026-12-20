"""Stufe 3: mehrere Werte einer Einstellung eines Modells gegen die jetzige Einstellung messen.

Je Variante ein vorübergehender Abschnitt „<Modell> · Test <N>“ in der models.ini; die Teilläufe (Parcours,
Aufgaben „schnell“) schreiben in den Vergleichsordner, nicht nach results/parcours oder results/aufgaben, und
erscheinen deshalb nie in Rangliste oder Modellseiten.
"""
import re

MAX_WERTE = 4
TEST_RE = re.compile(r"^(.+) · Test (\d+)$")

# haupt: Maß für den Sieger (siehe sieger())
EINSTELLUNGEN = {
    "ubatch": {"titel": "Batch-Größe", "art": "tempo", "schluessel": ["ubatch-size", "batch-size"], "haupt": "pp"},
    "ctx": {"titel": "Kontext", "art": "tempo", "schluessel": ["ctx-size"], "haupt": "ctx"},
    "mtp": {"titel": "MTP", "art": "tempo", "schluessel": ["spec-type", "spec-draft-n-max"], "haupt": "gen"},
    "draft": {"titel": "Entwurfslänge", "art": "tempo", "schluessel": ["spec-draft-n-max"], "haupt": "gen"},
    "kv": {"titel": "KV-Cache", "art": "qualitaet", "schluessel": ["cache-type-k", "cache-type-v"], "haupt": "sterne"},
    "temp": {"titel": "Temperatur", "art": "qualitaet", "schluessel": ["temp"], "haupt": "sterne"},
    "top-p": {"titel": "top-p", "art": "qualitaet", "schluessel": ["top-p"], "haupt": "sterne"},
    "top-k": {"titel": "top-k", "art": "qualitaet", "schluessel": ["top-k"], "haupt": "sterne"},
    "effort": {"titel": "Denkaufwand", "art": "qualitaet", "schluessel": ["reasoning-effort"], "haupt": "sterne"},
    "reasoning": {"titel": "Denken", "art": "qualitaet", "schluessel": ["reasoning"], "haupt": "sterne"},
}

_AUSWAHL = {"kv": ("f16", "q8_0", "q4_0"), "effort": ("low", "medium", "high", "xhigh"),
            "reasoning": ("on", "off"), "mtp": ("an", "aus")}


def testname(model: str, nr: int) -> str:
    return f"{model} · Test {nr}"


def ist_testname(name: str) -> bool:
    return bool(TEST_RE.match(name or ""))


def verfuegbar(preset: dict) -> list:
    """Einstellungen, die für diesen Eintrag Sinn ergeben (MTP und Entwurfslänge nur mit spec-type)."""
    return [k for k in EINSTELLUNGEN if k not in ("mtp", "draft") or preset.get("spec-type")]


def _zahl(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _gleich(a, b) -> bool:
    za, zb = _zahl(a), _zahl(b)
    return za == zb if za is not None and zb is not None else str(a) == str(b)


def _pruefen(einstellung: str, wert: str) -> str:
    w = str(wert).strip()
    if einstellung in _AUSWAHL:
        if w not in _AUSWAHL[einstellung]:
            raise ValueError(f"{EINSTELLUNGEN[einstellung]['titel']}: „{w}“ ist nicht erlaubt "
                             f"({', '.join(_AUSWAHL[einstellung])})")
        return w
    z = _zahl(w)
    if einstellung in ("ubatch", "ctx", "top-k", "draft"):
        if z is None or z != int(z) or z <= 0:
            raise ValueError(f"{EINSTELLUNGEN[einstellung]['titel']}: „{w}“ ist keine ganze Zahl über 0")
        return str(int(z))
    grenze = 2.0 if einstellung == "temp" else 1.0
    if z is None or not 0 <= z <= grenze:
        raise ValueError(f"{EINSTELLUNGEN[einstellung]['titel']}: „{w}“ liegt nicht zwischen 0 und {grenze:g}")
    return w


def _werte_fuer(einstellung: str, wert: str, preset: dict) -> dict:
    if einstellung == "mtp":
        if wert == "aus":
            return {"spec-type": None, "spec-draft-n-max": None}
        return {"spec-type": preset.get("spec-type") or "draft-mtp"}
    return {k: wert for k in EINSTELLUNGEN[einstellung]["schluessel"]}


def _jetzt(einstellung: str, preset: dict):
    """Wert der Einstellung im jetzigen Eintrag, in der Schreibweise der Werte."""
    if einstellung == "mtp":
        return "an" if preset.get("spec-type") else "aus"
    return preset.get(EINSTELLUNGEN[einstellung]["schluessel"][0])


def varianten(einstellung: str, werte: list, preset: dict) -> list:
    """Variante 0 ist der jetzige Eintrag; Werte gleich dem jetzigen und Doppelte fallen weg."""
    if einstellung not in EINSTELLUNGEN:
        raise ValueError(f"Unbekannte Einstellung „{einstellung}“")
    if einstellung not in verfuegbar(preset):
        raise ValueError(f"{EINSTELLUNGEN[einstellung]['titel']} gibt es für diesen Eintrag nicht")
    jetzt = _jetzt(einstellung, preset)
    gewaehlt = []
    for w in werte:
        w = _pruefen(einstellung, w)
        if (jetzt is not None and _gleich(w, jetzt)) or any(_gleich(w, g) for g in gewaehlt):
            continue
        gewaehlt.append(w)
    if not gewaehlt:
        raise ValueError("Kein Wert, der sich vom jetzigen unterscheidet")
    if len(gewaehlt) > MAX_WERTE:
        raise ValueError(f"Höchstens {MAX_WERTE} Werte")
    return [{"nr": 0, "werte": {}}] + [{"nr": i, "werte": _werte_fuer(einstellung, w, preset)}
                                       for i, w in enumerate(gewaehlt, 1)]


def werte_vorschlag(einstellung: str, preset: dict, ctx_passt=None) -> list:
    """Vorbelegung für den Dialog; ohne den jetzigen Wert."""
    jetzt = _jetzt(einstellung, preset)
    if einstellung == "ctx":
        c = int(_zahl(jetzt) or 0)
        kandidaten = [str(x) for x in (c // 2, c * 2) if x > 0]
        if ctx_passt is not None:
            kandidaten = [x for x in kandidaten if int(x) in ctx_passt]
    elif einstellung == "temp":
        t = _zahl(jetzt) if _zahl(jetzt) is not None else 0.8
        kandidaten = [f"{min(2.0, max(0.0, t + d)):g}" for d in (-0.3, 0.3)]
    else:
        kandidaten = {"ubatch": ["512", "1024", "2048", "4096"], "draft": ["1", "2", "3", "4"],
                      "top-p": ["0.8", "0.95", "1.0"], "top-k": ["20", "40", "64"]}.get(einstellung) \
            or list(_AUSWAHL.get(einstellung, ()))
    aus = []
    for k in kandidaten:
        if not (jetzt is not None and _gleich(k, jetzt)) and not any(_gleich(k, a) for a in aus):
            aus.append(k)
    return aus[:MAX_WERTE]
