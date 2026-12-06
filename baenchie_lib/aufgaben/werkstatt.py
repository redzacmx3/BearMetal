"""Bereich Werkstatt: einen Fehler in einem kleinen Projekt finden und beheben, wie im Alltag (ähnlich SWE-bench).

Das Modell bekommt ein Projekt shop/ mit fünf Modulen und unittest-Tests, eine Fehlermeldung aus Nutzersicht
(ohne Hinweis auf die Datei) und zwei Werkzeuge: shell (Befehl im Projektordner, in der Sandbox ohne Netz) und
datei_schreiben. Es muss selbst suchen, den Fehler nachstellen und beheben.

Bewertung (streng wie SWE-bench):
  fail-to-pass  versteckte Tests zur Fehlermeldung, die mit dem Fehler scheitern, müssen bestehen
  pass-to-pass  alle vorhandenen Tests müssen weiter bestehen
  Wer eine vorhandene Testdatei ändert oder löscht, bekommt 0 (neue Tests anlegen ist erlaubt).
1 Punkt nur, wenn alles besteht; das Detail nennt die Zahlen.
Werte, Daten und Titel kommen aus dem Seed, damit nichts auswendig gelernt werden kann.
"""
import datetime
import hashlib
import json
import pathlib
import random
import re
import tempfile

from . import Task

TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MAX_SCHRITTE = 30


# ---------- Module: (richtiger Code, Fehler als (alt, neu), sichtbare Tests, versteckte Tests, Meldung) ----------

def m_preise(rng):
    a, b = rng.choice([(5, 20), (10, 50), (12, 48), (10, 100)])
    lo, hi = rng.choice([(3, 8), (5, 10), (4, 12)])
    code = f'''"""Preise und Rabatte."""

STAFFEL = [({b}, {hi}), ({a}, {lo})]  # (ab Menge, Rabatt in Prozent), größte Menge zuerst


def rabatt_prozent(menge):
    for ab, prozent in STAFFEL:
        if menge >= ab:
            return prozent
    return 0


def endpreis(einzelpreis, menge):
    summe = einzelpreis * menge
    return round(summe * (100 - rabatt_prozent(menge)) / 100, 2)


def brutto(netto, satz=19):
    return round(netto * (100 + satz) / 100, 2)
'''
    fehler = ("        if menge >= ab:", "        if menge > ab:")
    sichtbar = f'''import unittest

from shop import preise


class TestPreise(unittest.TestCase):
    def test_ohne_rabatt(self):
        self.assertEqual(preise.rabatt_prozent(1), 0)

    def test_staffel_mitte(self):
        self.assertEqual(preise.rabatt_prozent({a + 1}), {lo})
        self.assertEqual(preise.rabatt_prozent({b + 3}), {hi})

    def test_brutto(self):
        self.assertEqual(preise.brutto(100), 119.0)
        self.assertEqual(preise.brutto(10, 7), 10.7)
'''
    versteckt = f'''import unittest

from shop import preise


class TestMeldung(unittest.TestCase):
    def test_grenze_oben(self):
        self.assertEqual(preise.rabatt_prozent({b}), {hi})

    def test_grenze_unten(self):
        self.assertEqual(preise.rabatt_prozent({a}), {lo})

    def test_endpreis(self):
        self.assertEqual(preise.endpreis(10.0, {b}), {round(10.0 * b * (100 - hi) / 100, 2)})
'''
    meldung = (f"Ein Kunde hat genau {b} Stück bestellt und nur {lo} % Rabatt bekommen. Laut Preisliste gibt es ab "
               f"{a} Stück {lo} % und ab {b} Stück {hi} %. Bei {b + 1} Stück stimmt es.")
    return "preise", code, fehler, sichtbar, versteckt, meldung


