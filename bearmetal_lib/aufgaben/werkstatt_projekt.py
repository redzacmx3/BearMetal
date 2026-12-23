"""Das Übungsprojekt der Werkstatt: ein kleiner Webshop mit elf Modulen und Tests, Werte aus dem Seed."""
import datetime
import hashlib
import json
import sys
import types

TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MODULE = ["geld", "preise", "feiertage", "termine", "rechnung", "warenkorb", "versand", "lager", "importe", "texte",
          "kunden", "retoure"]  # Reihenfolge = Abhängigkeiten; retoure legt erst die Aufgabe teilretoure an
FEST = {(1, 1), (5, 1), (10, 3), (12, 25), (12, 26)}


def pruefsumme(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def datum_code(x):
    return f"datetime.date({x.year}, {x.month}, {x.day})"


def de(x):
    return f"{TAGE[x.weekday()]}, {x.strftime('%d.%m.%Y')}"


def euro(x):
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
RECHNUNG = f'''"""Rechnungen: Positionen summieren, Mehrwertsteuer ausweisen, Fälligkeit."""
from . import geld, preise, termine

ZAHLUNGSZIEL = 10  # Werktage


def netto(positionen):
    """positionen: Liste von (einzelpreis, menge)."""
    return geld.runden(sum(preise.endpreis(p, m) for p, m in positionen))


def mwst(netto_betrag, satz=19):
{RECHNUNG_MWST}


def summen(positionen, satz=19):
    n = netto(positionen)
    m = mwst(n, satz)
    return {{"netto": n, "mwst": m, "brutto": geld.runden(n + m)}}


def faellig_am(rechnungsdatum):
    return termine.plus_werktage(rechnungsdatum, ZAHLUNGSZIEL)
'''

WK_SCHLUESSEL = "    schluessel = (tuple(map(tuple, positionen)), code)"
WARENKORB = f'''"""Warenkorb: Summe mit Mengenrabatt und Gutschein."""
from . import geld, preise

GUTSCHEINE = GUTSCHEINE_JSON  # Code -> Rabatt in Prozent
MAX_RABATT = 15  # Prozent: alle Rabatte zusammen höchstens so weit unter dem Listenpreis
_SPEICHER = {{}}  # schon berechnete Summen; der Shop fragt dieselben Warenkörbe sehr oft ab


def listenpreis(positionen):
    return geld.runden(sum(p * m for p, m in positionen))


def _berechnen(positionen, code):
    betrag = sum(preise.endpreis(p, m) for p, m in positionen)
    if code is not None:
        if code not in GUTSCHEINE:
            raise ValueError(f"unbekannter Gutschein: {{code}}")
        untergrenze = sum(p * m for p, m in positionen) * (100 - MAX_RABATT) / 100
        betrag = max(betrag * (100 - GUTSCHEINE[code]) / 100, untergrenze)
    return geld.runden(betrag)


def summe(positionen, gutschein=None):
    """positionen: Liste von (einzelpreis, menge). Ergebnis: Betrag nach allen Rabatten, auf Cent gerundet."""
    code = gutschein.strip().upper() if gutschein is not None else None
{WK_SCHLUESSEL}
    if schluessel not in _SPEICHER:
        _SPEICHER[schluessel] = _berechnen(positionen, code)
    return _SPEICHER[schluessel]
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
    """n Werktage nach start. Der Starttag zählt nie mit, Tag 1 ist der erste Werktag danach."""
    tag = start
    while n > 0:
        tag += datetime.timedelta(days=1)
        if ist_werktag(tag):
            n -= 1
    return tag


def iso(tag):
    return tag.isoformat()
'''

VERSAND_LIEFERTERMIN = "    return termine.plus_werktage(bestelltag, LIEFERZEIT[art])"
VERSAND_NACHNAHME = "    return geld.runden(betrag * NACHNAHME / 100)"
VERSAND = f'''"""Versand: Liefertermin, Versandkosten und Nachnahme."""
from . import geld, termine

LIEFERZEIT = {{"standard": 3, "express": 1}}  # Werktage
FREI_AB = 50.0  # Euro Warenwert
KOSTEN = 4.90
NACHNAHME = 2.5  # Prozent vom Betrag


def liefertermin(bestelltag, art="standard"):
{VERSAND_LIEFERTERMIN}


def versandkosten(warenwert):
    return 0.0 if warenwert >= FREI_AB else KOSTEN


def nachnahmegebuehr(betrag):
{VERSAND_NACHNAHME}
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


def test(modul, klasse, body, datum=False):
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
        if all(((mo + datetime.timedelta(days=k)).month, (mo + datetime.timedelta(days=k)).day) not in FEST
               for k in range(-3, 4)):
            break
    fr, so, di, mi = (mo + datetime.timedelta(days=k) for k in (-3, -1, 1, 2))
    n = rng.choice([7, 12, 20])
    gutscheine = {"WILLKOMMEN10": 10, "TREUE5": 5, f"SOMMER{n}": n}
    w = dict(a=a, b=b, lo=lo, hi=hi, jahr=jahr, mo=mo, gutscheine=gutscheine)
    files = {
        "README.md": "# shop\n\nHilfsfunktionen für den Webshop: Preise, Rechnungen, Warenkorb, Versand, Lager, "
                     "Import, Texte, Kunden.\n\nFristen: Der Starttag zählt nie mit. Werktag 1 ist der erste Werktag danach, "
                     "auch wenn der Start auf ein Wochenende oder einen Feiertag fällt.\n\n"
                     "Beträge werden kaufmännisch auf Cent gerundet, halbe Cent nach oben.\n\n"
                     "Tests: `python -m unittest discover -s tests -t .`\n",
        "shop/__init__.py": "", "tests/__init__.py": "",
        "shop/geld.py": GELD,
        "shop/preise.py": PREISE.format(a=a, b=b, lo=lo, hi=hi, grenze=PREISE_GRENZE, brutto=PREISE_BRUTTO),
        "shop/rechnung.py": RECHNUNG,
        "shop/warenkorb.py": WARENKORB.replace("GUTSCHEINE_JSON", json.dumps(gutscheine)),
        "shop/feiertage.py": FEIERTAGE, "shop/termine.py": TERMINE, "shop/versand.py": VERSAND,
        "shop/lager.py": LAGER, "shop/importe.py": IMPORTE, "shop/texte.py": TEXTE, "shop/kunden.py": KUNDEN,
    }
    richtig = laden(files)
    mengenpreis = richtig.warenkorb.summe([(10.0, b + 3)])
    laenge = rng.randint(8, 14)
    files.update({
        "tests/test_geld.py": test("geld", "TestGeld", '''    def test_runden(self):
        self.assertEqual(geld.runden(2.345), 2.35)
        self.assertEqual(geld.runden(10), 10.0)

    def test_euro(self):
        self.assertEqual(geld.euro(1234.5), "1.234,50 €")
'''),
        "tests/test_preise.py": test("preise", "TestPreise", f'''    def test_ohne_rabatt(self):
        self.assertEqual(preise.rabatt_prozent(1), 0)

    def test_staffel_mitte(self):
        self.assertEqual(preise.rabatt_prozent({a + 1}), {lo})
        self.assertEqual(preise.rabatt_prozent({b + 3}), {hi})

    def test_brutto(self):
        self.assertEqual(preise.brutto(100), 119.0)
        self.assertEqual(preise.brutto(10, 7), 10.7)
'''),
        "tests/test_rechnung.py": test("rechnung", "TestRechnung", '''    def test_summen(self):
        self.assertEqual(rechnung.summen([(10.0, 1), (5.0, 2)]), {"netto": 20.0, "mwst": 3.8, "brutto": 23.8})

    def test_mwst_ermaessigt(self):
        self.assertEqual(rechnung.mwst(100.0, 7), 7.0)

    def test_faellig(self):
        self.assertEqual(rechnung.faellig_am(datetime.date(2028, 7, 3)), datetime.date(2028, 7, 17))
''', datum=True),
        "tests/test_warenkorb.py": test("warenkorb", "TestWarenkorb", f'''    def test_ohne_gutschein(self):
        self.assertEqual(warenkorb.summe([(10.0, 2)]), 20.0)

    def test_mengenrabatt(self):
        self.assertEqual(warenkorb.summe([(10.0, {b + 3})]), {mengenpreis!r})

    def test_listenpreis(self):
        self.assertEqual(warenkorb.listenpreis([(2.5, 4), (1.0, 3)]), 13.0)
'''),
        "tests/test_feiertage.py": test("feiertage", "TestFeiertage", f'''    def test_neujahr(self):
        self.assertTrue(feiertage.ist_feiertag(datetime.date({jahr}, 1, 1)))
        self.assertEqual(feiertage.name(datetime.date({jahr}, 1, 1)), "Neujahr")

    def test_normaler_tag(self):
        self.assertFalse(feiertage.ist_feiertag(datetime.date({jahr}, 2, 14)))
''', datum=True),
        "tests/test_termine.py": test("termine", "TestTermine", f'''    def test_unter_der_woche(self):
        self.assertEqual(termine.plus_werktage({datum_code(mo)}, 1), {datum_code(di)})

    def test_sonntag(self):
        self.assertFalse(termine.ist_werktag({datum_code(so)}))

    def test_iso(self):
        self.assertEqual(termine.iso({datum_code(mo)}), "{mo.isoformat()}")
''', datum=True),
        "tests/test_versand.py": test("versand", "TestVersand", f'''    def test_express(self):
        self.assertEqual(versand.liefertermin({datum_code(mo)}, "express"), {datum_code(di)})

    def test_standard_ueber_wochenende(self):
        self.assertEqual(versand.liefertermin({datum_code(fr)}), {datum_code(mi)})

    def test_kosten(self):
        self.assertEqual(versand.versandkosten(49.99), 4.9)
        self.assertEqual(versand.versandkosten(50.0), 0.0)

    def test_nachnahme(self):
        self.assertEqual(versand.nachnahmegebuehr(100.0), 2.5)
''', datum=True),
        "tests/test_lager.py": test("lager", "TestLager", '''    def test_verfuegbar(self):
        self.assertEqual(lager.verfuegbar(10, 3), 7)

    def test_nachbestellen(self):
        self.assertTrue(lager.nachbestellen(10, 8, 5))
        self.assertFalse(lager.nachbestellen(30, 5, 20))
'''),
        "tests/test_importe.py": test("importe", "TestImporte", '''    def test_komma(self):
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
        "tests/test_texte.py": test("texte", "TestTexte", f'''    def test_slug(self):
        self.assertEqual(texte.slug("Neue Kabel 2027"), "neue-kabel-2027")
        self.assertEqual(texte.slug("Größe ändern"), "groesse-aendern")

    def test_kuerzen(self):
        self.assertEqual(texte.kuerzen("kurz", {laenge}), "kurz")
        self.assertEqual(len(texte.kuerzen("Produktbeschreibungstext", {laenge})), {laenge})
'''),
        "tests/test_kunden.py": test("kunden", "TestKunden", '''    def test_plz(self):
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


def laden(files):
    key = pruefsumme(json.dumps({k: v for k, v in files.items() if k.startswith("shop/")}, sort_keys=True))
    if key in _GELADEN:
        return _GELADEN[key]
    pkg = f"_werkstatt_{key[:12]}"
    root = types.ModuleType(pkg)
    root.__path__ = []
    sys.modules[pkg] = root
    module = [m for m in MODULE if f"shop/{m}.py" in files]
    try:
        for name in module:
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


def anwenden(files, aenderungen):
    """Änderungen [(Pfad, alt, neu)] am Projekt; alt None ersetzt die ganze Datei."""
    out = dict(files)
    for pfad, alt, neu in aenderungen:
        if alt is None:  # ganze Datei anlegen oder ersetzen
            out[pfad] = neu
            continue
        assert out[pfad].count(alt) == 1, (pfad, alt)
        out[pfad] = out[pfad].replace(alt, neu)
    return out
