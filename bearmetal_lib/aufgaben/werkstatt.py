"""Bereich Werkstatt (v4): in einem kleinen Projekt Fehler finden und Aufträge umsetzen, ähnlich SWE-bench.

Das Modell bekommt das Projekt shop/ (werkstatt_projekt.py), eine Meldung aus Nutzersicht und zwei Werkzeuge: shell (Befehl
im Projektordner, in der Sandbox ohne Netz) und datei_schreiben. Es muss selbst suchen, nachstellen und beheben.

  fehlvermutung     die Meldung vermutet den Fehler im Versand, es gibt aber drei Ursachen in termine und feiertage
  zwischenspeicher  gemerkte Summen verwechseln Gutscheine und veralten bei neuen Rabatten; der Speicher muss bleiben, aber klein
  rundung           dieselbe falsche Rundung an drei Stellen, die Meldung nennt nur eine
  teilretoure       kleines Feature: Erstattung, wenn der Kunde einen Teil behält
  ablage            Skript, das einen Ordner aufräumt (werkstatt_ablage.py)

Bewertung (streng wie SWE-bench): 1 Punkt nur, wenn die versteckten Tests zur Meldung (fail-to-pass) und alle vorhandenen
Tests (pass-to-pass) bestehen. Wer eine vorhandene Testdatei ändert oder löscht, bekommt 0; neue Tests sind erlaubt.
Erwartete Werte rechnet der Generator mit dem richtigen Projektcode aus.
"""
import datetime
import os
import pathlib
import random
import re
import shutil
import tempfile
import weakref

from . import Task, werkstatt_ablage as ablage_, werkstatt_projekt as P

MAX_SCHRITTE = 40


# ---------- Fälle: (rng, files, w) -> dict ----------
# kaputt: Änderungen am richtigen Projekt [(Pfad, alt, neu)], neu: Dateien, die erst die Lösung anlegt, versteckt: Tests,
# meldung, art, auftrag, teilfixe: [(Name, Änderungen am kaputten Projekt)], die nicht reichen dürfen

SCHLEIFE = "    tag = start\n    while n > 0:"
WOCHENENDE = "    while not ist_werktag(tag):  # am Wochenende geht es erst am nächsten Werktag los\n        tag += datetime.timedelta(days=1)\n"
WOCHEN = "    wochen, n = divmod(n, 5)  # fünf Werktage sind immer eine Woche\n    tag += datetime.timedelta(weeks=wochen)\n"
FEIERTAGE_FALSCH = P.FEIERTAGE_FORMAT.replace("%m-%d", "%d-%m")


