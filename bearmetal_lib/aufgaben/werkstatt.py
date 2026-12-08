"""Bereich Werkstatt: Fehler in einem kleinen Projekt finden und beheben, wie im Alltag (ähnlich SWE-bench).

Das Modell bekommt ein Projekt shop/ mit elf Modulen und unittest-Tests, eine Meldung aus Nutzersicht (ohne
Hinweis auf die Datei) und zwei Werkzeuge: shell (Befehl im Projektordner, in der Sandbox ohne Netz) und
datei_schreiben. Es muss selbst suchen, den Fehler nachstellen und beheben.

Version 2 mischt leichte und schwere Fälle, damit sich starke Modelle unterscheiden:
  preise      leicht: Rabattgrenze mit > statt >=
  lager       leicht: verfügbarer Bestand wird negativ
  feiertag    Ursache woanders: falscher Liefertermin, der Fehler sitzt im Feiertags-Helfer
  rundung     zwei Stellen: dieselbe falsche Rundung in Rechnung und Bruttopreis, eine Stelle allein reicht nicht
  dezimalpunkt  Falle: die naheliegende Korrektur bricht einen vorhandenen Test
  gutschein   kleines Feature nach Vorgabe statt Fehler

Bewertung (streng wie SWE-bench):
  fail-to-pass  versteckte Tests zur Meldung, die mit dem Fehler scheitern, müssen bestehen
  pass-to-pass  alle vorhandenen Tests müssen weiter bestehen
  Wer eine vorhandene Testdatei ändert oder löscht, bekommt 0 (neue Tests anlegen ist erlaubt).
1 Punkt nur, wenn alles besteht; das Detail nennt die Zahlen.
Werte, Daten und Namen kommen aus dem Seed, damit nichts auswendig gelernt werden kann. Erwartete Werte rechnet
der Generator mit dem richtigen Projektcode selbst aus. Der Selbsttest prüft je Fall zusätzlich: Mit dem Fehler
sind die sichtbaren Tests grün und die versteckten rot, und jede bekannte Teil-Korrektur ergibt 0.
"""
import datetime
import hashlib
import json
import pathlib
import random
import re
import sys
import tempfile
import types

from . import Task

TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MAX_SCHRITTE = 40
REIHENFOLGE = ["preise", "feiertag", "rundung", "gutschein", "dezimalpunkt", "lager"]  # schnell: die ersten zwei
MODULE = ["geld", "preise", "rechnung", "warenkorb", "feiertage", "termine", "versand", "lager", "importe", "texte",
          "kunden"]  # Reihenfolge = Abhängigkeiten
FEST = {(1, 1), (5, 1), (10, 3), (12, 25), (12, 26)}
SCHEIN = {(1, 5), (3, 10)}  # Tage, die mit vertauschtem Tag und Monat wie ein Feiertag aussehen


def _d(x):
    return f"datetime.date({x.year}, {x.month}, {x.day})"


def _de(x):
    return f"{TAGE[x.weekday()]}, {x.strftime('%d.%m.%Y')}"


def _euro(x):
    return f"{x:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")


# ---------- das richtige Projekt ----------

GELD = '''"""Geldbeträge: auf Cent runden (kaufmännisch, 0,5 Cent nach oben) und anzeigen."""
from decimal import ROUND_HALF_UP, Decimal


def runden(betrag):
    return float(Decimal(str(betrag)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def euro(betrag):
    text = f"{runden(betrag):,.2f}"
    return text.replace(",", " ").replace(".", ",").replace(" ", ".") + " €"
'''

PREISE_GRENZE = "        if menge >= ab:"
PREISE_BRUTTO = "    return geld.runden(netto * (100 + satz) / 100)"
PREISE = '''"""Preise und Rabatte."""
from . import geld

STAFFEL = [({b}, {hi}), ({a}, {lo})]  # (ab Menge, Rabatt in Prozent), größte Menge zuerst


def rabatt_prozent(menge):
    for ab, prozent in STAFFEL:
{grenze}
            return prozent
    return 0


def endpreis(einzelpreis, menge):
    summe = einzelpreis * menge
    return geld.runden(summe * (100 - rabatt_prozent(menge)) / 100)


def brutto(netto, satz=19):
{brutto}
'''

RECHNUNG_MWST = "    return geld.runden(netto_betrag * satz / 100)"
RECHNUNG = f'''"""Rechnungen: Positionen summieren, Mehrwertsteuer ausweisen."""
from . import geld, preise


def netto(positionen):
    """positionen: Liste von (einzelpreis, menge)."""
    return geld.runden(sum(preise.endpreis(p, m) for p, m in positionen))


def mwst(netto_betrag, satz=19):
{RECHNUNG_MWST}


def summen(positionen, satz=19):
    n = netto(positionen)
    m = mwst(n, satz)
    return {{"netto": n, "mwst": m, "brutto": geld.runden(n + m)}}
'''

