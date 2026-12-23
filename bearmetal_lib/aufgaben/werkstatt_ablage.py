"""Werkstatt-Aufgabe ablage: ein Skript, das einen Ordner nach festen Regeln aufräumt."""
import datetime
import pathlib
import re
import shutil
import tempfile

ORDNER = ["eingang", "ablage", "doppelt", "pruefen"]
SKRIPT = '''#!/bin/sh
python3 - <<'ENDE'
import datetime, os, re, shutil

def datum(name):
    for m in re.finditer(r"(?<![0-9])([0-9]{4})-([0-9]{2})-([0-9]{2})(?![0-9])", name):
        try:
            return datetime.date(*map(int, m.groups()))
        except ValueError:
            pass

def ziel(ordner, name):
    os.makedirs(ordner, exist_ok=True)
    kopf, endung = os.path.splitext(name)
    pfad, n = os.path.join(ordner, name), 2
    while os.path.exists(pfad):
        pfad, n = os.path.join(ordner, f"{kopf}-{n}{endung}"), n + 1
    return pfad

dateien = [os.path.join(o, f) for o, _, fs in os.walk("eingang") for f in fs]
gesehen = set()
for p in sorted(dateien, key=os.fsencode):
    name = os.path.basename(p)
    if name.startswith("."):
        continue
    with open(p, "rb") as f:
        inhalt = f.read()
    d = datum(name)
    if inhalt in gesehen:
        ordner = "doppelt"
    elif d is None:
        ordner = "pruefen"
    else:
        ordner = f"ablage/{d.year}/{d.month:02d}"
    gesehen.add(inhalt)
    shutil.move(p, ziel(ordner, name))
ENDE
'''
FEHLER = [  # (Name, alt, neu) im Skript
    ("gleiche Namen überschrieben", "    while os.path.exists(pfad):\n", "    while False:\n"),
    ("ungültiges Datum angenommen", "            return datetime.date(*map(int, m.groups()))\n",
     "            return type('D', (), dict(year=int(m[1]), month=int(m[2])))\n"),
    ("Datum vor Dublette geprüft", 'if inhalt in gesehen:\n        ordner = "doppelt"\n    elif d is None:\n        ordner = "pruefen"',
     'if d is None:\n        ordner = "pruefen"\n    elif inhalt in gesehen:\n        ordner = "doppelt"')]


def _datum(name):
    for m in re.finditer(r"(?<!\d)(\d{4})-(\d\d)-(\d\d)(?!\d)", name):
        try:
            return datetime.date(*map(int, m.groups()))
        except ValueError:
            continue
    return None


def ablegen(dateien: dict) -> dict:
    """Erwarteter Endzustand {Pfad: Inhalt} für die Dateien unter eingang/."""
    out, gesehen = {}, set()
    for pfad in sorted(dateien, key=lambda p: p.encode("utf-8")):
        name, inhalt = pfad.split("/")[-1], dateien[pfad]
        if name.startswith("."):
            out[pfad] = inhalt
            continue
        d = _datum(name)
        ordner = "doppelt" if inhalt in gesehen else "pruefen" if d is None else f"ablage/{d.year}/{d.month:02d}"
        gesehen.add(inhalt)
        kopf, punkt, endung = name.rpartition(".")
        kopf, endung = (kopf, "." + endung) if punkt else (name, "")
        ziel, n = f"{ordner}/{name}", 2
        while ziel in out:
            ziel, n = f"{ordner}/{kopf}-{n}{endung}", n + 1
        out[ziel] = inhalt
    return out


def eingang(rng) -> dict:
    """Beispielordner {Pfad: Inhalt}, in dem jede Regel mindestens einmal vorkommt."""
    worte = rng.sample(["Rechnung", "Angebot März", "Lieferschein", "Vertrag Köln", "Protokoll", "Müllgebühren", "Quittung", "Übergabe"], 8)
    orte = ["eingang", *(f"eingang/{o}" for o in rng.sample(["Büro", "alt", "Post vom Montag", "Scans/neu", "Ä-Akten"], 3))]

    def tag():
        return f"{rng.randint(2025, 2027)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
    out = {}

    def lege(ort, name, inhalt=None):
        out[f"{ort}/{name}"] = inhalt or f"{name} {rng.randint(10**6, 10**7)}\n"
        return out[f"{ort}/{name}"]
    ort = lambda: rng.choice(orte)  # noqa: E731
    gleich = f"{worte[0]} {tag()}.pdf"
    for o in rng.sample(orte, 3):  # derselbe Name mit verschiedenem Inhalt
        lege(o, gleich)
    a = lege(ort(), f"{worte[1]}_{tag()}.txt")
    b = lege(ort(), f"{tag()} {worte[2]}.pdf")
    lege(ort(), f"Kopie {worte[1]}.txt", a)  # Dublette ohne Datum
    for o in rng.sample(orte, 2):  # zwei Dubletten mit demselben Namen
        lege(o, f"Kopie {tag() if rng.random() < 0.5 else 'neu'} {worte[2]}.pdf" if rng.random() < 0.3 else f"Kopie {worte[2]}.pdf", b)
    lege(ort(), f"{worte[3]} {rng.randint(2025, 2027)}-{rng.choice(['02-30', '13-05', '04-31', '00-12'])}.pdf")
    lege(ort(), f"{worte[4]} {rng.randint(1, 28):02d}.{rng.randint(1, 12):02d}.2026.txt")
    for o in rng.sample(orte, 2):
        lege(o, f"{worte[5]}.pdf")
    lege(ort(), f"{worte[6]} {tag()}")  # ohne Endung
    lege(ort(), f"{worte[7]} {tag()}.tar.gz")
    lege(ort(), f".{rng.choice(['entwurf', 'sperre'])} {tag()}.txt")
    return out