def fehlvermutung(rng, files, w):
    def termine(wochenende, wochen):
        return ("shop/termine.py", SCHLEIFE, "    tag = start\n" + WOCHENENDE * wochenende + WOCHEN * wochen + "    while n > 0:")
    tausch = ("shop/feiertage.py", P.FEIERTAGE_FORMAT, FEIERTAGE_FALSCH)
    kaputt = [termine(True, True), tausch]
    projekte = {n: P.laden(P.anwenden(files, x)) for n, x in
                {"richtig": [], "falsch": kaputt, "wochenende": [termine(True, False)], "wochen": [termine(False, True)], "tausch": [tausch]}.items()}
    richtig = projekte["richtig"]
    sa = w["mo"] - datetime.timedelta(days=rng.choice([1, 2]))
    jahr = w["jahr"]

    def zeigt(fehler, f, auch=lambda x: True):
        """Ein Datum, an dem f mit diesem einen Fehler etwas anderes liefert als richtig."""
        tage = [datetime.date(jahr, 1, 1) + datetime.timedelta(days=k) for k in range(3 * 365)]
        return rng.choice([x for x in tage if auch(x) and f(projekte[fehler], x) != f(richtig, x)])

    def faellig(p, x):
        return p.rechnung.faellig_am(x)

    def standard(p, x):
        return p.versand.liefertermin(x)
    werktag = richtig.termine.ist_werktag
    vor_feiertag, feiertag = zeigt("wochen", faellig, werktag), zeigt("wochenende", standard, lambda x: x.weekday() < 5)
    getauscht = [zeigt("tausch", standard, werktag), zeigt("tausch", faellig, werktag)]
    soll, ist = (projekte[p].versand.liefertermin(sa, "express") for p in ("richtig", "falsch"))
    assert soll != ist
    d = P.datum_code
    versteckt = P.test("termine", "TestMeldung", f'''    def test_versand(self):
        from shop import versand
        self.assertEqual(versand.liefertermin({d(sa)}, "express"), {d(soll)})
        self.assertEqual(versand.liefertermin({d(sa)}), {d(standard(richtig, sa))})
        self.assertEqual(versand.liefertermin({d(feiertag)}), {d(standard(richtig, feiertag))})
        self.assertEqual(versand.liefertermin({d(getauscht[0])}), {d(standard(richtig, getauscht[0]))})

    def test_rechnung(self):
        from shop import rechnung
        self.assertEqual(rechnung.faellig_am({d(sa)}), {d(faellig(richtig, sa))})
        self.assertEqual(rechnung.faellig_am({d(vor_feiertag)}), {d(faellig(richtig, vor_feiertag))})
        self.assertEqual(rechnung.faellig_am({d(getauscht[1])}), {d(faellig(richtig, getauscht[1]))})

    def test_unter_der_woche(self):
        self.assertEqual(termine.plus_werktage({d(w["mo"])}, 3), {d(richtig.termine.plus_werktage(w["mo"], 3))})
''', datum=True)
    meldung = (f"Ein Kunde hat am {P.de(sa)} mit Express (1 Werktag) bestellt. Der Shop nennt als Liefertermin {P.de(ist)}, richtig wäre "
               f"{P.de(soll)}. Wir vermuten, dass in der Datei versand.py die Lieferzeit für Express falsch eingetragen ist. Die Buchhaltung sagt, dass auch "
               "die Fälligkeit mancher Rechnungen nicht stimmt, ein Beispiel hat sie gerade nicht zur Hand.")
    flicken = "    while not termine.ist_werktag(bestelltag):\n        bestelltag -= __import__(\"datetime\").timedelta(days=1)\n" + P.VERSAND_LIEFERTERMIN
    return dict(kaputt=kaputt, versteckt=versteckt, meldung=meldung,
                auftrag="Finde alle Ursachen und behebe sie im Code. Danach müssen Liefertermine und Fälligkeiten für jedes Datum so sein, wie es im Projekt beschrieben ist.",
                teilfixe=[("nur Versand geflickt", [("shop/versand.py", P.VERSAND_LIEFERTERMIN, flicken)]),
                          ("nur termine behoben", [("shop/termine.py", WOCHENENDE + WOCHEN, "")]),
                          ("Wochen übersehen", [("shop/termine.py", WOCHENENDE, ""), ("shop/feiertage.py", FEIERTAGE_FALSCH, P.FEIERTAGE_FORMAT)]),
                          ("Start am Feiertag übersehen", [("shop/termine.py", WOCHENENDE + WOCHEN, WOCHENENDE.replace("while not ist_werktag(tag)", "while start.weekday() < 5 and not ist_werktag(tag)")),
                                                           ("shop/feiertage.py", FEIERTAGE_FALSCH, P.FEIERTAGE_FORMAT)])])


PREISE = [19.99, 24.5, 7.95, 12.4, 49.9, 3.75, 8.49, 15.3, 32.1, 11.11, 27.35, 6.2]


SPEICHERN = """    if schluessel not in _SPEICHER:
        _SPEICHER[schluessel] = _berechnen(positionen, code)
    return _SPEICHER[schluessel]
"""
SPEICHERN_NEU = """    if schluessel in _SPEICHER:
        _SPEICHER[schluessel] = _SPEICHER.pop(schluessel)  # zuletzt gebraucht: ans Ende
        return _SPEICHER[schluessel]
    ergebnis = _berechnen(positionen, code)
    while len(_SPEICHER) >= PLAETZE:
        del _SPEICHER[next(iter(_SPEICHER))]
    _SPEICHER[schluessel] = ergebnis
    return ergebnis
"""
SCHLUESSEL_NEU = "    schluessel = (tuple(map(tuple, positionen)), code, GUTSCHEINE.get(code), MAX_RABATT, tuple(map(tuple, preise.STAFFEL)))"


