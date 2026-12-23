"""Modelle löschen: Abschnitt aus der models.ini, Ergebnisse (in den Papierkorb) und auf Wunsch die Modelldatei.

Lesend: was ein Modell an Ergebnissen und Dateien hat (für den Dialog im Reiter Modelle).
Schreibend (Befehl `loeschen`, läuft als Job in der Warteschlange): Sicherung, Abschnitt entfernen, llama neu
starten, prüfen; erst wenn llama sauber läuft, Ergebnisse in den Papierkorb und Dateien löschen.
"""
import csv
import io
import json
import os
import pathlib
import re

from .common import RESULTS, bench_lock, slug, stopp_ignorieren

ZEILEN_DATEIEN = ("results.json", "summary.json", "attempts.json")
NICHT_DURCHSUCHEN = {"jobs", "modelle", "papierkorb", "vergleich"}
_KOPF = re.compile(r"^\[(.*)\]\s*$")


# ---------- models.ini ----------

def _leer(z: str) -> bool:
    return not z.strip()


def _kommentar(z: str) -> bool:
    return z.lstrip().startswith(("#", ";"))


def abschnitt_entfernen(text: str, name: str) -> str:
    """Abschnitt [name] samt direkt darüberstehender Kommentarzeilen entfernen. Kommentare direkt vor der nächsten
    Kopfzeile gehören zur nächsten und bleiben; alle anderen Zeilen bleiben byte-gleich."""
    if name == "*":
        raise ValueError("Die globalen Einstellungen [*] lassen sich nicht löschen")
    z = text.splitlines(keepends=True)
    kopf = [i for i, x in enumerate(z) if _KOPF.match(x.rstrip("\r\n"))]
    treffer = [i for i in kopf if _KOPF.match(z[i].rstrip("\r\n")).group(1) == name]
    if not treffer:
        raise ValueError(f"[{name}] steht nicht in der models.ini")
    start = treffer[0]
    naechster = next((i for i in kopf if i > start), len(z))
    ende = naechster
    if naechster < len(z):  # Kommentarblock vor der nächsten Kopfzeile gehört dorthin
        while ende > start + 1 and (_kommentar(z[ende - 1]) or _leer(z[ende - 1])):
            ende -= 1
        while ende < naechster and _leer(z[ende]):  # Leerzeilen davor fallen mit weg
            ende += 1
    while start > 0 and _kommentar(z[start - 1]):
        start -= 1
    rest = z[:start] + z[ende:]
    if 0 < start < len(rest) and _leer(rest[start - 1]) and _leer(rest[start]):
        del rest[start]
    if start == len(rest):  # war der letzte Abschnitt: keine Leerzeilen am Ende stehen lassen
        while rest and _leer(rest[-1]):
            rest.pop()
    return "".join(rest)


# ---------- Ergebnisse finden ----------

def _laeufe(base: pathlib.Path):
    for art in sorted(p for p in base.iterdir() if p.is_dir() and p.name not in NICHT_DURCHSUCHEN):
        for lauf in sorted(p for p in art.iterdir() if p.is_dir()):
            yield lauf


def _json_zeilen(pfad, model):
    try:
        d = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    return sum(1 for x in d if isinstance(x, dict) and x.get("model") == model) if isinstance(d, list) else 0


def _csv_zeilen(pfad, model):
    try:
        return sum(1 for r in csv.DictReader(io.StringIO(pfad.read_text(encoding="utf-8")))
                   if r.get("model") == model)
    except (OSError, csv.Error, UnicodeDecodeError):
        return 0


def _bewertungen(pfad, model):
    try:
        d = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    return sum(1 for k in d if k.split("|", 1)[0] == model) if isinstance(d, dict) else 0


BACKENDS = ("vulkan", "rocm")