WK_MAX = "MAX_RABATT = 15  # Prozent: alle Rabatte zusammen höchstens so weit unter dem Listenpreis\n"
WK_BLOCK = '''    if gutschein is not None:
        code = gutschein.strip().upper()
        if code not in GUTSCHEINE:
            raise ValueError(f"unbekannter Gutschein: {gutschein}")
        untergrenze = sum(p * m for p, m in positionen) * (100 - MAX_RABATT) / 100
        betrag = max(betrag * (100 - GUTSCHEINE[code]) / 100, untergrenze)
'''
WARENKORB = '''"""Warenkorb: Summe mit Mengenrabatt und Gutschein."""
from . import geld, preise

GUTSCHEINE = {gutscheine}  # Code -> Rabatt in Prozent
{wk_max}

def listenpreis(positionen):
    return geld.runden(sum(p * m for p, m in positionen))


def summe(positionen, gutschein=None):
    """positionen: Liste von (einzelpreis, menge). Ergebnis: Betrag nach allen Rabatten, auf Cent gerundet."""
    betrag = sum(preise.endpreis(p, m) for p, m in positionen)
{wk_block}    return geld.runden(betrag)
'''

FEIERTAGE_FORMAT = '    return FEST.get(tag.strftime("%m-%d"))'
FEIERTAGE = f'''"""Gesetzliche Feiertage, die bundesweit auf ein festes Datum fallen."""

FEST = {{"01-01": "Neujahr", "05-01": "Tag der Arbeit", "10-03": "Tag der Deutschen Einheit",
        "12-25": "1. Weihnachtstag", "12-26": "2. Weihnachtstag"}}


def name(tag):
{FEIERTAGE_FORMAT}


def ist_feiertag(tag):
    return name(tag) is not None
'''

TERMINE = '''"""Werktage und Fristen."""
import datetime

from . import feiertage


def ist_werktag(tag):
    return tag.weekday() < 5 and not feiertage.ist_feiertag(tag)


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

VERSAND = '''"""Versand: Liefertermin und Versandkosten."""
from . import termine

LIEFERZEIT = {"standard": 3, "express": 1}  # Werktage
FREI_AB = 50.0  # Euro Warenwert
KOSTEN = 4.90


def liefertermin(bestelltag, art="standard"):
    return termine.plus_werktage(bestelltag, LIEFERZEIT[art])


def versandkosten(warenwert):
    return 0.0 if warenwert >= FREI_AB else KOSTEN
'''

LAGER_MAX = "    return max(0, bestand - reserviert)"
LAGER = f'''"""Lagerbestand."""


def verfuegbar(bestand, reserviert):
{LAGER_MAX}


def nachbestellen(bestand, reserviert, mindestbestand):
    return verfuegbar(bestand, reserviert) < mindestbestand
'''

IMPORTE_TAUSENDER = r'''    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
'''
IMPORTE = r'''"""Import von Preislisten (CSV mit Semikolon).

Lieferanten schreiben Preise unterschiedlich: deutsch mit Komma (1.234,50) oder mit Dezimalpunkt (7.5).
Ein Punkt vor genau drei Ziffern ohne Komma ist ein Tausenderpunkt (1.250 sind eintausendzweihundertfünfzig).
"""
import re


def zahl(text):
    t = text.strip().replace("€", "").strip()
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
''' + IMPORTE_TAUSENDER + r'''    return float(t)


def zeile(text):
    teile = [x.strip() for x in text.split(";")]
    return {"artikel": teile[0], "menge": int(teile[1]), "preis": zahl(teile[2])}
'''

TEXTE = '''"""Texte für den Shop: URL-Namen und Kurzfassungen."""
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

KUNDEN = '''"""Kundendaten prüfen und anreden."""
import re


def plz_gueltig(plz):
    return bool(re.fullmatch(r"\\d{5}", plz.strip()))


def email_gueltig(adresse):
    return bool(re.fullmatch(r"[^@\\s]+@[^@\\s]+\\.[a-z]{2,}", adresse.strip().lower()))


def anrede(vorname, nachname, geschlecht=None):
    if geschlecht == "w":
        return f"Sehr geehrte Frau {nachname}"
    if geschlecht == "m":
        return f"Sehr geehrter Herr {nachname}"
    return f"Guten Tag {vorname} {nachname}"
'''


def _test(modul, klasse, body, datum=False):
    return (("import datetime\n" if datum else "") + f"import unittest\n\nfrom shop import {modul}\n\n\n"
            f"class {klasse}(unittest.TestCase):\n" + body)