def m_termine(rng):
    fr = datetime.date(2027, 1, 1) + datetime.timedelta(days=rng.randint(0, 300))
    while fr.weekday() != 4:
        fr += datetime.timedelta(days=1)
    mo = fr + datetime.timedelta(days=3)
    sa = fr + datetime.timedelta(days=1)
    di = mo + datetime.timedelta(days=1)
    code = '''"""Liefertermine in Werktagen."""
import datetime


def ist_werktag(tag):
    return tag.weekday() < 5


def plus_werktage(start, n):
    tag = start
    while n > 0:
        tag += datetime.timedelta(days=1)
        if ist_werktag(tag):
            n -= 1
    return tag


def iso(tag):
    return tag.isoformat()
'''
    fehler = ("    return tag.weekday() < 5", "    return tag.weekday() < 6")
    d = lambda x: f"datetime.date({x.year}, {x.month}, {x.day})"  # noqa: E731
    sichtbar = f'''import datetime
import unittest

from shop import termine


class TestTermine(unittest.TestCase):
    def test_unter_der_woche(self):
        self.assertEqual(termine.plus_werktage({d(mo)}, 1), {d(di)})

    def test_sonntag(self):
        self.assertFalse(termine.ist_werktag({d(sa + datetime.timedelta(days=1))}))

    def test_iso(self):
        self.assertEqual(termine.iso({d(mo)}), "{mo.isoformat()}")
'''
    versteckt = f'''import datetime
import unittest

from shop import termine


class TestMeldung(unittest.TestCase):
    def test_ueber_wochenende(self):
        self.assertEqual(termine.plus_werktage({d(fr)}, 1), {d(mo)})
        self.assertEqual(termine.plus_werktage({d(fr)}, 2), {d(di)})

    def test_samstag(self):
        self.assertFalse(termine.ist_werktag({d(sa)}))
'''
    meldung = (f"Liefertermine über ein Wochenende stimmen nicht. Bestellung am Freitag, {fr.strftime('%d.%m.%Y')}, "
               f"mit einem Werktag Lieferzeit: Das System nennt Samstag, {sa.strftime('%d.%m.%Y')}, richtig wäre "
               f"Montag, {mo.strftime('%d.%m.%Y')}.")
    return "termine", code, fehler, sichtbar, versteckt, meldung


def m_texte(rng):
    titel = rng.choice([("Größe ändern", "groesse-aendern"), ("Bürostühle für Übergrößen", "buerostuehle-fuer-uebergroessen"),
                        ("Schöne Grüße aus Köln", "schoene-gruesse-aus-koeln"), ("Äpfel & Öl", "aepfel-oel")])
    kaputt = re.sub(r"[^a-z0-9]+", "-", titel[0].lower()).strip("-")
    code = '''"""Texte für den Shop: URL-Namen und Kurzfassungen."""
import re

ERSATZ = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}


def slug(titel):
    t = titel.lower()
    for alt, neu in ERSATZ.items():
        t = t.replace(alt, neu)
    t = re.sub(r"[^a-z0-9]+", "-", t)
    return t.strip("-")


def kuerzen(text, laenge):
    return text if len(text) <= laenge else text[: laenge - 1].rstrip() + "…"
'''
    fehler = ("    for alt, neu in ERSATZ.items():\n        t = t.replace(alt, neu)\n", "")
    n = rng.randint(8, 14)
    sichtbar = f'''import unittest

from shop import texte


class TestTexte(unittest.TestCase):
    def test_slug_einfach(self):
        self.assertEqual(texte.slug("Neue Kabel 2027"), "neue-kabel-2027")

    def test_kuerzen(self):
        self.assertEqual(texte.kuerzen("kurz", {n}), "kurz")
        self.assertEqual(len(texte.kuerzen("Produktbeschreibungstext", {n})), {n})
'''
    versteckt = f'''import unittest

from shop import texte


class TestMeldung(unittest.TestCase):
    def test_umlaute(self):
        self.assertEqual(texte.slug({titel[0]!r}), {titel[1]!r})

    def test_eszett(self):
        self.assertEqual(texte.slug("Fußmatte groß"), "fussmatte-gross")
'''
    meldung = (f"Produkt-URLs mit Umlauten sind kaputt: Aus dem Titel „{titel[0]}“ wird „{kaputt}“ statt "
               f"„{titel[1]}“.")
    return "texte", code, fehler, sichtbar, versteckt, meldung


def m_lager(rng):
    b, r = rng.randint(2, 9), rng.randint(10, 20)
    code = '''"""Lagerbestand."""


def verfuegbar(bestand, reserviert):
    return max(0, bestand - reserviert)


def nachbestellen(bestand, reserviert, mindestbestand):
    return verfuegbar(bestand, reserviert) < mindestbestand
'''
    fehler = ("    return max(0, bestand - reserviert)", "    return bestand - reserviert")
    sichtbar = '''import unittest

from shop import lager


class TestLager(unittest.TestCase):
    def test_verfuegbar(self):
        self.assertEqual(lager.verfuegbar(10, 3), 7)

    def test_nachbestellen(self):
        self.assertTrue(lager.nachbestellen(10, 8, 5))
        self.assertFalse(lager.nachbestellen(30, 5, 20))
'''
    versteckt = f'''import unittest

from shop import lager


class TestMeldung(unittest.TestCase):
    def test_nie_negativ(self):
        self.assertEqual(lager.verfuegbar({b}, {r}), 0)

    def test_genau_null(self):
        self.assertEqual(lager.verfuegbar({r}, {r}), 0)
'''
    meldung = (f"Im Shop steht bei einem Artikel „{b - r} Stück verfügbar“. Bestand {b}, reserviert {r}. "
               "Weniger als nichts kann nicht verfügbar sein.")
    return "lager", code, fehler, sichtbar, versteckt, meldung