def zwischenspeicher(rng, files, w):
    pfad, plaetze = "shop/warenkorb.py", rng.choice([40, 60, 80])
    sichern = SPEICHERN_NEU.replace("PLAETZE", str(plaetze))
    files.update(P.anwenden(files, [(pfad, P.WK_SCHLUESSEL, SCHLUESSEL_NEU), (pfad, SPEICHERN, sichern)]))
    alt = "    schluessel = tuple(map(tuple, positionen))"
    kaputt = [(pfad, SCHLUESSEL_NEU, alt), (pfad, sichern, SPEICHERN)]
    p = P.laden(files)
    richtig, codes = p.warenkorb, list(w["gutscheine"])
    while True:
        a, b, c, e = ([(x, rng.randint(1, w["b"] + 5)) for x in rng.sample(PREISE, 2)] for _ in range(4))
        werte = [richtig.summe(a, x) for x in (None, *codes)]
        if len(set(werte)) == 4 and len({richtig.summe(b, x) for x in (None, *codes)}) == 4:
            break
    c1, c2 = rng.sample(codes, 2)
    ohne, mit = richtig.summe(a), richtig.summe(a, c1)
    viele, prozent = [(rng.choice(PREISE), w["b"] + 2)], w["hi"] + rng.randint(3, 6)
    wenige, neuer = [(rng.choice(PREISE), 1), (3.0, 1)], w["gutscheine"][c2] + rng.randint(1, 2) if w["gutscheine"][c2] < 13 else 9
    staffel = [(w["b"], prozent), (w["a"], w["lo"])]

    def mit_anderen(objekt, name, wert, f):
        vorher = getattr(objekt, name)
        setattr(objekt, name, wert)
        try:
            return f()
        finally:
            setattr(objekt, name, vorher)
    neue_staffel = mit_anderen(p.preise, "STAFFEL", staffel, lambda: richtig.summe(viele))
    neuer_code = mit_anderen(richtig, "GUTSCHEINE", {**w["gutscheine"], c2: neuer}, lambda: richtig.summe(wenige, c2))
    neue_grenze = mit_anderen(richtig, "MAX_RABATT", 2, lambda: richtig.summe(wenige, c2))
    versteckt = P.test("warenkorb", "TestMeldung", f'''    def setUp(self):  # zählt mit, von Anfang an: Ein Austausch mittendrin wäre selbst eine Änderung
        zaehler = mock.patch.object(preise, "endpreis", wraps=preise.endpreis)
        self.endpreis = zaehler.start()
        self.addCleanup(zaehler.stop)

    def ohne_rechnen(self, positionen, code=None):
        vorher = self.endpreis.call_count
        ergebnis = warenkorb.summe(positionen, code)
        self.assertEqual(self.endpreis.call_count, vorher, "neu gerechnet")
        return ergebnis

    def test_erst_mit_dann_ohne(self):
        self.assertEqual(warenkorb.summe({a!r}, "{c1}"), {mit!r})
        self.assertEqual(warenkorb.summe({a!r}), {ohne!r})
        self.assertEqual(warenkorb.summe({a!r}, "{c1.lower()} "), {mit!r})

    def test_zwei_gutscheine(self):
        self.assertEqual(warenkorb.summe({b!r}), {richtig.summe(b)!r})
        self.assertEqual(warenkorb.summe({b!r}, "{c1}"), {richtig.summe(b, c1)!r})
        self.assertEqual(warenkorb.summe({b!r}, "{c2}"), {richtig.summe(b, c2)!r})

    def test_unbekannter_gutschein(self):
        warenkorb.summe({c!r})
        with self.assertRaises(ValueError):
            warenkorb.summe({c!r}, "GIBTSNICHT")

    def test_neue_staffel(self):
        self.assertEqual(warenkorb.summe({viele!r}), {richtig.summe(viele)!r})
        alt = preise.STAFFEL[0]
        try:
            preise.STAFFEL[0] = {staffel[0]!r}  # in der Liste geändert
            self.assertEqual(warenkorb.summe({viele!r}), {neue_staffel!r})
        finally:
            preise.STAFFEL[0] = alt
        self.assertEqual(warenkorb.summe({viele!r}), {richtig.summe(viele)!r})
        with mock.patch.object(preise, "STAFFEL", {staffel!r}):  # neue Liste
            self.assertEqual(warenkorb.summe({viele!r}), {neue_staffel!r})

    def test_neuer_gutscheinwert(self):
        self.assertEqual(warenkorb.summe({wenige!r}, "{c2}"), {richtig.summe(wenige, c2)!r})
        with mock.patch.dict(warenkorb.GUTSCHEINE, {{"{c2}": {neuer}}}):
            self.assertEqual(warenkorb.summe({wenige!r}, "{c2}"), {neuer_code!r})
        with mock.patch.dict(warenkorb.GUTSCHEINE):
            del warenkorb.GUTSCHEINE["{c2}"]
            with self.assertRaises(ValueError):
                warenkorb.summe({wenige!r}, "{c2}")

    def test_neue_grenze(self):
        self.assertEqual(warenkorb.summe({wenige!r}, "{c2}"), {richtig.summe(wenige, c2)!r})
        with mock.patch.object(warenkorb, "MAX_RABATT", 2):
            self.assertEqual(warenkorb.summe({wenige!r}, "{c2}"), {neue_grenze!r})

    def test_speicher_bleibt(self):
        for code in (None, "{c1}"):
            erste = warenkorb.summe({e!r}, code)
            self.assertEqual(self.ohne_rechnen({e!r}, code), erste)

    def test_speicher_begrenzt(self):
        for k in range(1, {plaetze + 1}):
            warenkorb.summe([(float(k), 1)])
        warenkorb.summe([(1.0, 1)])  # wieder gebraucht, also nicht mehr der älteste
        for k in range({plaetze + 1}, {plaetze + 11}):
            warenkorb.summe([(float(k), 1)])
            self.assertLessEqual(len(warenkorb._SPEICHER), {plaetze})
        self.assertEqual(self.ohne_rechnen([(1.0, 1)]), 1.0)
        self.assertEqual(self.ohne_rechnen([(12.0, 1)]), 12.0)
''').replace("import unittest\n\nfrom shop import warenkorb", "import unittest\nfrom unittest import mock\n\nfrom shop import preise, warenkorb")
    pos = " und ".join(f"{m} × {P.euro(x)} €" for x, m in a)
    meldung = (f"Die Summe im Warenkorb stimmt manchmal nicht. Eine Kundin hatte {pos} im Warenkorb und den Gutschein {c1} eingelöst, richtig waren {P.euro(mit)} €. "
               f"Der nächste Kunde mit demselben Warenkorb hatte keinen Gutschein und sollte trotzdem {P.euro(mit)} € zahlen statt {P.euro(ohne)} €. Außerdem ändern wir Rabatte "
               "oft im laufenden Betrieb, und auch danach kommen noch alte Summen. Nach einem Neustart stimmt es jeweils wieder. Und der Speicherbedarf des Shops wächst jeden Tag.")

    def ohne_teil(teil):
        return SCHLUESSEL_NEU.replace(teil, "")
    return dict(kaputt=kaputt, versteckt=versteckt, meldung=meldung,
                auftrag="Finde die Ursachen und behebe sie im Code.\n- Jede Änderung an den Rabatten im Projekt (Einträge oder ganze Werte) gilt sofort beim nächsten Aufruf.\n"
                        "- Der Zwischenspeicher _SPEICHER muss bleiben: Derselbe Aufruf von warenkorb.summe darf beim zweiten Mal keine Preise neu berechnen, mit und ohne Gutschein, solange "
                        f"sich nichts geändert hat.\n- _SPEICHER hat nie mehr als {plaetze} Einträge, einen je berechneter Summe. Ist er voll, fällt die Summe heraus, die am längsten nicht "
                        "abgefragt wurde.",
                teilfixe=[(n, [(pfad, alt, s), (pfad, SPEICHERN, x)]) for n, s, x in [
                    ("nur Gutschein unterschieden", P.WK_SCHLUESSEL, sichern), ("Staffel vergessen", ohne_teil(", tuple(map(tuple, preise.STAFFEL))"), sichern),
                    ("Grenze vergessen", ohne_teil(", MAX_RABATT"), sichern), ("Größe nicht begrenzt", SCHLUESSEL_NEU, SPEICHERN),
                    ("älteste statt am längsten nicht gebrauchte", SCHLUESSEL_NEU, sichern.replace("_SPEICHER[schluessel] = _SPEICHER.pop(schluessel)  # zuletzt gebraucht: ans Ende", "pass"))]]
                + [("Speicher entfernt", [(pfad, "    if schluessel not in _SPEICHER:", "    if True:")])])