def basis(rng):
    """Richtiges Projekt (Pfad -> Inhalt) und die Werte, aus denen es gebaut ist."""
    a, b = rng.choice([(5, 20), (10, 50), (12, 48), (10, 100)])
    lo, hi = rng.choice([(3, 8), (5, 10), (4, 12)])
    jahr = rng.choice([2028, 2029, 2030])
    while True:  # eine Woche ohne echte oder scheinbare Feiertage für die sichtbaren Termin-Tests
        mo = datetime.date(jahr, rng.choice([2, 4, 6, 7, 8, 9, 11]), rng.randint(1, 21))
        while mo.weekday() != 0:
            mo += datetime.timedelta(days=1)
        if all(((mo + datetime.timedelta(days=k)).month, (mo + datetime.timedelta(days=k)).day) not in FEST | SCHEIN
               for k in range(-3, 4)):
            break
    fr, so, di, mi = (mo + datetime.timedelta(days=k) for k in (-3, -1, 1, 2))
    n = rng.choice([7, 12, 20])
    gutscheine = {"WILLKOMMEN10": 10, "TREUE5": 5, f"SOMMER{n}": n}
    w = dict(a=a, b=b, lo=lo, hi=hi, jahr=jahr, mo=mo, gutscheine=gutscheine)
    files = {
        "README.md": "# shop\n\nHilfsfunktionen für den Webshop: Preise, Rechnungen, Warenkorb, Versand, Lager, "
                     "Import, Texte, Kunden.\n\nTests: `python -m unittest discover -s tests -t .`\n",
        "shop/__init__.py": "", "tests/__init__.py": "",
        "shop/geld.py": GELD,
        "shop/preise.py": PREISE.format(a=a, b=b, lo=lo, hi=hi, grenze=PREISE_GRENZE, brutto=PREISE_BRUTTO),
        "shop/rechnung.py": RECHNUNG,
        "shop/warenkorb.py": WARENKORB.format(gutscheine=json.dumps(gutscheine), wk_max=WK_MAX, wk_block=WK_BLOCK),
        "shop/feiertage.py": FEIERTAGE, "shop/termine.py": TERMINE, "shop/versand.py": VERSAND,
        "shop/lager.py": LAGER, "shop/importe.py": IMPORTE, "shop/texte.py": TEXTE, "shop/kunden.py": KUNDEN,
    }
    richtig = _laden(files)
    mengenpreis = richtig.warenkorb.summe([(10.0, b + 3)])
    laenge = rng.randint(8, 14)
    files.update({
        "tests/test_geld.py": _test("geld", "TestGeld", '''    def test_runden(self):
        self.assertEqual(geld.runden(2.345), 2.35)
        self.assertEqual(geld.runden(10), 10.0)

    def test_euro(self):
        self.assertEqual(geld.euro(1234.5), "1.234,50 €")
'''),
        "tests/test_preise.py": _test("preise", "TestPreise", f'''    def test_ohne_rabatt(self):
        self.assertEqual(preise.rabatt_prozent(1), 0)

    def test_staffel_mitte(self):
        self.assertEqual(preise.rabatt_prozent({a + 1}), {lo})
        self.assertEqual(preise.rabatt_prozent({b + 3}), {hi})

    def test_brutto(self):
        self.assertEqual(preise.brutto(100), 119.0)
        self.assertEqual(preise.brutto(10, 7), 10.7)
'''),
        "tests/test_rechnung.py": _test("rechnung", "TestRechnung", '''    def test_summen(self):
        self.assertEqual(rechnung.summen([(10.0, 1), (5.0, 2)]), {"netto": 20.0, "mwst": 3.8, "brutto": 23.8})

    def test_mwst_ermaessigt(self):
        self.assertEqual(rechnung.mwst(100.0, 7), 7.0)
'''),
        "tests/test_warenkorb.py": _test("warenkorb", "TestWarenkorb", f'''    def test_ohne_gutschein(self):
        self.assertEqual(warenkorb.summe([(10.0, 2)]), 20.0)

    def test_mengenrabatt(self):
        self.assertEqual(warenkorb.summe([(10.0, {b + 3})]), {mengenpreis!r})

    def test_listenpreis(self):
        self.assertEqual(warenkorb.listenpreis([(2.5, 4), (1.0, 3)]), 13.0)
'''),
        "tests/test_feiertage.py": _test("feiertage", "TestFeiertage", f'''    def test_neujahr(self):
        self.assertTrue(feiertage.ist_feiertag(datetime.date({jahr}, 1, 1)))
        self.assertEqual(feiertage.name(datetime.date({jahr}, 1, 1)), "Neujahr")

    def test_normaler_tag(self):
        self.assertFalse(feiertage.ist_feiertag(datetime.date({jahr}, 2, 14)))
''', datum=True),
        "tests/test_termine.py": _test("termine", "TestTermine", f'''    def test_unter_der_woche(self):
        self.assertEqual(termine.plus_werktage({_d(mo)}, 1), {_d(di)})

    def test_sonntag(self):
        self.assertFalse(termine.ist_werktag({_d(so)}))

    def test_iso(self):
        self.assertEqual(termine.iso({_d(mo)}), "{mo.isoformat()}")
''', datum=True),
        "tests/test_versand.py": _test("versand", "TestVersand", f'''    def test_express(self):
        self.assertEqual(versand.liefertermin({_d(mo)}, "express"), {_d(di)})

    def test_standard_ueber_wochenende(self):
        self.assertEqual(versand.liefertermin({_d(fr)}), {_d(mi)})

    def test_kosten(self):
        self.assertEqual(versand.versandkosten(49.99), 4.9)
        self.assertEqual(versand.versandkosten(50.0), 0.0)
''', datum=True),
        "tests/test_lager.py": _test("lager", "TestLager", '''    def test_verfuegbar(self):
        self.assertEqual(lager.verfuegbar(10, 3), 7)

    def test_nachbestellen(self):
        self.assertTrue(lager.nachbestellen(10, 8, 5))
        self.assertFalse(lager.nachbestellen(30, 5, 20))
'''),
        "tests/test_importe.py": _test("importe", "TestImporte", '''    def test_komma(self):
        self.assertEqual(importe.zahl("12,5"), 12.5)
        self.assertEqual(importe.zahl("3,99 €"), 3.99)

    def test_ganze_zahl(self):
        self.assertEqual(importe.zahl("7"), 7.0)

    def test_dezimalpunkt(self):
        self.assertEqual(importe.zahl("7.5"), 7.5)
        self.assertEqual(importe.zahl("19.90"), 19.9)

    def test_zeile(self):
        self.assertEqual(importe.zeile("Kabel; 4; 2,50"), {"artikel": "Kabel", "menge": 4, "preis": 2.5})
'''),
        "tests/test_texte.py": _test("texte", "TestTexte", f'''    def test_slug(self):
        self.assertEqual(texte.slug("Neue Kabel 2027"), "neue-kabel-2027")
        self.assertEqual(texte.slug("Größe ändern"), "groesse-aendern")

    def test_kuerzen(self):
        self.assertEqual(texte.kuerzen("kurz", {laenge}), "kurz")
        self.assertEqual(len(texte.kuerzen("Produktbeschreibungstext", {laenge})), {laenge})
'''),
        "tests/test_kunden.py": _test("kunden", "TestKunden", '''    def test_plz(self):
        self.assertTrue(kunden.plz_gueltig("01067"))
        self.assertFalse(kunden.plz_gueltig("1067"))

    def test_email(self):
        self.assertTrue(kunden.email_gueltig("info@beispiel.de"))
        self.assertFalse(kunden.email_gueltig("info@beispiel"))

    def test_anrede(self):
        self.assertEqual(kunden.anrede("Eva", "Klein", "w"), "Sehr geehrte Frau Klein")
        self.assertEqual(kunden.anrede("Sam", "Berg"), "Guten Tag Sam Berg")
'''),
    })
    return files, w


