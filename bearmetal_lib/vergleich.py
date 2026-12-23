"""Stufe 3: mehrere Werte einer Einstellung eines Modells gegen die jetzige Einstellung messen.

Je Variante ein vorübergehender Abschnitt „<Modell> · Test <N>“ in der models.ini; die Teilläufe (Parcours,
Aufgaben „schnell“) schreiben in den Vergleichsordner, nicht nach results/parcours oder results/aufgaben, und
erscheinen deshalb nie in Rangliste oder Modellseiten.
"""
import datetime
import html
import json
import os
import pathlib
import re
import signal
import statistics
import subprocess
import sys
import time

from .streuung import _ci
from .common import RESULTS, ROOT, bench_lock, json_schreiben, slug, stopp_ignorieren

MAX_WERTE = 4
TEST_RE = re.compile(r"^(.+) · Test (\d+)$")

# haupt: Maß für den Sieger (siehe sieger())
EINSTELLUNGEN = {
    "ubatch": {"titel": "Batch-Größe", "art": "tempo", "schluessel": ["ubatch-size", "batch-size"], "haupt": "pp"},
    "ctx": {"titel": "Kontext", "art": "tempo", "schluessel": ["ctx-size"], "haupt": "ctx"},
    "mtp": {"titel": "Speculative Decoding", "art": "tempo", "schluessel": ["spec-type", "spec-draft-n-max"], "haupt": "gen"},
    "draft": {"titel": "Entwurfslänge", "art": "tempo", "schluessel": ["spec-draft-n-max"], "haupt": "gen"},
    "draft-art": {"titel": "Entwurfsmodus", "art": "tempo", "schluessel": ["spec-draft-sampling"], "haupt": "gen"},
    "p-min": {"titel": "Entwurf: Mindestwahrscheinlichkeit", "art": "tempo", "schluessel": ["spec-draft-p-min"],
              "haupt": "gen"},
    "kv": {"titel": "KV-Cache", "art": "qualitaet", "schluessel": ["cache-type-k", "cache-type-v"], "haupt": "sterne"},
    "temp": {"titel": "Temperatur", "art": "qualitaet", "schluessel": ["temp"], "haupt": "sterne"},
    "top-p": {"titel": "top-p", "art": "qualitaet", "schluessel": ["top-p"], "haupt": "sterne"},
    "top-k": {"titel": "top-k", "art": "qualitaet", "schluessel": ["top-k"], "haupt": "sterne"},
    "effort": {"titel": "Denkaufwand", "art": "qualitaet", "schluessel": ["reasoning-effort"], "haupt": "sterne"},
    "reasoning": {"titel": "Denken", "art": "qualitaet", "schluessel": ["reasoning"], "haupt": "sterne"},
}

_AUSWAHL = {"kv": ("f16", "q8_0", "q4_0"), "effort": ("low", "medium", "high", "xhigh"),
            "reasoning": ("on", "off"), "mtp": ("an", "aus"),
            "draft-art": ("greedy", "probabilistic")}
# nur mit spec-type sinnvoll; das Tempo hängt vom Text ab und schwankt stärker, deshalb mehr Wiederholungen
_ENTWURF = ("mtp", "draft", "draft-art", "p-min")
_STANDARD = {"draft-art": "greedy", "p-min": "0"}  # Standard von llama.cpp, wenn die Zeile fehlt


def titel(einstellung: str) -> str:
    """Anzeigename; „auto“ sind die Berichte des Auto-Tunings (autotuning.py)."""
    return "Auto-Tuning" if einstellung == "auto" else EINSTELLUNGEN.get(einstellung, {}).get("titel", str(einstellung))


def testname(model: str, nr: int) -> str:
    return f"{model} · Test {nr}"


def ist_testname(name: str) -> bool:
    return bool(TEST_RE.match(name or ""))


def verfuegbar(preset: dict, drafter: dict = None) -> list:
    """Einstellungen, die für diesen Eintrag Sinn ergeben: Entwurfslänge nur mit spec-type, Speculative Decoding
    auch, wenn im Repo ein Drafter liegt (drafter: Zeilen aus modellinfo.drafter)."""
    return [k for k in EINSTELLUNGEN if k not in _ENTWURF or preset.get("spec-type")
            or (k == "mtp" and drafter and preset.get("hf"))]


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


