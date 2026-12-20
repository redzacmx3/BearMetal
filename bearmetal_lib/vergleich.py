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


# ---------- Auswertung ----------

GLEICHAUF_PROZENT = 5.0
RESERVE_GB = 1.5  # wie modellinfo.RESERVE_GB: so viel VRAM bleibt beim Kontext-Sieger frei
VOLL_GB = 1.0  # wie modellinfo.VOLL_GB
_HOEHER_BESSER = {"gen": True, "pp": True, "sterne": True, "antwort_s": False, "energie_wh": False}
_MASS_NAME = {"gen": "Generieren", "pp": "Einlesen", "sterne": "Sterne", "ctx": "Kontext"}


def messwerte(parcours_summary, aufgaben_rows, karte_gb=None) -> dict:
    """Kennzahlen einer Variante auf einem Backend aus Parcours-summary und Aufgaben-results."""
    s = parcours_summary or {}
    fehler = list(s.get("errors") or [])
    vram = s.get("vram_peak_mib")
    w = {"gen": (s.get("gen") or {}).get("tg_tok_s"), "pp": (s.get("pp16384") or {}).get("pp_tok_s"),
         "antwort_s": (s.get("agent") or {}).get("total_s"),
         "vram_gb": round(vram / 1024, 2) if vram else None, "energie_wh": s.get("energy_wh"),
         "ctx": s.get("ctx"), "sterne": None, "sterne_pm": None}
    if aufgaben_rows:
        from .rangliste import _gewichtet
        ok = [r for r in aufgaben_rows if r.get("stars_auto") is not None and not r.get("error")]
        fehler += [f"{r.get('bereich')}: {r['error']}" for r in aufgaben_rows if r.get("error")]
        if ok:
            w["sterne"] = round(_gewichtet({r["bereich"]: r["stars_auto"] for r in ok}), 2)
            ci = [r["ci95"] for r in ok if r.get("ci95") is not None]
            w["sterne_pm"] = round(sum(ci) / len(ci), 3) if ci else None
    ab = None
    if any(str(f).startswith("load:") for f in fehler):
        ab = "Laden fehlgeschlagen"
    elif fehler and karte_gb and w["vram_gb"] and w["vram_gb"] >= karte_gb - VOLL_GB:
        ab = "VRAM voll"
    elif fehler:
        ab = str(fehler[0])[:120]
    w["fehler"], w["abgebrochen"] = fehler, ab
    return w


def gleichauf(mass: str, a: dict, b: dict) -> bool:
    if mass == "vram_gb":
        return False
    x, y = a.get(mass), b.get(mass)
    if x is None or y is None:
        return True  # nichts zu vergleichen: kein echter Unterschied
    if mass == "sterne":
        return abs(x - y) <= max(a.get("sterne_pm") or 0, b.get("sterne_pm") or 0)
    basis = min(abs(x), abs(y))  # Abstand bezogen auf den kleineren Wert: 40 → 42,1 sind 5,25 %
    return x == y if basis == 0 else abs(x - y) / basis * 100 < GLEICHAUF_PROZENT


def _besser(mass, a, b) -> bool:
    """a klar besser als b."""
    if a.get(mass) is None or b.get(mass) is None or gleichauf(mass, a, b):
        return False
    return (a[mass] > b[mass]) == _HOEHER_BESSER[mass]


def _ok(erg: dict) -> bool:
    return bool(erg) and all(not m.get("abgebrochen") for m in erg.values())


def sieger(einstellung: str, ergebnisse: dict, karte_gb: float) -> dict:
    """Variante, die die Referenz auf allen Backends klar schlägt; sonst nr None."""
    behalten = {"nr": None, "grund": "Kein klarer Sieger, jetzige Einstellung behalten."}
    mass = EINSTELLUNGEN[einstellung]["haupt"]
    if mass == "ctx":
        passt = [(min(m.get("ctx") or 0 for m in erg.values()), nr) for nr, erg in ergebnisse.items()
                 if _ok(erg) and all((m.get("vram_gb") or 0) <= karte_gb - RESERVE_GB for m in erg.values())]
        if not passt:
            return {"nr": None, "grund": "Keine Variante passt ohne Abbruch in den VRAM."}
        ctx, nr = max(passt)
        if nr == 0:
            return behalten
        return {"nr": nr, "grund": f"Größter Kontext, der passt: {ctx}"}
    ref = ergebnisse.get(0)
    if not _ok(ref):
        return {"nr": None, "grund": "Die Referenz ist abgebrochen; kein Vergleich möglich."}
    kandidaten = []
    for nr, erg in ergebnisse.items():
        if nr == 0 or not _ok(erg) or set(erg) != set(ref):
            continue
        if all(_besser(mass, erg[b], ref[b]) for b in ref):
            mittel = sum(erg[b][mass] for b in ref) / len(ref)
            kandidaten.append((mittel if _HOEHER_BESSER[mass] else -mittel, nr))
    if not kandidaten:
        return behalten
    nr = max(kandidaten)[1]
    teile = []
    for b in ref:
        x, y = ergebnisse[nr][b][mass], ref[b][mass]
        teile.append(f"{b} {x:.2f} statt {y:.2f}" if mass == "sterne" else f"{b} {(x - y) / y * 100:+.0f} %")
    return {"nr": nr, "grund": f"{_MASS_NAME[mass]}: " + ", ".join(teile)}


# ---------- Testeintrag ----------

_KOPF = re.compile(r"^\[([^\[\]\n]+)\]\s*$")


def _abschnitt_zeilen(ini_text: str, model: str) -> list:
    """Einstellungszeilen des Abschnitts [model] ohne Kommentare und Leerzeilen."""
    zeilen = ini_text.replace("\r\n", "\n").split("\n")
    drin, aus, gefunden = False, [], False
    for z in zeilen:
        m = _KOPF.match(z.strip())
        if m:
            drin = m.group(1) == model
            gefunden = gefunden or drin
            continue
        if drin and z.strip() and not z.lstrip().startswith(("#", ";")):
            aus.append(z.strip())
    if not gefunden:
        raise ValueError(f"[{model}] steht nicht in der models.ini")
    return aus


def testabschnitt(ini_text: str, model: str, nr: int, werte: dict) -> str:
    """Kopie des Abschnitts [model] als [<model> · Test <nr>]; None-Werte entfernen die Zeile."""
    from .hf_import import pruefen, werte_setzen
    name = testname(model, nr)
    zeilen = [z for z in _abschnitt_zeilen(ini_text, model)
              if not (werte.get(z.split("=", 1)[0].strip(), "") is None)]
    text = "\n".join([f"[{name}]"] + zeilen) + "\n"
    setzen = {k: v for k, v in werte.items() if v is not None}
    if setzen:
        text = werte_setzen(text, name, setzen)
    pruefen(text, [])
    return text


def reste(ini_text: str) -> list:
    """Namen liegengebliebener Testabschnitte."""
    return [m.group(1) for z in ini_text.replace("\r\n", "\n").split("\n")
            if (m := _KOPF.match(z.strip())) and ist_testname(m.group(1))]