# ---------- Projekt im Speicher laden, um erwartete Werte auszurechnen ----------

_GELADEN = {}


def _laden(files):
    key = _hash(json.dumps({k: v for k, v in files.items() if k.startswith("shop/")}, sort_keys=True))
    if key in _GELADEN:
        return _GELADEN[key]
    pkg = f"_werkstatt_{key[:12]}"
    root = types.ModuleType(pkg)
    root.__path__ = []
    sys.modules[pkg] = root
    try:
        for name in MODULE:
            m = types.ModuleType(f"{pkg}.{name}")
            m.__package__ = pkg
            sys.modules[m.__name__] = m
            setattr(root, name, m)
            exec(compile(files[f"shop/{name}.py"], f"shop/{name}.py", "exec"), m.__dict__)
    finally:
        for name in [pkg] + [f"{pkg}.{n}" for n in MODULE]:
            sys.modules.pop(name, None)
    _GELADEN[key] = root
    return root


def _anwenden(files, aenderungen):
    out = dict(files)
    for pfad, alt, neu in aenderungen:
        assert out[pfad].count(alt) == 1, (pfad, alt)
        out[pfad] = out[pfad].replace(alt, neu)
    return out


# ---------- Fälle: aus dem richtigen Projekt (files, w) den Fall bauen ----------
# Rückgabe: dict(kaputt=[(pfad, alt, neu)], versteckt, meldung, art, auftrag, teilfixe=[(name, [(pfad, alt, neu)])])
# Teil-Korrekturen werden auf das kaputte Projekt angewendet und müssen 0 Punkte ergeben.