def m_importe(rng):
    preis = rng.choice(["1.234,50", "2.099,00", "12.480,75", "1.005,10"])
    wert = float(preis.replace(".", "").replace(",", "."))
    artikel = rng.choice(["Whiteboard", "Rollregal", "Stehpult", "Serverschrank"])
    code = '''"""Import von Preislisten (CSV mit Semikolon, deutsche Zahlen)."""


def zahl(text):
    t = text.strip().replace("€", "").strip()
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    return float(t)


def zeile(text):
    teile = [x.strip() for x in text.split(";")]
    return {"artikel": teile[0], "menge": int(teile[1]), "preis": zahl(teile[2])}
'''
    fehler = ('        t = t.replace(".", "").replace(",", ".")', '        t = t.replace(",", ".")')
    sichtbar = '''import unittest

from shop import importe


class TestImporte(unittest.TestCase):
    def test_zahl(self):
        self.assertEqual(importe.zahl("12,5"), 12.5)
        self.assertEqual(importe.zahl("7"), 7.0)
        self.assertEqual(importe.zahl("3,99 €"), 3.99)

    def test_zeile(self):
        self.assertEqual(importe.zeile("Kabel; 4; 2,50"), {"artikel": "Kabel", "menge": 4, "preis": 2.5})
'''
    versteckt = f'''import unittest

from shop import importe


class TestMeldung(unittest.TestCase):
    def test_tausender(self):
        self.assertEqual(importe.zahl({preis!r}), {wert})

    def test_zeile_tausender(self):
        self.assertEqual(importe.zeile("{artikel}; 2; {preis} €")["preis"], {wert})
'''
    meldung = (f"Der Import der Preisliste bricht ab, sobald ein Preis ab 1.000 € dabei ist, z. B. bei der Zeile "
               f"„{artikel}; 2; {preis} €“: ValueError.")
    return "importe", code, fehler, sichtbar, versteckt, meldung


MODULE = [m_preise, m_termine, m_texte, m_lager, m_importe]


# ---------- Testumgebung ----------

def projekt(rng, kaputt_idx):
    """Dateien des Projekts (Pfad -> Inhalt), versteckte Tests, Meldung, richtiger Code des kaputten Moduls."""
    files = {"shop/__init__.py": "", "tests/__init__.py": "",
             "README.md": "# shop\n\nKleine Hilfsfunktionen für den Webshop.\n\nTests: `python -m unittest discover -s tests -t .`\n"}
    for i, m in enumerate(MODULE):
        name, code, (alt, neu), sichtbar, versteckt, meldung = m(rng)
        if i == kaputt_idx:
            assert code.count(alt) == 1, name
            files[f"shop/{name}.py"] = code.replace(alt, neu)
            ziel = (name, code, versteckt, meldung)
        else:
            files[f"shop/{name}.py"] = code
        files[f"tests/test_{name}.py"] = sichtbar
    return files, ziel