def _werte_fuer(einstellung: str, wert: str, preset: dict, drafter: dict = None) -> dict:
    if einstellung == "mtp":
        if wert == "aus":
            return {"spec-type": None, "spec-draft-n-max": None}
        if not preset.get("spec-type") and drafter:
            return dict(drafter)
        return {"spec-type": preset.get("spec-type") or "draft-mtp"}
    return {k: wert for k in EINSTELLUNGEN[einstellung]["schluessel"]}


def _jetzt(einstellung: str, preset: dict):
    """Wert der Einstellung im jetzigen Eintrag, in der Schreibweise der Werte."""
    if einstellung == "mtp":
        return "an" if preset.get("spec-type") else "aus"
    return preset.get(EINSTELLUNGEN[einstellung]["schluessel"][0], _STANDARD.get(einstellung))


def varianten(einstellung: str, werte: list, preset: dict, drafter: dict = None, base: dict = None) -> list:
    """Variante 0 ist der jetzige Eintrag; Werte gleich dem jetzigen und Doppelte fallen weg. base: Einstellungen aus
    [*]; was dort steht, lässt sich durch Weglassen der Zeile nicht abschalten."""
    if einstellung not in EINSTELLUNGEN:
        raise ValueError(f"Unbekannte Einstellung „{einstellung}“")
    if einstellung not in verfuegbar(preset, drafter):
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
    vs = [{"nr": 0, "werte": {}}] + [{"nr": i, "werte": _werte_fuer(einstellung, w, preset, drafter)}
                                     for i, w in enumerate(gewaehlt, 1)]
    fest = sorted({k for v in vs for k, w in v["werte"].items() if w is None and k in (base or {})})
    if fest:
        raise ValueError(f"{', '.join(fest)} steht in [*] und gilt deshalb auch ohne eigene Zeile, „aus“ lässt sich so "
                         "nicht messen. Die Zeile aus [*] in die einzelnen Modelle verschieben")
    return vs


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
        kandidaten = {"ubatch": ["512", "1024", "2048", "4096"], "draft": ["1", "2", "3", "4"], "p-min": ["0.2", "0.4", "0.6"],
                      "top-p": ["0.8", "0.95", "1.0"], "top-k": ["20", "40", "64"]}.get(einstellung) \
            or list(_AUSWAHL.get(einstellung, ()))
    aus = []
    for k in kandidaten:
        if not (jetzt is not None and _gleich(k, jetzt)) and not any(_gleich(k, a) for a in aus):
            aus.append(k)
    return aus[:MAX_WERTE]


# ---------- Auswertung ----------

GLEICHAUF_PROZENT = 5.0
VRAM_GEWINN_GB = 1.0  # ab so viel weniger VRAM gewinnt bei gleichem Tempo die sparsamere Variante
RESERVE_GB = 1.5  # wie modellinfo.RESERVE_GB: so viel VRAM bleibt beim Kontext-Sieger frei
VOLL_GB = 1.0  # wie modellinfo.VOLL_GB
_HOEHER_BESSER = {"gen": True, "pp": True, "sterne": True, "antwort_s": False, "energie_wh": False}
_MASS_NAME = {"gen": "Generieren", "pp": "Einlesen", "sterne": "Sterne", "ctx": "Kontext"}