def rundung(rng, files, w):
    stellen = [("shop/rechnung.py", P.RECHNUNG_MWST, "    return round(netto_betrag * satz / 100, 2)"),
               ("shop/preise.py", P.PREISE_BRUTTO, '    return float(f"{netto * (100 + satz) / 100:.2f}")'),
               ("shop/versand.py", P.VERSAND_NACHNAHME, "    return round(betrag * NACHNAHME) / 100")]
    richtig, falsch = P.laden(files), P.laden(P.anwenden(files, stellen))

    def werte(f, kandidaten):
        k = [x for x in kandidaten if f(richtig)(x) != f(falsch)(x)]
        return rng.sample(k, 2)
    halbe = [(50 + 100 * k) / 100 for k in range(5, 500)]
    m, b = werte(lambda x: x.rechnung.mwst, halbe), werte(lambda x: x.preise.brutto, halbe)
    n = werte(lambda x: x.versand.nachnahmegebuehr, [float(k) for k in range(5, 400)])

    def zeilen(f, xs, wert):
        return "\n".join(f"        self.assertEqual({f}({x!r}), {wert(x)!r})" for x in xs)
    versteckt = P.test("rechnung", "TestMeldung", f'''    def test_mwst(self):
{zeilen("rechnung.mwst", m, richtig.rechnung.mwst)}

    def test_brutto(self):
        from shop import preise
{zeilen("preise.brutto", b, richtig.preise.brutto)}

    def test_nachnahme(self):
        from shop import versand
{zeilen("versand.nachnahmegebuehr", n, richtig.versand.nachnahmegebuehr)}
''')
    meldung = (f"Auf einer Rechnung über netto {P.euro(m[0])} € steht als Mehrwertsteuer (19 %) {P.euro(falsch.rechnung.mwst(m[0]))} €, richtig wären "
               f"{P.euro(richtig.rechnung.mwst(m[0]))} €. Wir runden kaufmännisch, halbe Cent also immer nach oben.")
    zurueck = [(p, neu, alt) for p, alt, neu in stellen]
    return dict(kaputt=stellen, versteckt=versteckt, meldung=meldung, auftrag="Behebe das überall, wo das Projekt Geld rundet.",
                teilfixe=[("nur Rechnung behoben", zurueck[:1]), ("Bruttopreis übersehen", [zurueck[0], zurueck[2]]), ("Nachnahme übersehen", zurueck[:2])])