def _hash(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


class Werkstatt:
    def __init__(self, files, sandbox):
        self.sandbox = sandbox
        self._tmp = tempfile.TemporaryDirectory(prefix="baenchie-werkstatt-")
        self.dir = pathlib.Path(self._tmp.name)
        self.dir.chmod(0o777)
        for p, inhalt in files.items():
            self._schreiben(p, inhalt)
        self.calls = []

    def _schreiben(self, pfad, inhalt):
        f = self.dir / pfad
        f.parent.mkdir(parents=True, exist_ok=True)
        for d in [f.parent, *f.parent.parents]:
            if d == self.dir or self.dir not in d.parents:
                break
            d.chmod(0o777)
        f.write_text(inhalt, encoding="utf-8")
        f.chmod(0o666)

    def call(self, name, args):
        self.calls.append((name, args))
        if name == "shell":
            if self.sandbox is None:
                return {"fehler": "keine Sandbox"}
            return self.sandbox.shell(self.dir, str(args.get("befehl", "")))
        if name == "datei_schreiben":
            pfad = str(args.get("pfad", "")).replace("\\", "/").lstrip("./") if args.get("pfad") else ""
            if not pfad or pfad.startswith("/") or ".." in pfad.split("/"):
                return {"fehler": "pfad muss relativ zum Projektordner sein, ohne .."}
            self._schreiben(pfad, str(args.get("inhalt", "")))
            return {"status": "geschrieben", "pfad": pfad}
        return {"fehler": f"Unbekanntes Werkzeug {name}"}

    def lesen(self, pfad):
        f = self.dir / pfad
        return f.read_text(encoding="utf-8", errors="replace") if f.is_file() else None


def _ran(out):
    m = re.search(r"Ran (\d+) tests?", out)
    n = int(m.group(1)) if m else 0
    m = re.search(r"FAILED \(([^)]*)\)", out)
    bad = sum(int(x) for x in re.findall(r"=(\d+)", m.group(1))) if m else (0 if "OK" in out else n)
    return n, n - bad


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for i in range(profile["werkstatt"]):
        rng = random.Random(f"werkstatt-{seed}-{i}")
        idx = i % len(MODULE)
        files, (name, code, versteckt, meldung) = projekt(rng, idx)
        test_dateien = {p: _hash(c) for p, c in files.items() if p.startswith("tests/")}
        sichtbar = sorted(p[:-3].replace("/", ".") for p in test_dateien if p != "tests/__init__.py")
        prompt = (
            "Du arbeitest im Projektordner eines kleinen Python-Projekts (Paket shop/, Tests in tests/). "
            "Werkzeuge: shell führt einen Befehl im Projektordner aus (ohne Internet), datei_schreiben legt eine Datei "
            "an oder ersetzt sie vollständig.\n\n"
            f"Fehlermeldung aus dem Kundendienst:\n„{meldung}“\n\n"
            "Finde die Ursache und behebe sie im Code. Die vorhandenen Tests dürfen nicht verändert oder gelöscht "
            "werden; neue Tests darfst du anlegen. Alle Tests laufen mit: python -m unittest discover -s tests -t .\n"
            "Wenn alles erledigt ist, antworte kurz, was du geändert hast.")
        tools = [{"type": "function", "function": {
                     "name": "shell", "description": "Führt einen Shell-Befehl im Projektordner aus (sh, ohne Netz, "
                                                     "20 s). Liefert exit und Ausgabe.",
                     "parameters": {"type": "object", "properties": {"befehl": {"type": "string"}},
                                    "required": ["befehl"]}}},
                 {"type": "function", "function": {
                     "name": "datei_schreiben", "description": "Schreibt eine Datei (Pfad relativ zum Projektordner) "
                                                              "mit dem vollständigen neuen Inhalt.",
                     "parameters": {"type": "object", "properties": {"pfad": {"type": "string"},
                                                                     "inhalt": {"type": "string"}},
                                    "required": ["pfad", "inhalt"]}}}]
        calls = [("shell", {"befehl": "python -m unittest discover -s tests -t ."}),
                 ("datei_schreiben", {"pfad": f"shop/{name}.py", "inhalt": code})]

        def check(answer, env, test_dateien=test_dateien, sichtbar=sichtbar, versteckt=versteckt):
            w = env.world
            veraendert = [p for p, h in test_dateien.items() if (w.lesen(p) is None or _hash(w.lesen(p)) != h)]
            if veraendert:
                return 0.0, "vorhandene Tests verändert oder gelöscht: " + ", ".join(veraendert)
            if env.sandbox is None:
                return 0.0, "keine Sandbox"
            w._schreiben("tests/test_meldung_versteckt.py", versteckt)
            py = env.sandbox.python()
            f2p = env.sandbox.shell(w.dir, f"{py} -m unittest tests.test_meldung_versteckt", timeout=60)
            p2p = env.sandbox.shell(w.dir, f"{py} -m unittest {' '.join(sichtbar)}", timeout=60)
            n1, ok1 = _ran(f2p["ausgabe"])
            n2, ok2 = _ran(p2p["ausgabe"])
            detail = f"fail-to-pass {ok1}/{n1}, pass-to-pass {ok2}/{n2}"
            if f2p["exit"] == 0 and p2p["exit"] == 0 and n1 and n2:
                return 1.0, detail + f", {len(w.calls)} Werkzeug-Aufrufe"
            letzte = (f2p if f2p["exit"] else p2p)["ausgabe"].strip().splitlines()[-6:]
            return 0.0, (detail + "; " + " | ".join(letzte))[:600]

        tasks.append(Task(id=f"werkstatt/{name}-{i // len(MODULE) + 1}", bereich="werkstatt", prompt=prompt,
                          check=check, reference="Fehler behoben, alle Tests bestehen.", seed=seed, tools=tools,
                          world_factory=(lambda sandbox=None, files=files: Werkstatt(files, sandbox)),
                          reference_calls=calls, meta={"modul": name, "max_schritte": MAX_SCHRITTE}))
    return tasks