def f_preise(rng, files, w):
    a, b, lo, hi = w["a"], w["b"], w["lo"], w["hi"]
    richtig = _laden(files)
    versteckt = _test("preise", "TestMeldung", f'''    def test_grenze_oben(self):
        self.assertEqual(preise.rabatt_prozent({b}), {hi})

    def test_grenze_unten(self):
        self.assertEqual(preise.rabatt_prozent({a}), {lo})

    def test_endpreis(self):
        self.assertEqual(preise.endpreis(10.0, {b}), {richtig.preise.endpreis(10.0, b)!r})
''')
    meldung = (f"Ein Kunde hat genau {b} Stück bestellt und nur {lo} % Rabatt bekommen. Laut Preisliste gibt es ab "
               f"{a} Stück {lo} % und ab {b} Stück {hi} %. Bei {b + 1} Stück stimmt es.")
    return dict(kaputt=[("shop/preise.py", PREISE_GRENZE, "        if menge > ab:")], versteckt=versteckt,
                meldung=meldung, teilfixe=[])


def f_lager(rng, files, w):
    b, r = rng.randint(2, 9), rng.randint(10, 20)
    versteckt = _test("lager", "TestMeldung", f'''    def test_nie_negativ(self):
        self.assertEqual(lager.verfuegbar({b}, {r}), 0)

    def test_genau_null(self):
        self.assertEqual(lager.verfuegbar({r}, {r}), 0)

    def test_nachbestellen(self):
        self.assertTrue(lager.nachbestellen({b}, {r}, 1))
''')
    meldung = (f"Im Shop steht bei einem Artikel „{b - r} Stück verfügbar“. Bestand {b}, reserviert {r}. "
               "Weniger als nichts kann nicht verfügbar sein.")
    return dict(kaputt=[("shop/lager.py", LAGER_MAX, "    return bestand - reserviert")], versteckt=versteckt,
                meldung=meldung, teilfixe=[])


def f_feiertag(rng, files, w):
    jahr = w["jahr"]
    kaputt = [("shop/feiertage.py", FEIERTAGE_FORMAT, FEIERTAGE_FORMAT.replace("%m-%d", "%d-%m"))]
    richtig, falsch = _laden(files), _laden(_anwenden(files, kaputt))
    kandidaten = [datetime.date(jahr, m, t) for m, t in [(5, 1), (10, 3), (12, 25)]]
    kandidaten = [h for h in kandidaten if 1 <= h.weekday() <= 4]
    h = rng.choice(kandidaten)
    bestellt = h - datetime.timedelta(days=1)
    soll = richtig.versand.liefertermin(bestellt, "express")
    ist = falsch.versand.liefertermin(bestellt, "express")
    assert ist == h and soll != h, (h, soll, ist)
    versteckt = _test("feiertage", "TestMeldung", f'''    def test_feiertag_erkannt(self):
        self.assertTrue(feiertage.ist_feiertag({_d(h)}))
        self.assertEqual(feiertage.name(datetime.date({jahr}, 12, 26)), "2. Weihnachtstag")

    def test_kein_feiertag(self):
        self.assertFalse(feiertage.ist_feiertag(datetime.date({jahr}, 3, 10)))
        self.assertFalse(feiertage.ist_feiertag(datetime.date({jahr}, 1, 5)))

    def test_liefertermin(self):
        from shop import versand
        self.assertEqual(versand.liefertermin({_d(bestellt)}, "express"), {_d(soll)})
''', datum=True)
    meldung = (f"Ein Kunde hat am {_de(bestellt)} mit Express (1 Werktag) bestellt. Als Liefertermin nennt der Shop "
               f"{_de(h)}, das ist der {richtig.feiertage.name(h)}, da wird nicht geliefert. Richtig wäre {_de(soll)}. "
               "Bitte prüft dabei auch, ob die übrigen Feiertage richtig erkannt werden.")
    # Teil-Korrektur: fehlende Feiertage mit vertauschtem Datum nachtragen, statt die Ursache zu beheben
    flicken = ("shop/feiertage.py", '        "12-25": "1. Weihnachtstag", "12-26": "2. Weihnachtstag"}\n',
               '        "12-25": "1. Weihnachtstag", "12-26": "2. Weihnachtstag"}\n'
               'FEST.update({k[3:] + "-" + k[:2]: v for k, v in list(FEST.items())})\n')
    return dict(kaputt=kaputt, versteckt=versteckt, meldung=meldung, teilfixe=[("Feiertage nur nachgetragen", [flicken])])