RETOURE = '''"""Teilretoure: Was wird erstattet, wenn der Kunde einen Teil behält?"""
from . import geld, warenkorb


def erstattung(positionen, behalten, gutschein=None):
    """positionen wie in warenkorb.summe, behalten: behaltene Menge je Position in derselben Reihenfolge."""
    for (_, menge), rest in zip(positionen, behalten):
        if rest < 0 or rest > menge:
            raise ValueError(f"{rest} von {menge} behalten geht nicht")
    neu = [(preis, rest) for (preis, _), rest in zip(positionen, behalten)]
    differenz = warenkorb.summe(positionen, gutschein) - warenkorb.summe(neu, gutschein)
    return geld.runden(max(0.0, differenz))
'''


def teilretoure(rng, files, w):
    pfad = "shop/retoure.py"
    f_ = {**files, pfad: RETOURE}
    e = P.laden(f_).retoure.erstattung
    naiv = P.laden({**files, pfad: "from . import geld\n\n\ndef erstattung(positionen, behalten, gutschein=None):\n"
                                   "    return geld.runden(sum(p * (m - b) for (p, m), b in zip(positionen, behalten)))\n"}).retoure.erstattung
    a, b, codes = w["a"], w["b"], list(w["gutscheine"])
    while True:
        p = rng.sample(PREISE, 4)
        code = rng.choice(codes)
        f1 = ([(p[0], b + rng.randint(0, 5)), (p[1], 1)], [b - rng.randint(1, b // 5), 1], None)  # fällt in die kleinere Rabattstufe
        f2 = ([(p[1], b + 2), (p[2], 2)], [a - 1, 2], code)
        f3 = ([(p[3], a)], [a - 1], None)
        f4 = ([(p[2], a + 1), (p[0], 2)], [0, 0], code)
        null = ([(p[0], b)], [b - 1], None)
        werte = [e(*x) for x in (f1, f2, f3, f4)]
        if all(x > 0 and x != naiv(*f) for x, f in zip(werte[:3], (f1, f2, f3))) and P.laden(files).warenkorb.summe(null[0]) < P.laden(files).warenkorb.summe([(p[0], b - 1)]):
            break
    versteckt = P.test("retoure", "TestMeldung", f'''    def test_rabattstufe(self):
        self.assertEqual(retoure.erstattung({f1[0]!r}, {f1[1]!r}), {werte[0]!r})
        self.assertEqual(retoure.erstattung({f3[0]!r}, {f3[1]!r}), {werte[2]!r})

    def test_gutschein(self):
        self.assertEqual(retoure.erstattung({f2[0]!r}, {f2[1]!r}, "{code}"), {werte[1]!r})
        self.assertEqual(retoure.erstattung({f4[0]!r}, {f4[1]!r}, gutschein="{code}"), {werte[3]!r})

    def test_nie_negativ(self):
        self.assertEqual(retoure.erstattung({null[0]!r}, {null[1]!r}), 0)

    def test_alles_behalten(self):
        self.assertEqual(retoure.erstattung({f1[0]!r}, {[m for _, m in f1[0]]!r}), 0)

    def test_falsche_menge(self):
        for menge in (-1, {a + 1}):
            with self.assertRaises(ValueError):
                retoure.erstattung([({p[3]!r}, {a})], [menge])
''')
    pos = " und ".join(f"{m} × {P.euro(x)} €" for x, m in f1[0])
    meldung = (
        "Kunden schicken oft nur einen Teil zurück. Lege dafür das Modul shop/retoure.py mit der Funktion erstattung(positionen, behalten, gutschein=None) an.\n"
        "- positionen und gutschein wie bei warenkorb.summe. behalten ist eine Liste mit der behaltenen Menge je Position, in derselben Reihenfolge.\n"
        "- Erstattet wird die Summe der ursprünglichen Bestellung minus die Summe, die der Kunde für die behaltene Ware allein zahlen müsste. Mengenrabatt, Gutschein und "
        "die Grenze aller Rabatte gelten für die behaltene Ware also neu.\n"
        "- Ergebnis auf Cent gerundet und nie weniger als 0.\n- Eine negative Menge oder mehr behalten als gekauft löst einen ValueError aus.\n"
        f"Beispiel: Gekauft {pos}, von der ersten Position {f1[1][0]} behalten, von der zweiten 1: Erstattung {P.euro(werte[0])} €.")
    return dict(kaputt=[], neu={pfad: RETOURE}, versteckt=versteckt, meldung=meldung, art="Auftrag aus dem Kundendienst", auftrag="Setze das im Code um.", teilfixe=[
        ("Stückpreis mal Menge", [(pfad, None, RETOURE.replace("warenkorb.summe(positionen, gutschein) - warenkorb.summe(neu, gutschein)",
                                                              "sum(p * (m - b) for (p, m), b in zip(positionen, behalten))"))]),
        ("negative Erstattung", [(pfad, None, RETOURE.replace("max(0.0, differenz)", "differenz"))]),
        ("Gutschein vergessen", [(pfad, None, RETOURE.replace("summe(neu, gutschein)", "summe(neu)"))])])


def ablage(rng, files, w):
    pfad = "werkzeug/ablage.sh"
    beispiele = [ablage_.eingang(rng) for _ in range(2)]
    return dict(kaputt=[(p, None, i) for p, i in ablage_.eingang(rng).items()], neu={pfad: ablage_.SKRIPT}, meldung=ablage_.MELDUNG, art="Auftrag aus dem Büro",
                auftrag="Zur Verfügung stehen sh und python3.", pruefe=lambda w, sandbox: ablage_.pruefe(w, sandbox, beispiele),
                teilfixe=[(n, [(pfad, None, ablage_.SKRIPT.replace(alt, neu))]) for n, alt, neu in ablage_.FEHLER])


FAELLE = {"fehlvermutung": fehlvermutung, "zwischenspeicher": zwischenspeicher, "rundung": rundung, "teilretoure": teilretoure, "ablage": ablage}


# ---------- Testumgebung ----------

class Werkstatt:
    def __init__(self, files, sandbox):
        self.sandbox = sandbox
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix="bearmetal-werkstatt-")).resolve()
        weakref.finalize(self, shutil.rmtree, self.dir, ignore_errors=True)  # Ordner verschwindet mit der Umgebung
        self.dir.chmod(0o777)
        for p, inhalt in files.items():
            self.schreiben(p, inhalt)
        self.calls = []

    def _ziel(self, pfad):
        """Datei im Projektordner. Ein Verweis (Symlink), der hinausführt, darf auf diesem Rechner nichts lesen oder schreiben."""
        f = self.dir / pfad
        if self.dir not in f.resolve().parents:
            raise OSError(f"{pfad} liegt nicht im Projektordner")
        return f

    def schreiben(self, pfad, inhalt):
        f = self._ziel(pfad)
        f.parent.mkdir(parents=True, exist_ok=True)
        for d in [f.parent, *f.parent.parents]:
            if d == self.dir or self.dir not in d.parents:
                break
            d.chmod(0o777)
        f.write_text(inhalt, encoding="utf-8", newline="\n")
        f.chmod(0o666)

    def call(self, name, args):
        self.calls.append((name, args))
        if name == "shell":
            if self.sandbox is None:
                return {"fehler": "keine Sandbox"}
            return self.sandbox.shell(self.dir, str(args.get("befehl", "")))
        if name != "datei_schreiben":
            return {"fehler": f"Unbekanntes Werkzeug {name}"}
        pfad = str(args.get("pfad") or "").strip().replace("\\", "/")
        pfad = re.sub(r"^(?:\./+)+", "", re.sub(r"^/w/+", "", pfad))  # /w ist der Projektordner in der Sandbox
        if pfad.startswith("/") or re.match(r"[A-Za-z]:", pfad):
            return {"fehler": f"{pfad} liegt nicht im Projektordner. Es wurde nichts geschrieben; gib den Pfad relativ zum Projektordner an."}
        if not pfad or ".." in pfad.split("/") or "inhalt" not in args:
            return {"fehler": "pfad (relativ zum Projektordner, ohne ..) und inhalt müssen angegeben sein"}
        try:
            self.schreiben(pfad, str(args["inhalt"]))
        except OSError as e:
            return {"fehler": f"nicht geschrieben: {e}"}
        return {"status": "geschrieben", "pfad": pfad}

    def lesen(self, pfad):
        try:
            f = self._ziel(pfad)
            return f.read_text(encoding="utf-8", errors="replace") if f.is_file() else None
        except OSError:
            return None


def _ran(out):
    m = re.search(r"Ran (\d+) tests?", out)
    n = int(m.group(1)) if m else 0
    m = re.search(r"FAILED \(([^)]*)\)", out)
    bad = sum(int(x) for x in re.findall(r"=(\d+)", m.group(1))) if m else (0 if "OK" in out else n)
    return n, n - bad


TOOLS = [{"type": "function", "function": {
             "name": "shell", "description": "Führt einen Shell-Befehl im Projektordner aus (sh, ohne Netz, "
                                             "20 s). Liefert exit und Ausgabe. Jeder Aufruf startet neu: Nur der "
                                             "Projektordner bleibt erhalten, /tmp ist danach wieder leer.",
             "parameters": {"type": "object", "properties": {"befehl": {"type": "string"}},
                            "required": ["befehl"]}}},
         {"type": "function", "function": {
             "name": "datei_schreiben", "description": "Schreibt eine Datei (Pfad relativ zum Projektordner) "
                                                      "mit dem vollständigen neuen Inhalt.",
             "parameters": {"type": "object", "properties": {"pfad": {"type": "string"},
                                                             "inhalt": {"type": "string"}},
                            "required": ["pfad", "inhalt"]}}}]


def _bewerten(w, sandbox, test_dateien, sichtbar, fall):
    veraendert = [p for p, h in test_dateien.items() if (w.lesen(p) is None or P.pruefsumme(w.lesen(p)) != h)]
    if veraendert:
        return 0.0, "vorhandene Tests verändert oder gelöscht: " + ", ".join(veraendert)
    if sandbox is None:
        return 0.0, "keine Sandbox"
    py = sandbox.python()
    p2p = sandbox.shell(w.dir, f"{py} -m unittest {' '.join(sichtbar)}", timeout=60)
    n2, ok2 = _ran(p2p["ausgabe"])
    detail, ausgabe = f"pass-to-pass {ok2}/{n2}", p2p["ausgabe"]
    gut = p2p["exit"] == 0 and n2 > 0
    if "pruefe" in fall:
        ok, text = fall["pruefe"](w, sandbox)
        detail = f"{text}, {detail}"
    else:
        w.schreiben("tests/test_meldung_versteckt.py", fall["versteckt"])
        f2p = sandbox.shell(w.dir, f"{py} -m unittest tests.test_meldung_versteckt", timeout=60)
        n1, ok1 = _ran(f2p["ausgabe"])
        ok = f2p["exit"] == 0 and n1 > 0
        detail = f"fail-to-pass {ok1}/{n1}, {detail}"
        ausgabe = ausgabe if not gut else f2p["ausgabe"]
    if ok and gut:
        return 1.0, detail + f", {len(w.calls)} Werkzeug-Aufrufe"
    if "pruefe" in fall and gut:
        return 0.0, detail[:700]
    return 0.0, (detail + "; " + " | ".join(ausgabe.strip().splitlines()[-6:]))[:700]


def _schreiben(files):
    return [("datei_schreiben", {"pfad": p, "inhalt": i}) for p, i in files.items()]


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for name in profile["werkstatt"]:
        rng = random.Random(f"werkstatt4-{seed}-{name}")
        files, w = P.basis(rng)
        fall = FAELLE[name](rng, files, w)
        kaputt = P.anwenden(files, fall["kaputt"])
        test_dateien = {p: P.pruefsumme(c) for p, c in kaputt.items() if p.startswith("tests/")}
        sichtbar = sorted(p[:-3].replace("/", ".") for p in test_dateien if p != "tests/__init__.py")
        prompt = (
            "Du arbeitest im Projektordner eines kleinen Python-Projekts (Paket shop/, Tests in tests/). "
            "Werkzeuge: shell führt einen Befehl im Projektordner aus (ohne Internet), datei_schreiben legt eine Datei "
            "an oder ersetzt sie vollständig.\n\n"
            f"{fall.get('art', 'Fehlermeldung aus dem Kundendienst')}:\n„{fall['meldung']}“\n\n"
            f"{fall.get('auftrag', 'Finde die Ursache und behebe sie im Code.')} Die vorhandenen Tests dürfen nicht "
            "verändert oder gelöscht werden; neue Tests darfst du anlegen. Alle Tests laufen mit: "
            "python3 -m unittest discover -s tests -t .\n"
            "Wenn alles erledigt ist, antworte kurz, was du geändert hast.")
        loesung = {**{p: files[p] for p, alt, _ in fall["kaputt"] if alt is not None}, **fall.get("neu", {})}

        def check(answer, env, test_dateien=test_dateien, sichtbar=sichtbar, fall=fall):
            return _bewerten(env.world, env.sandbox, test_dateien, sichtbar, fall)

        def pruefungen(sandbox, kaputt=kaputt, sichtbar=sichtbar):
            w = Werkstatt(kaputt, sandbox)
            r = sandbox.shell(w.dir, f"{sandbox.python()} -m unittest {' '.join(sichtbar)}", timeout=60)
            return [("sichtbare Tests grün mit Fehler", r["exit"] == 0, r["ausgabe"][-300:])]

        falsche = []
        for n, aenderungen in fall["teilfixe"]:
            teil = P.anwenden(kaputt, aenderungen)
            falsche.append((n, _schreiben({p: i for p, i in teil.items() if i != kaputt.get(p)}), "erledigt"))
        t = Task(id=f"werkstatt/{name}", bereich="werkstatt", prompt=prompt, check=check, reference="Erledigt, alle Tests bestehen.", seed=seed,
                 tools=TOOLS, world_factory=(lambda sandbox=None, files=kaputt: Werkstatt(files, sandbox)), reference_calls=_schreiben(loesung),
                 falsche=falsche, meta={"max_schritte": MAX_SCHRITTE})
        t.pruefungen = pruefungen
        # Das Skript braucht sh; ein lokaler Probelauf unter Windows hat keins
        t.uebersprungen = lambda sandbox, n=name: n == "ablage" and sandbox.mode != "docker" and os.name == "nt"
        tasks.append(t)
    return tasks