def _bereich(r: dict):
    """results.json nennt den Bereich einer Zeile „aufgabe“."""
    return r.get("aufgabe") or r.get("bereich")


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
        fehler += [f"{_bereich(r)}: {r['error']}" for r in aufgaben_rows if r.get("error")]
        if ok and all(r.get("punkte") for r in ok):
            # alle Aufgaben zusammen: Bereiche mit einer einzigen Aufgabe entschieden sonst den Vergleich
            je = [statistics.mean(p) for r in ok for p in r["punkte"].values()]
            ci = _ci(je)
            w["sterne"], w["sterne_pm"] = round(5 * statistics.mean(je), 2), None if ci is None else round(5 * ci, 3)
        elif ok:
            w["sterne"] = round(_gewichtet({_bereich(r): r["stars_auto"] for r in ok}), 2)
            ci = [r["ci95"] for r in ok if r.get("ci95") is not None]
            w["sterne_pm"] = round(sum(ci) / len(ci), 3) if ci else None
    ab = None
    if any(str(f).startswith("load:") for f in fehler):
        ab = "Laden fehlgeschlagen"
    elif fehler and karte_gb and w["vram_gb"] and w["vram_gb"] >= karte_gb - VOLL_GB:
        ab = "VRAM voll"
    # andere Fehler einzelner Disziplinen oder Bereiche stehen in „fehler“, verhindern aber keinen Vergleich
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
    """a klar besser als b; ein Messwert 0 (nichts gemessen) ist nicht vergleichbar."""
    if a.get(mass) is None or b.get(mass) is None or gleichauf(mass, a, b):
        return False
    if mass != "sterne" and (a[mass] <= 0 or b[mass] <= 0):
        return False
    return (a[mass] > b[mass]) == _HOEHER_BESSER[mass]


def _ok(erg: dict) -> bool:
    return bool(erg) and all(not m.get("abgebrochen") for m in erg.values())


def _weniger_vram(ergebnisse: dict, ref: dict, art: str) -> dict:
    """Kein Tempo-Sieger: die schnellste Variante, die nirgends klar langsamer ist, aber mindestens auf einem
    Backend VRAM_GEWINN_GB spart und auf keinem mehr braucht. Nur für Tempo-Einstellungen."""
    if art != "tempo":
        return None
    kandidaten = []
    for nr, erg in ergebnisse.items():
        if nr == 0 or not _ok(erg) or set(erg) != set(ref):
            continue
        spart = [(ref[b].get("vram_gb") or 0) - (erg[b].get("vram_gb") or 99) for b in ref]
        if min(spart) < 0 or max(spart) < VRAM_GEWINN_GB:
            continue
        if any(_besser(m, ref[b], erg[b]) for b in ref for m in ("gen", "pp", "antwort_s")):
            continue
        # Verhältnis zur Referenz statt Mittel der tok/s: ein Backend soll nicht den Ausschlag geben
        tempo = sum((erg[b].get("pp") or 0) / (ref[b].get("pp") or 1) + (erg[b].get("gen") or 0) / (ref[b].get("gen") or 1)
                    for b in ref)
        kandidaten.append((tempo, nr))
    if not kandidaten:
        return None
    nr = max(kandidaten)[1]
    return {"nr": nr, "grund": "Gleich schnell, aber weniger VRAM: " + ", ".join(
        f"{b} {ergebnisse[nr][b]['vram_gb']:.1f} statt {ref[b]['vram_gb']:.1f} GB" for b in ref)}


def sieger(einstellung: str, ergebnisse: dict, karte_gb: float, backends=None, ctx_werte=None) -> dict:
    """Variante, die die Referenz auf allen Backends klar schlägt; sonst nr None.
    backends: nur Varianten (und Referenz) mit Ergebnissen auf allen diesen Backends zählen.
    ctx_werte: eingestellte Kontextgröße je Variante (sonst die gemessene)."""
    behalten = {"nr": None, "grund": "Kein klarer Sieger, jetzige Einstellung behalten."}
    mass = EINSTELLUNGEN[einstellung]["haupt"]
    alle = set(backends) if backends else None
    if alle:
        ergebnisse = {nr: erg for nr, erg in ergebnisse.items() if set(erg) == alle}
    if mass == "ctx":
        def groesse(nr, erg):
            if ctx_werte and ctx_werte.get(nr):
                return ctx_werte[nr]
            return min((m.get("ctx") or 0) for m in erg.values())
        passt = [(groesse(nr, erg), nr) for nr, erg in ergebnisse.items()
                 if _ok(erg) and all((m.get("vram_gb") or 0) <= karte_gb - RESERVE_GB for m in erg.values())]
        passt = [p for p in passt if p[0] > 0]
        if not passt:
            return {"nr": None, "grund": "Keine Variante passt ohne Abbruch in den VRAM."}
        ctx, nr = max(passt)
        if nr == 0:
            return behalten
        return {"nr": nr, "grund": f"Größter Kontext, der passt: {ctx}"}
    ref = ergebnisse.get(0)
    if not _ok(ref):
        return {"nr": None, "grund": "Die Referenz ist abgebrochen oder nicht auf allen Backends gemessen; "
                                     "kein Vergleich möglich."}
    kandidaten = []
    for nr, erg in ergebnisse.items():
        if nr == 0 or not _ok(erg) or set(erg) != set(ref):
            continue
        if all(_besser(mass, erg[b], ref[b]) for b in ref):
            mittel = sum(erg[b][mass] for b in ref) / len(ref)
            kandidaten.append((mittel if _HOEHER_BESSER[mass] else -mittel, nr))
    if not kandidaten:
        return _weniger_vram(ergebnisse, ref, EINSTELLUNGEN[einstellung]["art"]) or behalten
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


