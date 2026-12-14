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

from .common import RESULTS, slug

ZEILEN_DATEIEN = ("results.json", "summary.json", "attempts.json")
NICHT_DURCHSUCHEN = {"jobs", "modelle", "papierkorb"}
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


def _eigene_datei(name: str, im_log_ordner: bool, s: str, s_log: str) -> bool:
    if name == s or name.rsplit(".", 1)[0] == s or name == f"vs_{s}.html":
        return True
    return im_log_ordner and re.match(rf"^{re.escape(s_log)}_(vulkan|rocm)_", name) is not None


def ergebnisse(model: str, base: pathlib.Path = None) -> list:
    """Alles, was zu diesem Modell gespeichert ist: Zeilen und Bewertungen in Laufdateien, eigene Dateien und Ordner
    (Antworten, Szenen, Logs, vs-Seiten) und die zwischengespeicherte Modell-Info."""
    base = pathlib.Path(base or RESULTS)
    s, s_log = slug(model), re.sub(r"[^A-Za-z0-9._-]+", "_", model)
    out = []
    if base.is_dir():
        for lauf in _laeufe(base):
            for wurzel, ordner, dateien in os.walk(lauf):
                w = pathlib.Path(wurzel)
                for o in list(ordner):
                    if o == s:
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
                    elif n != "index.html" and _eigene_datei(n, w.name == "logs", s, s_log):
                        k, art = 1, "datei"
                    else:
                        continue
                    if k:
                        out.append({"lauf": lauf, "art": art, "pfad": p, "anzahl": k})
    from . import modellinfo
    info = modellinfo._datei(model)
    if info.is_file():
        out.append({"lauf": None, "art": "datei", "pfad": info, "anzahl": 1})
    return out


def umfang(treffer: list) -> dict:
    return {"laeufe": len({t["lauf"] for t in treffer if t["lauf"] is not None}),
            "zeilen": sum(t["anzahl"] for t in treffer if t["art"] in ("zeilen", "csv")),
            "bewertungen": sum(t["anzahl"] for t in treffer if t["art"] == "bewertungen"),
            "dateien": sum(1 for t in treffer if t["art"] == "datei")}