def _eigene_datei(w: pathlib.Path, lauf: pathlib.Path, name: str, s: str, s_log: str) -> bool:
    """Nur an den bekannten Stellen: <backend>/<slug>.*, vs_<slug>.html im Lauf, logs/<slug>_<backend>_*."""
    if w.name in BACKENDS and w.parent == lauf:
        return name.rsplit(".", 1)[0] == s
    if w == lauf:
        return name == f"vs_{s}.html"
    if w.name == "logs" and w.parent == lauf:
        return re.match(rf"^{re.escape(s_log)}_(vulkan|rocm)_", name) is not None
    return False


def _eigener_ordner(w: pathlib.Path, lauf: pathlib.Path, name: str, s: str) -> bool:
    """antworten/<backend>/<slug> bzw. texte/<backend>/<slug>."""
    return name == s and w.name in BACKENDS and w.parent.name in ("antworten", "texte") and w.parent.parent == lauf


def _namen_in(lauf: pathlib.Path) -> set:
    namen = set()
    for n in ZEILEN_DATEIEN:
        try:
            d = json.loads((lauf / n).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, list):
            namen |= {x["model"] for x in d if isinstance(x, dict) and isinstance(x.get("model"), str)}
    try:
        namen |= {k.split("|", 1)[0] for k in json.loads((lauf / "ratings.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError, AttributeError):
        pass
    return namen


def kollisionen(model: str, base: pathlib.Path = None, weitere=()) -> list:
    """Andere Modelle, deren Dateinamen gleich wären (slug); deren Dateien fasst das Löschen nicht an."""
    base = pathlib.Path(base or RESULTS)
    namen = set(weitere)
    if base.is_dir():
        for lauf in _laeufe(base):
            namen |= _namen_in(lauf)
    s, s_log = slug(model), re.sub(r"[^A-Za-z0-9._-]+", "_", model)
    return sorted(n for n in namen - {model}
                  if slug(n) == s or re.sub(r"[^A-Za-z0-9._-]+", "_", n) == s_log)


def ergebnisse(model: str, base: pathlib.Path = None, weitere=()) -> list:
    """Alles, was zu diesem Modell gespeichert ist: Zeilen und Bewertungen in Laufdateien, eigene Dateien und Ordner
    (Antworten, Szenen, Logs, vs-Seiten) und die zwischengespeicherte Modell-Info."""
    base = pathlib.Path(base or RESULTS)
    s, s_log = slug(model), re.sub(r"[^A-Za-z0-9._-]+", "_", model)
    dateien_auch = not kollisionen(model, base, weitere)  # gleicher Dateiname: nur Zeilen, keine Dateien
    out = []
    if base.is_dir():
        for lauf in _laeufe(base):
            for wurzel, ordner, dateien in os.walk(lauf):
                w = pathlib.Path(wurzel)
                for o in list(ordner):
                    if dateien_auch and _eigener_ordner(w, lauf, o, s):
                        out.append({"lauf": lauf, "art": "datei", "pfad": w / o, "anzahl": 1})
                        ordner.remove(o)
                for n in dateien:
                    p = w / n
                    if n in ZEILEN_DATEIEN:
                        k, art = _json_zeilen(p, model), "zeilen"
                    elif n == "ratings.json":
                        k, art = _bewertungen(p, model), "bewertungen"
                    elif n.endswith(".csv"):
                        k, art = _csv_zeilen(p, model), "csv"
                    elif dateien_auch and _eigene_datei(w, lauf, n, s, s_log):
                        k, art = 1, "datei"
                    else:
                        continue
                    if k:
                        out.append({"lauf": lauf, "art": art, "pfad": p, "anzahl": k})
    from . import modellinfo
    info = modellinfo._datei(model)
    if dateien_auch and info.is_file():
        out.append({"lauf": None, "art": "datei", "pfad": info, "anzahl": 1})
    return out


def umfang(treffer: list) -> dict:
    return {"laeufe": len({t["lauf"] for t in treffer if t["lauf"] is not None}),
            "zeilen": sum(t["anzahl"] for t in treffer if t["art"] in ("zeilen", "csv")),
            "bewertungen": sum(t["anzahl"] for t in treffer if t["art"] == "bewertungen"),
            "dateien": sum(1 for t in treffer if t["art"] == "datei")}


# ---------- Modelldatei ----------

_SPLIT = re.compile(r"^(.*)-\d{5}-of-(\d{5})\.gguf$")


def _dateien_von(preset, info) -> list:
    """Host-Pfade der GGUF-Datei(en) eines Eintrags (alle Teile einer geteilten Datei); leer, wenn nicht da."""
    from . import korrektheit as K
    if not preset:
        return []
    try:
        erst = info.to_host(K.resolve_model(preset, info))
    except (FileNotFoundError, RuntimeError, ValueError, OSError):
        return []
    m = _SPLIT.match(erst.name)
    teile = sorted(erst.parent.glob(f"{glob_escape(m.group(1))}-?????-of-{m.group(2)}.gguf")) if m else [erst]
    return [p for p in teile if p.exists() or p.is_symlink()]


def glob_escape(s: str) -> str:
    return re.sub(r"([*?\[])", r"[\1]", s)


def _echt(p: pathlib.Path) -> pathlib.Path:
    return p.resolve() if p.is_symlink() else p


def modelldateien(model: str, presets: dict, base: dict, live: list, info) -> dict:
    """Datei(en) eines Eintrags auf der SSD, Größe, ob im HF-Cache, und welche anderen Einträge (models.ini oder
    HF-Cache) dieselbe Datei nutzen. mmproj- und MTP-Dateien gehören nie dazu."""
    from . import korrektheit as K
    eigene = _dateien_von(K.preset_fuer(model, presets, base), info)
    echt = {_echt(p) for p in eigene}
    dateien = list(eigene) + sorted(e for e in echt if e not in eigene)
    gb = sum(e.stat().st_size for e in echt if e.exists()) / 1e9
    mit = []
    for name in list(presets) + [x for x in live if x not in presets]:
        if name == model:
            continue
        if echt & {_echt(p) for p in _dateien_von(K.preset_fuer(name, presets, base), info)}:
            mit.append(name)
    return {"dateien": dateien, "gb": gb, "hf_cache": any(p.is_symlink() or "snapshots" in p.parts for p in eigene),
            "mitbenutzer": mit}


# ---------- Papierkorb ----------

AUFBEWAHREN_TAGE = 30


def _korb(korb=None) -> pathlib.Path:
    return pathlib.Path(korb or RESULTS / "papierkorb")


def _wurzel(wurzel=None) -> pathlib.Path:
    from .common import DATA
    return pathlib.Path(wurzel or DATA)


def _json_schreiben(pfad: pathlib.Path, daten):
    """Bestehende Dateien behalten ihre Zeit: Bei Läufen gilt sie als Zeitpunkt der Messung (modellinfo)."""
    zeit = pfad.stat() if pfad.exists() else None
    tmp = pfad.with_name(pfad.name + ".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")
    if zeit:
        os.utime(tmp, ns=(zeit.st_atime_ns, zeit.st_mtime_ns))
    os.replace(tmp, pfad)


def _csv_lesen(pfad):
    with open(pfad, newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def _csv_schreiben(pfad, felder, zeilen):
    tmp = pfad.with_name(pfad.name + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, felder, extrasaction="ignore")
        w.writeheader()
        w.writerows(zeilen)
    os.replace(tmp, pfad)


def in_papierkorb(model: str, treffer: list, korb=None, wurzel=None) -> pathlib.Path:
    """Zeilen und Bewertungen dieses Modells aus den Laufdateien nehmen und eigene Dateien verschieben; alles
    Entfernte liegt danach mit Manifest im Papierkorb und lässt sich wiederherstellen."""
    import datetime
    import shutil
    import time
    korb, wurzel = _korb(korb), _wurzel(wurzel)
    name = f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{slug(model)}"
    ordner, i = korb / name, 2
    while ordner.exists():
        ordner, i = korb / f"{name}-{i}", i + 1
    (ordner / "dateien").mkdir(parents=True)
    eintraege = []
    manifest = {"model": model, "zeit": time.time(), "umfang": umfang(treffer), "eintraege": eintraege}
    _json_schreiben(ordner / "manifest.json", manifest)  # zuerst: auch ein Abbruch hinterlässt eine Spur
    for n, t in enumerate(treffer):
        p, rel = t["pfad"], t["pfad"].relative_to(wurzel).as_posix()
        # Immer erst ins Manifest, dann ändern: ein Abbruch dazwischen verliert nichts (Wiederherstellen überspringt,
        # was noch da ist)
        if t["art"] == "zeilen":
            d = json.loads(p.read_text(encoding="utf-8"))
            weg = [x for x in d if isinstance(x, dict) and x.get("model") == model]
            eintraege.append({"art": "zeilen", "pfad": rel, "entfernt": weg})
            _json_schreiben(ordner / "manifest.json", manifest)
            _json_schreiben(p, [x for x in d if x not in weg])
        elif t["art"] == "csv":
            felder, zeilen = _csv_lesen(p)
            eintraege.append({"art": "csv", "pfad": rel, "felder": felder,
                              "entfernt": [z for z in zeilen if z.get("model") == model]})
            _json_schreiben(ordner / "manifest.json", manifest)
            _csv_schreiben(p, felder, [z for z in zeilen if z.get("model") != model])
        elif t["art"] == "bewertungen":
            d = json.loads(p.read_text(encoding="utf-8"))
            weg = {k: v for k, v in d.items() if k.split("|", 1)[0] == model}
            eintraege.append({"art": "bewertungen", "pfad": rel, "entfernt": weg})
            _json_schreiben(ordner / "manifest.json", manifest)
            _json_schreiben(p, {k: v for k, v in d.items() if k not in weg})
        else:
            ablage = f"dateien/{n}"
            eintraege.append({"art": "datei", "pfad": rel, "ablage": ablage})
            _json_schreiben(ordner / "manifest.json", manifest)
            shutil.move(str(p), str(ordner / ablage))
    return ordner


def wiederherstellen(ordner: pathlib.Path, wurzel=None) -> list:
    """Entferntes zurückspielen; Zeilen und Bewertungen, die seither dazukamen, bleiben. Gibt übersprungene Pfade
    zurück (Datei existiert schon wieder)."""
    import shutil
    wurzel, ordner = _wurzel(wurzel), pathlib.Path(ordner)
    m = json.loads((ordner / "manifest.json").read_text(encoding="utf-8"))
    uebersprungen, bleiben = [], []
    for e in m["eintraege"]:
        p = wurzel / e["pfad"]
        p.parent.mkdir(parents=True, exist_ok=True)
        if e["art"] == "zeilen":  # nur fehlende Zeilen: ein zweiter Versuch verdoppelt nichts
            d = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else []
            _json_schreiben(p, d + [x for x in e["entfernt"] if x not in d])
        elif e["art"] == "csv":
            felder, zeilen = _csv_lesen(p) if p.is_file() else (e["felder"], [])
            _csv_schreiben(p, felder or e["felder"], zeilen + [z for z in e["entfernt"] if z not in zeilen])
        elif e["art"] == "bewertungen":
            d = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
            _json_schreiben(p, {**e["entfernt"], **d})
        elif not (ordner / e["ablage"]).exists():
            pass  # schon zurück (früherer Versuch) oder nie verschoben (Abbruch beim Löschen)
        elif p.exists():  # inzwischen neu entstanden: Kopie im Papierkorb behalten
            uebersprungen.append(e["pfad"])
            bleiben.append(e)
        else:
            shutil.move(str(ordner / e["ablage"]), str(p))
    if bleiben:
        m["eintraege"] = bleiben
        m["umfang"] = {"laeufe": 0, "zeilen": 0, "bewertungen": 0, "dateien": len(bleiben)}
        _json_schreiben(ordner / "manifest.json", m)
    else:
        shutil.rmtree(ordner)
    return uebersprungen


def papierkorb_liste(korb=None) -> list:
    out = []
    korb = _korb(korb)
    for o in korb.iterdir() if korb.is_dir() else []:
        try:
            m = json.loads((o / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"ordner": o.name, "model": m["model"], "zeit": m["zeit"], "umfang": m["umfang"]})
    return sorted(out, key=lambda x: -x["zeit"])


def aufraeumen(tage: int = AUFBEWAHREN_TAGE, korb=None) -> int:
    """Einträge im Papierkorb, die älter als `tage` sind, endgültig löschen."""
    import shutil
    import time
    grenze, n = time.time() - tage * 86400, 0
    for e in papierkorb_liste(korb):
        if e["zeit"] < grenze:
            shutil.rmtree(_korb(korb) / e["ordner"], ignore_errors=True)
            n += 1
    return n


# ---------- Job ----------

def _warte_weg(name, port) -> bool:
    """True, sobald llama wieder antwortet und das Modell nicht mehr anbietet."""
    import time
    from . import hf_import as H
    ende = time.time() + H.WARTEN_S
    while True:
        live = H._live(port)
        if live and name not in live:
            return True
        if time.time() >= ende:
            return False
        time.sleep(3)


def _ini_entfernen(model, ini, alt, cargs, port) -> bool:
    """Sicherung, Abschnitt entfernen, prüfen, neu starten, warten. Bei jedem Fehler Sicherung zurück."""
    from . import hf_import as H
    from .korrektheit import load_presets
    bak = H.sicherung(ini)
    ok, gestartet = False, False
    try:
        roh = ini.read_bytes().decode("utf-8")
        H.schreiben(ini, abschnitt_entfernen(roh, model).encode("utf-8"))
        print(f"[{model}] aus {ini} entfernt, Sicherung {bak.name}", flush=True)
        neu = load_presets(ini)
        if set(neu) != set(alt) - {model} or any(neu[k] != alt[k] for k in neu):
            raise ValueError("Die models.ini liest sich nach dem Entfernen anders als erwartet")
        gestartet = True
        H._neu_starten(cargs)
        ok = _warte_weg(model, port)
        if not ok:
            print(f"llama läuft nach {H.WARTEN_S} s nicht wieder oder bietet {model} noch an.", flush=True)
    except BaseException as e:  # auch Stopp (SIGINT): nichts Halbes stehen lassen
        print(f"Entfernen fehlgeschlagen: {type(e).__name__}: {e}", flush=True)
        ok = False
    finally:
        if not ok:
            stopp_ignorieren()
            print("Sicherung wird zurückgespielt; Ergebnisse und Dateien bleiben unberührt.", flush=True)
            H.zurueckspielen(ini, bak)
            try:
                if gestartet:
                    H._neu_starten(cargs)
            except BaseException as e:
                print(f"llama konnte nicht neu gestartet werden ({type(e).__name__}: {e}). models.ini ist "
                      "zurückgesetzt; Container von Hand starten.", flush=True)
    return ok


def _dateien_loeschen(dateien: list):
    """GGUF-Dateien (und im HF-Cache Symlink plus Blob) löschen; leere Snapshot-Ordner mit aufräumen."""
    import shutil
    snapshots = set()
    for p in sorted(dateien, key=lambda x: not x.is_symlink()):  # erst Symlinks, dann Blobs
        if p.is_symlink():
            snapshots.add(p.parent)
        if p.exists() or p.is_symlink():
            p.unlink()
            print(f"gelöscht: {p}", flush=True)
    for s in snapshots:
        snaps = s.parent  # models--org--name/snapshots
        repo = snaps.parent
        if snaps.name == "snapshots" and repo.name.startswith("models--") \
                and not any(x.is_file() or x.is_symlink() for x in snaps.rglob("*")):
            try:
                shutil.rmtree(repo)  # nichts mehr verlinkt: ganzes Repo samt Blobs weg
                print(f"leerer Cache-Ordner entfernt: {repo}", flush=True)
            except OSError as e:
                print(f"Cache-Ordner {repo} nicht entfernt: {e}", flush=True)


def main(argv=None):
    import argparse
    import sys
    from . import hf_import as H, jobs, modelle, modellinfo
    ap = argparse.ArgumentParser(prog="bearmetal.py loeschen", description="Modell löschen")
    ap.add_argument("--model", required=True)
    ap.add_argument("--ini", action="store_true", help="Abschnitt aus der models.ini entfernen")
    ap.add_argument("--ergebnisse", action="store_true", help="Ergebnisse in den Papierkorb")
    ap.add_argument("--datei", action="store_true", help="Modelldatei von der SSD löschen")
    ap.add_argument("--container", default=jobs.CONFIG["container"])
    ap.add_argument("--port", type=int, default=jobs.CONFIG["llama_port"])
    a = ap.parse_args(argv)
    if not (a.ini or a.ergebnisse or a.datei):
        print("Nichts gewählt.", flush=True)
        sys.exit(1)
    bench_lock()
    try:
        presets, base, ini = modellinfo.presets(a.container)
        if a.ini and a.model not in presets:
            raise ValueError(f"[{a.model}] steht nicht in der models.ini")
        if a.datei and a.model in presets and not a.ini:
            raise ValueError("Die Modelldatei nur zusammen mit dem Eintrag löschen, sonst zeigt die models.ini "
                             "auf eine fehlende Datei")
        dateien = []
        if a.datei:
            d = modelldateien(a.model, presets, base, H._live(a.port), modellinfo.container_info(a.container))
            dateien = d["dateien"]
            if not dateien:
                raise ValueError("Keine Modelldatei gefunden")
            gesperrt = sorted({str(p.parent) for p in dateien if not os.access(p.parent, os.W_OK)})
            if gesperrt:
                raise ValueError(f"Keine Schreibrechte in {', '.join(gesperrt)} (Datei vermutlich vom llama-Container "
                                 "als root geladen). Auf dem Server mit sudo löschen")
            print(f"Modelldatei: {d['gb']:.1f} GB" + (f", auch genutzt von: {', '.join(d['mitbenutzer'])}"
                                                       if d["mitbenutzer"] else ""), flush=True)
        cargs = H._compose_args(a.container) if (a.ini or a.datei) else None
    except (ValueError, SystemExit, OSError, RuntimeError) as e:  # vor jeder Änderung
        print(f"Abgebrochen, nichts geändert: {e}", flush=True)
        sys.exit(1)
    if a.ini and not _ini_entfernen(a.model, ini, presets, cargs, a.port):
        sys.exit(1)
    if a.ergebnisse:
        k = kollisionen(a.model, weitere=list(presets))
        if k:
            print(f"Gleicher Dateiname wie {', '.join(k)}: nur Zeilen und Bewertungen, keine Dateien.", flush=True)
        t = ergebnisse(a.model, weitere=list(presets))
        if t:
            ordner = in_papierkorb(a.model, t)
            u = umfang(t)
            print(f"Ergebnisse im Papierkorb ({ordner.name}): {u['zeilen']} Zeilen, {u['bewertungen']} Bewertungen, "
                  f"{u['dateien']} Dateien aus {u['laeufe']} Läufen", flush=True)
        else:
            print("Keine Ergebnisse vorhanden.", flush=True)
    if a.datei:
        try:
            _dateien_loeschen(dateien)
        except PermissionError as e:
            print(f"Keine Berechtigung zum Löschen: {e}. Die Datei gehört vermutlich root (vom llama-Container "
                  "heruntergeladen); auf dem Server mit sudo löschen.", flush=True)
            sys.exit(1)
        try:  # llama soll die Datei (auch als HF-Cache-Eintrag) nicht mehr anbieten
            H._neu_starten(cargs)
        except BaseException as e:
            print(f"Modelldatei gelöscht, aber der llama-Neustart ist fehlgeschlagen ({type(e).__name__}: {e}). "
                  "llama läuft womöglich nicht; Container von Hand starten.", flush=True)
            if a.ini or a.datei:
                modelle.vergessen(a.model)
            sys.exit(1)
    if a.ini or a.datei:  # nur Ergebnisse gelöscht: der Schalter „in Testauswahl“ bleibt, wie er war
        modelle.vergessen(a.model)
    print("Fertig.", flush=True)