def stand(ordner) -> dict:
    ordner = pathlib.Path(ordner)
    return {f.relative_to(ordner).as_posix(): f.read_bytes() for o in ORDNER for f in (ordner / o).rglob("*") if f.is_file() and not f.is_symlink()}


def pruefe(w, sandbox, beispiele) -> tuple:
    """Skript des Modells in frischen Ordnern zweimal laufen lassen. (ok, Detail)"""
    if w.lesen("werkzeug/ablage.sh") is None:
        return False, "werkzeug/ablage.sh fehlt"
    for nr, dateien in enumerate(beispiele, 1):
        soll = {p: i.encode("utf-8") for p, i in ablegen(dateien).items()}
        with tempfile.TemporaryDirectory(prefix="bearmetal-ablage-", ignore_cleanup_errors=True) as tmp:
            ziel = pathlib.Path(tmp) / "w"
            shutil.copytree(w.dir, ziel, symlinks=True, ignore=lambda d, namen: ORDNER if pathlib.Path(d) == w.dir else [])
            for p, inhalt in dateien.items():
                (ziel / p).parent.mkdir(parents=True, exist_ok=True)
                (ziel / p).write_bytes(inhalt.encode("utf-8"))
            for o in ORDNER:
                (ziel / o).mkdir(exist_ok=True)
            for f in [ziel, *ziel.rglob("*")]:
                if not f.is_symlink():
                    f.chmod(0o777 if f.is_dir() else 0o666)
            for lauf in (1, 2):
                r = sandbox.shell(ziel, "sh werkzeug/ablage.sh", timeout=60)
                ist = stand(ziel)
                if ist != soll:
                    fehlt, zuviel = sorted(set(soll) - set(ist)), sorted(set(ist) - set(soll))
                    anders = sorted(p for p in set(soll) & set(ist) if soll[p] != ist[p])
                    return False, (f"Beispielordner {nr}, Aufruf {lauf}: fehlt {fehlt[:4]}, zu viel {zuviel[:4]}, falscher Inhalt {anders[:4]}"
                                   f"; exit {r['exit']} {r['ausgabe'][-200:]}")
    return True, f"{len(beispiele)} Beispielordner, je zwei Aufrufe richtig"


MELDUNG = """Unser Ordner eingang/ läuft voll. Schreibe das Skript werkzeug/ablage.sh, das alle Dateien in eingang/ samt Unterordnern aufräumt.
Aufgerufen wird es im Projektordner mit: sh werkzeug/ablage.sh
Gehe die Dateien nach ihrem Pfad ab eingang/ sortiert durch, verglichen Byte für Byte (wie LC_ALL=C sort). Für jede Datei gilt die erste passende Regel:
1. Beginnt der Dateiname mit einem Punkt, bleibt sie liegen und zählt auch bei Regel 2 nicht mit.
2. Hatte eine frühere Datei dieses Aufrufs denselben Inhalt, kommt sie nach doppelt/, auch wenn ihr Name kein Datum enthält.
3. Steht im Dateinamen kein gültiges Datum JJJJ-MM-TT (den 30. Februar gibt es nicht), kommt sie nach pruefen/.
4. Sonst kommt sie nach ablage/JJJJ/MM/, passend zum Datum im Dateinamen.
Der Dateiname bleibt gleich, die Unterordner von eingang/ entfallen. Ist der Name am Ziel schon vergeben, kommt -2 vor die Endung (vor den letzten Punkt, ohne Endung ans Ende), dann -3 und so weiter. Das gilt in allen drei Zielordnern.
Namen enthalten Leerzeichen und Umlaute. Keine Datei darf verloren gehen. Ein zweiter Aufruf ohne neue Dateien darf nichts ändern. ablage/, doppelt/ und pruefen/ sind am Anfang leer oder fehlen. Leere Unterordner in eingang/ sind egal.
Zum Ausprobieren liegen Beispieldateien in eingang/; geprüft wird mit anderen Ordnern."""