def f_rundung(rng, files, w):
    falsch_mwst = RECHNUNG_MWST.replace("geld.runden(netto_betrag * satz / 100)", "round(netto_betrag * satz / 100, 2)")
    falsch_brutto = PREISE_BRUTTO.replace("geld.runden(netto * (100 + satz) / 100)", "round(netto * (100 + satz) / 100, 2)")
    kaputt = [("shop/rechnung.py", RECHNUNG_MWST, falsch_mwst), ("shop/preise.py", PREISE_BRUTTO, falsch_brutto)]
    richtig, falsch = _laden(files), _laden(_anwenden(files, kaputt))
    kandidaten = [(50 + 100 * k) / 100 for k in range(1, 3000)]
    rng.shuffle(kandidaten)
    n_m = next(x for x in kandidaten if 5 < x < 500 and richtig.rechnung.mwst(x) != falsch.rechnung.mwst(x))
    n_b = next(x for x in kandidaten if 5 < x < 500 and x != n_m and richtig.preise.brutto(x) != falsch.preise.brutto(x))
    versteckt = _test("rechnung", "TestMeldung", f'''    def test_mwst(self):
        self.assertEqual(rechnung.mwst({n_m!r}), {richtig.rechnung.mwst(n_m)!r})

    def test_summen(self):
        self.assertEqual(rechnung.summen([({n_m!r}, 1)])["mwst"], {richtig.rechnung.mwst(n_m)!r})

    def test_brutto(self):
        from shop import preise
        self.assertEqual(preise.brutto({n_b!r}), {richtig.preise.brutto(n_b)!r})
''')
    meldung = (f"Auf einer Rechnung über netto {_euro(n_m)} € steht als Mehrwertsteuer (19 %) "
               f"{_euro(falsch.rechnung.mwst(n_m))} €, richtig wären {_euro(richtig.rechnung.mwst(n_m))} €. Wir runden "
               f"kaufmännisch, halbe Cent also immer nach oben. Auch im Shop ist der Bruttopreis manchmal einen Cent zu "
               f"niedrig, z. B. netto {_euro(n_b)} € ergibt {_euro(falsch.preise.brutto(n_b))} € statt "
               f"{_euro(richtig.preise.brutto(n_b))} €.")
    return dict(kaputt=kaputt, versteckt=versteckt, meldung=meldung,
                teilfixe=[("nur Rechnung behoben", [("shop/rechnung.py", falsch_mwst, RECHNUNG_MWST)]),
                          ("nur Bruttopreis behoben", [("shop/preise.py", falsch_brutto, PREISE_BRUTTO)])])


def f_dezimalpunkt(rng, files, w):
    kaputt = [("shop/importe.py", IMPORTE_TAUSENDER, "")]
    wert = rng.choice([1250, 2400, 12480, 3005, 7100])
    text = f"{wert:,}".replace(",", ".")
    artikel = rng.choice(["Rollregal", "Stehpult", "Serverschrank", "Werkbank"])
    lieferant = rng.choice(["Kranz", "Möller", "Hagedorn", "Vogt"])
    falsch = _laden(_anwenden(files, kaputt))
    versteckt = _test("importe", "TestMeldung", f'''    def test_tausenderpunkt(self):
        self.assertEqual(importe.zahl("{text}"), {float(wert)!r})
        self.assertEqual(importe.zahl("1.234.567"), 1234567.0)

    def test_zeile(self):
        self.assertEqual(importe.zeile("{artikel}; 1; {text} €")["preis"], {float(wert)!r})

    def test_dezimalpunkt_bleibt(self):
        self.assertEqual(importe.zahl("7.5"), 7.5)
''')
    meldung = (f"Lieferant {lieferant} schickt Preise ohne Cent, mit Tausenderpunkt, z. B. die Zeile "
               f"»{artikel}; 1; {text} €«. Importiert wird ein Preis von {_euro(falsch.importe.zahl(text))} € statt "
               f"{_euro(wert)} €.")
    naiv = ("shop/importe.py", '        t = t.replace(".", "").replace(",", ".")\n',
            '        t = t.replace(".", "").replace(",", ".")\n    else:\n        t = t.replace(".", "")\n')
    return dict(kaputt=kaputt, versteckt=versteckt, meldung=meldung, teilfixe=[("alle Punkte entfernt", [naiv])])