# ---------- Dauer ----------

MIN_GRENZE_S = 900
AUFGABEN_GRENZE_S = 3600  # Obergrenze für die Aufgaben je Backend, solange es keinen Vorlauf gibt
BEREICHE_SCHNELL = ["agent", "anweisungen", "extraktion", "kontext", "werkstatt"]


def _parcours_s(model, backend):
    """Dauer je Modell und Backend aus dem letzten fertigen, vollständigen Parcours-Job dieses Modells."""
    from .jobs import _liste
    try:
        q = json.loads((RESULTS / "jobs" / "queue.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for j in reversed(q.get("jobs", [])):
        a = j.get("argv") or []
        if not a or a[0] != "parcours" or "--only" in a or j.get("status") != "fertig" or not j.get("start") or not j.get("ende"):
            continue
        modelle = _liste(a, "--models")
        backends = _liste(a, "--backends") or ["vulkan", "rocm"]
        if model in modelle and backend in backends:
            return (j["ende"] - j["start"]) / (len(modelle) * len(backends))
    return None


def _aufgaben_s(model, backend, code):
    """Dauer der Aufgaben eines Vergleichs (Profil „schnell“), umgerechnet je Versuch aus dem neuesten Lauf desselben
    Aufgabensatzes, der alle Bereiche enthält, gleich mit welchem Profil."""
    from . import aufgaben as A
    noetig = {*BEREICHE_SCHNELL, *(["code"] if code else [])}
    for res in sorted((RESULTS / "aufgaben").glob("*/results.json"), reverse=True):
        try:
            rows = [r for r in json.loads(res.read_text(encoding="utf-8"))
                    if r.get("model") == model and r.get("backend") == backend and _bereich(r) in noetig
                    and str(r.get("suite")) == A.VERSIONEN[_bereich(r)] and r.get("n") and r.get("wall_s")]
        except (OSError, ValueError):
            continue
        if {_bereich(r) for r in rows} == noetig:
            return (sum(r["wall_s"] / r["n"] * A.anzahl("schnell", _bereich(r)) for r in rows)
                    + max(r.get("modell_load_s") or 0 for r in rows))
    return None


def dauer_schaetzung(model: str, art: str, backends: list, anzahl: int, code: bool):
    """Geschätzte Sekunden für anzahl Varianten (einschließlich Referenz); None ohne Vorlauf."""
    gesamt = 0.0
    for b in backends:
        p = _parcours_s(model, b)
        if p is None:
            return None
        a = 0.0
        if art == "qualitaet":
            a = _aufgaben_s(model, b, code)
            if a is None:
                return None
        gesamt += p + a
    return gesamt * anzahl


# ---------- Job ----------

def _teillauf(art: str, argv: list, grenze_s):
    """bearmetal.py <art> … als Unterprozess; bei Überschreitung der Grenze SIGINT, nach 60 s SIGKILL.
    Ein Stopp des Jobs (SIGINT an die Prozessgruppe) trifft auch den Teillauf; dann wird auf ihn gewartet."""
    env = dict(os.environ, BEARMETAL_LOCK_GEERBT="1")
    p = subprocess.Popen([sys.executable, str(ROOT / "bearmetal.py"), art, *argv], env=env)
    ende = time.monotonic() + grenze_s if grenze_s else None
    try:
        while p.poll() is None:
            if ende and time.monotonic() > ende:
                p.send_signal(signal.SIGINT)
                try:
                    p.wait(60)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
                return p.returncode, True
            time.sleep(2)
        return p.returncode, False
    except KeyboardInterrupt:
        try:
            p.wait(120)
        except subprocess.TimeoutExpired:
            p.kill()
        raise


def _neuester(out: pathlib.Path, datei: str):
    try:
        return json.loads(sorted(out.glob(f"*/{datei}"))[-1].read_text(encoding="utf-8"))
    except (IndexError, OSError, ValueError):
        return None


def _messen(name, backend, art, code, ordner, a, grenze, karte, runs=3):
    t0 = time.monotonic()
    gemeinsam = ["--models", name, "--backends", backend, "--container", a.container, "--port", str(a.port)]
    rc, zeit = _teillauf("parcours", gemeinsam + ["--pp", "4096", "16384", "--only", "chat", "pp4096", "pp16384",
                                                   "agent", "gen", "--runs", str(runs),
                                                   "--out", str(ordner / "parcours")], grenze)
    if art == "qualitaet" and not zeit:
        rest = AUFGABEN_GRENZE_S if grenze is None else max(grenze - (time.monotonic() - t0), 60)
        bereiche = BEREICHE_SCHNELL + (["code"] if code else [])
        rc2, zeit = _teillauf("aufgaben", gemeinsam + ["--profil", "schnell", "--bereiche", *bereiche,
                                                        "--out", str(ordner / "aufgaben")], rest)
        rc = rc or rc2
    summary = next((r for r in (_neuester(ordner / "parcours", "summary.json") or [])
                    if r.get("model") == name and r.get("backend") == backend), None)
    rows = [r for r in (_neuester(ordner / "aufgaben", "results.json") or [])
            if r.get("model") == name and r.get("backend") == backend]
    m = messwerte(summary, rows or None, karte)
    if zeit:
        m["abgebrochen"] = "Zeit überschritten"
    elif summary is None and not m["abgebrochen"]:
        m["abgebrochen"] = f"Teillauf endete mit {rc}"
    return m, time.monotonic() - t0


def _entfernen(ini, name):
    from .hf_import import schreiben
    from .loeschen import abschnitt_entfernen
    text = ini.read_bytes().decode("utf-8")
    if f"[{name}]" in text:
        schreiben(ini, abschnitt_entfernen(text, name).encode("utf-8"))


def abschliessen(ini, angehaengt, je_angehaengt, cargs):
    """Am Ende eines Jobs (auch nach Stopp): Testeintrag entfernen und llama mit der alten models.ini starten."""
    from . import hf_import as H
    stopp_ignorieren()
    if angehaengt:
        for versuch in (1, 2):  # auch ein zweiter Stopp (KeyboardInterrupt) bricht das Entfernen nicht ab
            try:
                _entfernen(ini, angehaengt)
                break
            except BaseException as e:  # noqa: BLE001
                if versuch == 2:
                    print(f"Testeintrag [{angehaengt}] nicht entfernt ({e!r}); wird beim nächsten Start "
                          "aufgeräumt.", flush=True)
    if je_angehaengt:
        try:
            H._neu_starten(cargs)
        except BaseException as e:  # noqa: BLE001
            print(f"llama-Neustart fehlgeschlagen ({e}); Container von Hand starten.", flush=True)


def alte_reste_entfernen(ini) -> bool:
    """Liegengebliebene Testeinträge vor einem Lauf entfernen. Der Aufrufer hält die Sperre, also stammen sie aus
    einem abgebrochenen Lauf."""
    from . import hf_import as H
    alt = reste(ini.read_bytes().decode("utf-8"))
    if alt:
        H.sicherung(ini)
        for n in alt:
            _entfernen(ini, n)
            print(f"Alter Testeintrag [{n}] entfernt.", flush=True)
    return bool(alt)


def _aufraeumen(a):
    from . import hf_import as H
    ini = H._ini_pfad(a.container)
    namen = reste(ini.read_bytes().decode("utf-8"))
    if not namen:
        print("Keine liegengebliebenen Testeinträge.", flush=True)
        return
    cargs = H._compose_args(a.container)
    bak = H.sicherung(ini)
    for n in namen:
        _entfernen(ini, n)
        print(f"[{n}] entfernt (Sicherung {bak.name})", flush=True)
    H._neu_starten(cargs)


def main(argv=None):
    import argparse
    from . import hf_import as H, modellinfo
    ap = argparse.ArgumentParser(prog="bearmetal.py vergleichen", description="Werte einer Einstellung vergleichen")
    ap.add_argument("--model")
    ap.add_argument("--einstellung", choices=list(EINSTELLUNGEN))
    ap.add_argument("--werte", nargs="+", default=[])
    ap.add_argument("--backends", nargs="+", default=["vulkan", "rocm"], choices=["vulkan", "rocm"])
    ap.add_argument("--code", action="store_true", help="bei Qualitäts-Einstellungen auch Code messen")
    ap.add_argument("--aufraeumen", action="store_true", help="liegengebliebene Testeinträge entfernen")
    ap.add_argument("--container", default="llamav2")
    ap.add_argument("--port", type=int, default=8080)
    a = ap.parse_args(argv)
    if a.aufraeumen:
        bench_lock()
        return _aufraeumen(a)
    if not (a.model and a.einstellung and a.werte):
        sys.exit("--model, --einstellung und --werte sind nötig")
    bench_lock()
    try:
        presets, base, ini = modellinfo.presets(a.container)
        if a.model not in presets:
            raise ValueError(f"[{a.model}] steht nicht in der models.ini; erst über Import anlegen")
        vs = varianten(a.einstellung, a.werte, presets[a.model], modellinfo.drafter_fuer(a.model), base)
        cargs = H._compose_args(a.container)
    except (ValueError, OSError) as e:
        print(f"Abgebrochen, nichts geändert: {e}", flush=True)
        sys.exit(1)
    art = EINSTELLUNGEN[a.einstellung]["art"]
    karte = modellinfo._vram_gesamt() or None
    ordner = RESULTS / "vergleich" / f"{datetime.datetime.now():%Y%m%d-%H%M}-{slug(a.model)}"
    ordner.mkdir(parents=True, exist_ok=True)
    bericht = {"model": a.model, "einstellung": a.einstellung, "backends": a.backends, "code": a.code,
               "karte_gb": karte, "start": time.time(), "ende": None, "gestoppt": False,
               "varianten": [{"nr": v["nr"], "werte": v["werte"], "ergebnisse": {}} for v in vs]}
    print(f"Vergleich {EINSTELLUNGEN[a.einstellung]['titel']} für {a.model}: {len(vs) - 1} Werte plus Referenz, "
          f"Backends {', '.join(a.backends)}", flush=True)
    angehaengt, je_angehaengt, refdauer = None, False, {}
    je_angehaengt = alte_reste_entfernen(ini)
    try:
        for v, eintrag in zip(vs, bericht["varianten"]):
            name = a.model if v["nr"] == 0 else testname(a.model, v["nr"])
            print(f"\n=== Variante {v['nr']}: {name} {v['werte'] or '(jetzige Einstellung)'} ===", flush=True)
            if v["nr"]:
                text = ini.read_bytes().decode("utf-8")
                bak = H.sicherung(ini)
                H.anhaengen(ini, testabschnitt(text, a.model, v["nr"], v["werte"]), bak)
                angehaengt, je_angehaengt = name, True
                H._neu_starten(cargs)
                if not H._warte_auf(name, a.port):
                    print(f"{name} erscheint nicht in /v1/models; Variante übersprungen.", flush=True)
                    for b in a.backends:
                        eintrag["ergebnisse"][b] = messwerte({"errors": ["load: nicht in /v1/models"]}, None)
                    _entfernen(ini, name)
                    angehaengt = None
                    continue
            for b in a.backends:
                if v["nr"] == 0:
                    s = dauer_schaetzung(a.model, art, [b], 1, a.code)
                    grenze = max(2 * s, MIN_GRENZE_S) if s else None
                else:
                    grenze = max(2 * refdauer[b], MIN_GRENZE_S) if refdauer.get(b) else None
                m, dauer = _messen(name, b, art, a.code, ordner / f"v{v['nr']}", a, grenze, karte,
                                   5 if a.einstellung in _ENTWURF else 3)
                if v["nr"] == 0:
                    refdauer[b] = dauer
                eintrag["ergebnisse"][b] = m
            if angehaengt:
                _entfernen(ini, angehaengt)
                angehaengt = None
    except KeyboardInterrupt:
        bericht["gestoppt"] = True
        raise
    finally:
        abschliessen(ini, angehaengt, je_angehaengt, cargs)
        bericht["ende"] = time.time()
        erg = {e["nr"]: e["ergebnisse"] for e in bericht["varianten"] if e["ergebnisse"]}
        ctx_werte = None
        if a.einstellung == "ctx":
            ctx_werte = {v["nr"]: int(_zahl(v["werte"].get("ctx-size") if v["nr"] else
                                           presets[a.model].get("ctx-size")) or 0) for v in vs}
        try:
            bericht["sieger"] = sieger(a.einstellung, erg, karte or 32.0, a.backends, ctx_werte) if 0 in erg else \
                {"nr": None, "grund": "Abgebrochen, bevor die Referenz gemessen war."}
        except Exception as e:  # noqa: BLE001 – der Bericht wird trotzdem geschrieben
            bericht["sieger"] = {"nr": None, "grund": f"Auswertung fehlgeschlagen: {e}"}
        json_schreiben(ordner / "vergleich.json", bericht)
        (ordner / "index.html").write_text(bericht_html(bericht), encoding="utf-8")
        print(f"\n{bericht['sieger']['grund']}\nBericht: results/vergleich/{ordner.name}/", flush=True)


# ---------- Bericht ----------

_SPALTEN = [("gen", "Generieren tok/s"), ("pp", "Einlesen 16k tok/s"), ("antwort_s", "Agent s"),
            ("vram_gb", "VRAM GB"), ("energie_wh", "Energie Wh")]


def _werte_text(werte: dict) -> str:
    if not werte:
        return "jetzige Einstellung"
    return ", ".join(f"{k} = {v}" if v is not None else f"{k} entfernt" for k, v in werte.items())


def bericht_html(b: dict) -> str:
    from . import ui
    e = html.escape
    spalten = _SPALTEN + ([("sterne", "Sterne")] if b["einstellung"] == "auto" or
                           EINSTELLUNGEN[b["einstellung"]]["art"] == "qualitaet" else [])
    if b["einstellung"] in ("ctx", "auto"):
        spalten = [("ctx", "Kontext")] + spalten
    sieger_nr = (b.get("sieger") or {}).get("nr")
    teile = [f"<h1>{'' if b['einstellung'] == 'auto' else 'Vergleich: '}{e(titel(b['einstellung']))} · {e(b['model'])}</h1>",
             f"<p class=sieger>{e((b.get('sieger') or {}).get('grund', ''))}</p>"]
    if b.get("gestoppt"):
        teile.append("<p>Gestoppt; die Tabelle zeigt die bis dahin fertigen Varianten.</p>")
    ref = next((v for v in b["varianten"] if v["nr"] == 0), {"ergebnisse": {}})
    for be in b["backends"]:
        kopf = "".join(f"<th>{e(t)}</th>" for _, t in spalten)
        zeilen = []
        for v in b["varianten"]:
            m = v["ergebnisse"].get(be)
            if not m:
                if v["ergebnisse"]:  # schied schon auf einem anderen Backend aus
                    zeilen.append(f"<tr><td>{v['nr']}</td><td>{e(_werte_text(v['werte']))}</td>"
                                  f"<td colspan={len(spalten)} class=gleich>nicht gemessen</td></tr>")
                continue
            r = ref["ergebnisse"].get(be) or {}
            zellen = []
            for k, _ in spalten:
                x = m.get(k)
                txt = "–" if x is None else (f"{x:.2f}" if isinstance(x, float) else str(x))
                if k == "sterne" and m.get("sterne_pm") is not None and x is not None:
                    txt += f" ± {m['sterne_pm']:.2f}"
                gl = v["nr"] and k not in ("ctx",) and r and gleichauf(k, m, r)
                zellen.append(f"<td{' class=gleich title=gleichauf' if gl else ''}>{e(txt)}</td>")
            hinweis = f" <span class=ab>{e(m['abgebrochen'])}</span>" if m.get("abgebrochen") else ""
            stern = " ★" if v["nr"] == sieger_nr else ""
            zeilen.append(f"<tr><td>{v['nr']}{stern}</td><td>{e(_werte_text(v['werte']))}{hinweis}</td>"
                          + "".join(zellen) + "</tr>")
        teile.append(f"<h2>{e(be)}</h2><table><tr><th>Nr.</th><th>Werte</th>{kopf}</tr>{''.join(zeilen)}</table>")
    if b["einstellung"] == "auto":
        from .autotuning import verlauf_html
        teile.append(verlauf_html(b))
    teile.append("<p>Grau: weniger als 5 % Abstand zur Referenz (bei Sternen innerhalb der Streuung).</p>")
    css = ".gleich{color:var(--muted)} .ab{color:#c0392b} .sieger{font-weight:600}"
    return ui.page(f"Vergleich {b['model']}", "".join(teile), extra_css=css)


# ---------- Abfragen für Server und Seiten ----------

ORDNER_RE = re.compile(r"\d{8}-\d{4}-[\w.-]+")


def ctx_passt(model: str, kandidaten: list, aktuell) -> list:
    """Kontextgrößen, die laut VRAM-Hochrechnung auf allen gemessenen Backends passen; kleinere als die jetzige
    passen immer, größere nur mit Hochrechnung."""
    from . import modellinfo
    gesamt = modellinfo._vram_gesamt()
    punkte = (modellinfo._messungen(model).get("vram") or {}) if gesamt else {}
    aktuell = int(_zahl(aktuell) or 0)
    aus = []
    for c in kandidaten:
        if aktuell and c <= aktuell:
            aus.append(c)
            continue
        schaetz = [modellinfo._hochrechnen(p, c) for p in punkte.values()]
        if punkte and all(s is not None and s <= gesamt - RESERVE_GB for s in schaetz):
            aus.append(c)
    return aus


def bericht_laden(ordner: str) -> dict:
    """vergleich.json eines Vergleichs; nur bloße Ordnernamen unter results/vergleich."""
    if not isinstance(ordner, str) or not ORDNER_RE.fullmatch(ordner):
        raise ValueError("Unbekannter Vergleich")
    try:
        return json.loads((RESULTS / "vergleich" / ordner / "vergleich.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("Unbekannter Vergleich") from None


def liste(model: str = None) -> list:
    """Vergleichsberichte, neueste zuerst; mit Ordnername."""
    aus = []
    for f in sorted((RESULTS / "vergleich").glob("*/vergleich.json"), reverse=True):
        try:
            b = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if model is None or b.get("model") == model:
            aus.append(dict(b, ordner=f.parent.name))
    return aus


def plan(model: str, einstellung: str = None) -> dict:
    """Angaben für den Dialog: verfügbare Einstellungen, vorgeschlagene Werte, Art, geschätzte Dauer."""
    from . import modellinfo
    preset, eigen = modellinfo.preset_von(model)
    if not eigen:
        raise ValueError("Kein eigener Eintrag in der models.ini; erst über Import anlegen")
    verf = verfuegbar(preset, modellinfo.drafter_fuer(model))
    e = einstellung if einstellung in verf else verf[0]
    passt = None
    if e == "ctx":
        c = int(_zahl(preset.get("ctx-size")) or 0)
        passt = ctx_passt(model, [x for x in (c // 2, c * 2) if x > 0], c)
    werte = werte_vorschlag(e, preset, passt)
    art = EINSTELLUNGEN[e]["art"]
    return {"verfuegbar": [{"key": k, "titel": EINSTELLUNGEN[k]["titel"], "art": EINSTELLUNGEN[k]["art"]}
                           for k in verf],
            "einstellung": e, "werte": werte, "art": art, "jetzt": _jetzt(e, preset),
            "dauer_s": dauer_schaetzung(model, art, ["vulkan", "rocm"], len(werte) + 1, False)}