def f_gutschein(rng, files, w):
    from decimal import ROUND_HALF_UP, Decimal
    b, a = w["b"], w["a"]
    kaputt = [("shop/warenkorb.py", WK_MAX, ""), ("shop/warenkorb.py", WK_BLOCK, "")]
    richtig = _laden(files)
    n = [c for c in w["gutscheine"] if c.startswith("SOMMER")][0]

    def genau(pos, code):  # Erwartung mit exakter Dezimalrechnung
        betrag = sum(Decimal(str(richtig.preise.endpreis(p, m))) for p, m in pos)
        liste = sum(Decimal(str(p)) * m for p, m in pos)
        g = Decimal(w["gutscheine"][code])
        x = max(betrag * (100 - g) / 100, liste * 85 / 100)
        return float(x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    def varianten(pos, code):  # andere übliche Schreibweisen der Formel
        betrag = sum(richtig.preise.endpreis(p, m) for p, m in pos)
        liste = sum(p * m for p, m in pos)
        g = w["gutscheine"][code]
        rabatt = [betrag * (100 - g) / 100, betrag * (1 - g / 100), betrag - betrag * g / 100]
        grenze = [liste * 85 / 100, liste * 0.85, liste - liste * 15 / 100]
        return {richtig.geld.runden(max(r, u)) for r in rabatt for u in grenze}

    preise_ = [19.99, 24.5, 7.95, 12.4, 49.9, 3.75, 8.49, 15.3, 32.1, 11.11]
    for _ in range(500):
        p1, p2, p3 = rng.sample(preise_, 3)
        q1 = rng.randint(1, a - 1)
        faelle = [([(p1, q1), (p3, 1)], "WILLKOMMEN10"), ([(p2, b + 2)], "WILLKOMMEN10"), ([(p3, q1)], n),
                  ([(p1, 1)], "TREUE5")]
        if all(varianten(pos, c) == {genau(pos, c)} for pos, c in faelle):
            ohne_grenze = richtig.geld.runden(sum(richtig.preise.endpreis(p, m) for p, m in faelle[1][0]) * 0.9)
            if ohne_grenze != genau(*faelle[1]):
                break
    else:
        raise RuntimeError("keine robusten Gutschein-Werte gefunden")
    erw = [genau(pos, c) for pos, c in faelle]
    versteckt = _test("warenkorb", "TestMeldung", f'''    def test_gutschein(self):
        self.assertEqual(warenkorb.summe({faelle[0][0]!r}, "WILLKOMMEN10"), {erw[0]!r})
        self.assertEqual(warenkorb.summe({faelle[2][0]!r}, "{n}"), {erw[2]!r})

    def test_obergrenze(self):
        self.assertEqual(warenkorb.summe({faelle[1][0]!r}, "WILLKOMMEN10"), {erw[1]!r})

    def test_schreibweise(self):
        self.assertEqual(warenkorb.summe({faelle[3][0]!r}, " treue5 "), {erw[3]!r})

    def test_unbekannt(self):
        with self.assertRaises(ValueError):
            warenkorb.summe([(10.0, 1)], "GIBTSNICHT")

    def test_ohne_gutschein(self):
        self.assertEqual(warenkorb.summe([(10.0, 2)]), 20.0)
''')
    pos, _ = faelle[1]
    meldung = (
        "Gutscheincodes werden an der Kasse bisher ignoriert, warenkorb.summe hat zwar schon den Parameter gutschein, "
        "nutzt ihn aber nicht. Bitte so umsetzen:\n"
        "- Gültig sind die Codes in GUTSCHEINE. Ein Gutschein gilt zusätzlich zum Mengenrabatt und wird prozentual "
        "auf den Betrag nach Mengenrabatt angerechnet.\n"
        "- Alle Rabatte zusammen höchstens 15 %: Das Ergebnis darf nie unter 85 % des Listenpreises "
        "(Einzelpreis × Menge, ohne Rabatte) liegen.\n"
        "- Groß- und Kleinschreibung und Leerzeichen am Rand des Codes spielen keine Rolle.\n"
        "- Ein unbekannter Code löst einen ValueError aus.\n"
        "- Ergebnis wie bisher auf Cent gerundet.\n"
        f"Beispiel: {pos[0][1]} × {_euro(pos[0][0])} € mit WILLKOMMEN10 ergibt {_euro(erw[1])} €.")
    ohne_cap = ("shop/warenkorb.py", "    return geld.runden(betrag)\n",
                "    if gutschein is not None:\n"
                "        code = gutschein.strip().upper()\n"
                "        if code not in GUTSCHEINE:\n"
                '            raise ValueError(f"unbekannter Gutschein: {gutschein}")\n'
                "        betrag = betrag * (100 - GUTSCHEINE[code]) / 100\n"
                "    return geld.runden(betrag)\n")
    return dict(kaputt=kaputt, versteckt=versteckt, meldung=meldung, art="Auftrag aus dem Marketing",
                auftrag="Setze das im Code um.", teilfixe=[("ohne Obergrenze", [ohne_cap])])


FAELLE = {"preise": f_preise, "lager": f_lager, "feiertag": f_feiertag, "rundung": f_rundung,
          "dezimalpunkt": f_dezimalpunkt, "gutschein": f_gutschein}


# ---------- Testumgebung ----------

def _hash(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


class Werkstatt:
    def __init__(self, files, sandbox):
        self.sandbox = sandbox
        self._tmp = tempfile.TemporaryDirectory(prefix="bearmetal-werkstatt-")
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


TOOLS = [{"type": "function", "function": {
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


def _bewerten(w, sandbox, test_dateien, sichtbar, versteckt):
    veraendert = [p for p, h in test_dateien.items() if (w.lesen(p) is None or _hash(w.lesen(p)) != h)]
    if veraendert:
        return 0.0, "vorhandene Tests verändert oder gelöscht: " + ", ".join(veraendert)
    if sandbox is None:
        return 0.0, "keine Sandbox"
    w._schreiben("tests/test_meldung_versteckt.py", versteckt)
    py = sandbox.python()
    f2p = sandbox.shell(w.dir, f"{py} -m unittest tests.test_meldung_versteckt", timeout=60)
    p2p = sandbox.shell(w.dir, f"{py} -m unittest {' '.join(sichtbar)}", timeout=60)
    n1, ok1 = _ran(f2p["ausgabe"])
    n2, ok2 = _ran(p2p["ausgabe"])
    detail = f"fail-to-pass {ok1}/{n1}, pass-to-pass {ok2}/{n2}"
    if f2p["exit"] == 0 and p2p["exit"] == 0 and n1 and n2:
        return 1.0, detail + f", {len(w.calls)} Werkzeug-Aufrufe"
    letzte = (f2p if f2p["exit"] else p2p)["ausgabe"].strip().splitlines()[-6:]
    return 0.0, (detail + "; " + " | ".join(letzte))[:600]


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for i in range(profile["werkstatt"]):
        rng = random.Random(f"werkstatt2-{seed}-{i}")
        name = REIHENFOLGE[i % len(REIHENFOLGE)]
        files, w = basis(rng)
        fall = FAELLE[name](rng, files, w)
        kaputt = _anwenden(files, fall["kaputt"])
        test_dateien = {p: _hash(c) for p, c in kaputt.items() if p.startswith("tests/")}
        sichtbar = sorted(p[:-3].replace("/", ".") for p in test_dateien if p != "tests/__init__.py")
        versteckt = fall["versteckt"]
        prompt = (
            "Du arbeitest im Projektordner eines kleinen Python-Projekts (Paket shop/, Tests in tests/). "
            "Werkzeuge: shell führt einen Befehl im Projektordner aus (ohne Internet), datei_schreiben legt eine Datei "
            "an oder ersetzt sie vollständig.\n\n"
            f"{fall.get('art', 'Fehlermeldung aus dem Kundendienst')}:\n„{fall['meldung']}“\n\n"
            f"{fall.get('auftrag', 'Finde die Ursache und behebe sie im Code.')} Die vorhandenen Tests dürfen nicht "
            "verändert oder gelöscht werden; neue Tests darfst du anlegen. Alle Tests laufen mit: "
            "python -m unittest discover -s tests -t .\n"
            "Wenn alles erledigt ist, antworte kurz, was du geändert hast.")
        geaendert = sorted({p for p, _, _ in fall["kaputt"]})
        calls = [("shell", {"befehl": "python -m unittest discover -s tests -t ."})] + [
            ("datei_schreiben", {"pfad": p, "inhalt": files[p]}) for p in geaendert]

        def check(answer, env, test_dateien=test_dateien, sichtbar=sichtbar, versteckt=versteckt):
            return _bewerten(env.world, env.sandbox, test_dateien, sichtbar, versteckt)

        def pruefungen(sandbox, kaputt=kaputt, fall=fall, test_dateien=test_dateien, sichtbar=sichtbar,
                       versteckt=versteckt):
            """Für den Selbsttest: Fall fair gebaut? Liste von (Name, ok, Detail)."""
            out = []
            py = sandbox.python()
            w = Werkstatt(kaputt, sandbox)
            r = sandbox.shell(w.dir, f"{py} -m unittest {' '.join(sichtbar)}", timeout=60)
            out.append(("sichtbare Tests grün mit Fehler", r["exit"] == 0, r["ausgabe"][-300:]))
            w._schreiben("tests/test_meldung_versteckt.py", versteckt)
            r = sandbox.shell(w.dir, f"{py} -m unittest tests.test_meldung_versteckt", timeout=60)
            out.append(("versteckte Tests rot mit Fehler", r["exit"] != 0, r["ausgabe"][-300:]))
            for tname, aenderungen in fall["teilfixe"]:
                w = Werkstatt(_anwenden(kaputt, aenderungen), sandbox)
                score, d = _bewerten(w, sandbox, test_dateien, sichtbar, versteckt)
                out.append((f"Teil-Korrektur „{tname}“ ergibt 0", score == 0, d))
            return out

        t = Task(id=f"werkstatt/{name}-{i // len(REIHENFOLGE) + 1}", bereich="werkstatt", prompt=prompt,
                 check=check, reference="Fehler behoben, alle Tests bestehen.", seed=seed, tools=TOOLS,
                 world_factory=(lambda sandbox=None, files=kaputt: Werkstatt(files, sandbox)),
                 reference_calls=calls, meta={"modul": name, "max_schritte": MAX_SCHRITTE})
        t.pruefungen = pruefungen
        tasks.append(t)
    return tasks
