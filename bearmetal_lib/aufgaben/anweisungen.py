"""Bereich Anweisungen (v2): Bürotexte, bei denen man wirklich lesen muss, was verlangt ist.

  geaendert       Auftrag mit Vorgaben, die zwei spätere Nachrichten ändern, streichen und ergänzen
  zwei_fassungen  Kundenmail und interne Notiz aus denselben Fakten; Internes darf nicht in die Mail
  uebersicht      sortierte Tabelle mit berechneter Spalte, Summenzeile und einem Einleitungssatz
  bedingt         Vorgaben mit Bedingung und genau gezählte Dinge
Punkte: alle Vorgaben erfüllt 1, genau eine verfehlt 0,5, sonst 0. Fehlt ein Pflichtinhalt oder steht Internes in der
Kundenmail, gibt es 0. Was geprüft wird, steht alles im Auftrag.
"""
import datetime
import random
import re

from . import Task

MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember"]
TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
VORNAMEN = ["Anna", "Jonas", "Mara", "Tobias", "Lena", "Felix", "Sophie", "Emil", "Clara", "Paul", "Greta", "Lukas"]
NACHNAMEN = ["Keller", "Wirth", "Lenz", "Brandt", "Vogel", "Hartmann", "Sommer", "Krüger", "Albers", "Petersen"]
ARTIKEL = ["Bürostuhl", "Monitorarm", "Schreibtischlampe", "Whiteboard", "Aktenschrank", "Headset", "Dockingstation"]
SPEDITIONEN = ["Hansetrans", "Nordfracht", "Elbkurier", "Seewind Cargo"]
VORGAENGE = ["Angebot Lagerregale", "Vertrag Reinigung", "Rechnung Druckerei", "Wartung Aufzug", "Miete Messestand",
             "Leasing Transporter", "Lizenz Buchhaltung", "Prüfung Feuerlöscher"]
ZAHLWORT = {3: "drei", 4: "vier", 5: "fünf", 6: "sechs", 7: "sieben"}


def lang(d):
    return f"{d.day}. {MONATE[d.month - 1]} {d.year}"


def kurz(d):
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


def euro(n):
    return f"{n:,}".replace(",", ".") + " €"


def wen(anrede):
    return "Herrn" if anrede == "Herr" else anrede


def _datum(rng):
    return datetime.date(2027, 1, 11) + datetime.timedelta(days=rng.randint(0, 300))


# ---------- Text zerlegen ----------

def _ohne_denken(text):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    m = re.fullmatch(r"```[a-z]*\n(.*?)\n?```", text, re.S)  # ganzer Text in einem Codeblock
    return m.group(1).strip() if m else text


def _zeilen(t):
    return [z.strip() for z in t.strip().splitlines() if z.strip()]


def _absaetze(t):
    return [b.strip() for b in re.split(r"\n\s*\n", t.strip()) if b.strip()]


def _woerter(t):
    return [w for w in t.split() if re.search(r"\w", w)]


def _punkte(t):
    """Aufzählungspunkte: nur Zeilen mit „- “."""
    return [z for z in _zeilen(t) if re.match(r"-\s+\S", z)]


def _andere_liste(t):
    """Aufzählung mit anderen Zeichen oder Nummern. Eine Zeile, die mit „3. März“ beginnt, ist keine."""
    return any(re.match(r"(?:[*•–+]|\d{1,2}[.)])\s+(?!(?:" + "|".join(MONATE) + r")\b)\S", z) for z in _zeilen(t))


def _tabelle(t):
    """Zellen je Zeile, ohne die Trennzeile. Mit Trennzeile gelten auch Zeilen ohne Striche am Rand."""
    zz = _zeilen(t)
    frei = any("-" in z and "|" in z and re.fullmatch(r"[\s|:-]+", z) for z in zz)
    rows = [z for z in zz if z.startswith("|") or frei and "|" in z]
    return [[c.strip().strip("*").strip() for c in r.strip("|").split("|")] for r in rows
            if not re.fullmatch(r"[\s|:-]+", r) or "-" not in r]


def _hat_datum(t, d):
    return bool(re.search(rf"(?<!\d)0?{d.day}\.\s*(?:0?{d.month}\.\s*|{MONATE[d.month - 1]}\s+){d.year}(?!\d)", t))


def _hat_betrag(t, n):
    ziffern = f"{n:,}".replace(",", r"[. ]?")
    return bool(re.search(rf"(?<![\d.,]){ziffern}(?:,(?:00|-))?(?![\d]|[.,]\d)", t))


def _wort(t, w):
    return len(re.findall(rf"(?<![\w-]){re.escape(w)}(?![\w-])", t))


def _max_satz(t):
    return max((len(_woerter(s)) for s in re.split(r"[.!?:]+(?:\s|$)|\n", t)), default=0)


# Jede Aufgabe liefert (Auftrag, pflicht(text) -> [fehlt], vorgaben(text) -> [(Name, ok)], Referenz, Fehler)

def geaendert(rng):
    g, nn = rng.choice(["Frau", "Herr"]), rng.choice(NACHNAMEN)
    vn = rng.choice(["Anna", "Mara", "Lena", "Sophie", "Clara", "Greta"] if g == "Frau" else ["Jonas", "Tobias", "Felix", "Emil", "Paul", "Lukas"])
    absender = rng.choice([v for v in VORNAMEN if v != vn])
    artikel = rng.sample(ARTIKEL, 4)
    daten = dict(zip(artikel, [_datum(rng) for _ in artikel]))
    weg = rng.choice(artikel)
    tel = f"0431 {rng.randint(100000, 999999)}"
    nr = f"B-{rng.randint(10000, 99999)}"
    foermlich = f"Sehr geehrte{'r' if g == 'Herr' else ''} {g} {nn},"
    locker = f"Hallo {vn},"
    fmt1, fmt2 = rng.sample([(kurz, "im Format TT.MM.JJJJ"), (lang, "mit ausgeschriebenem Monat, zum Beispiel 3. März 2027")], 2)
    # Stand: tabelle, Artikel, Anrede, Rufnummer, Datumsformat, Wortgrenze, Schluss
    s1 = {"tabelle": True, "artikel": artikel, "anrede": foermlich, "tel": True, "fmt": fmt1[0], "schluss": f"Mit freundlichen Grüßen\n{absender}"}
    erst = rng.random() < 0.5  # welche Änderung in welcher Nachricht steht, wechselt
    aend = {"anrede": (f"Wir duzen uns inzwischen: Die erste Zeile lautet jetzt genau „{locker}“.", {"anrede": locker}),
            "fmt": (f"Schreib die Daten doch lieber {fmt2[1]}.", {"fmt": fmt2[0]}),
            "tel": ("Die Rufnummer bitte ganz weglassen, sie ändert sich gerade.", {"tel": False}),
            "schluss": (f"Schließe mit zwei Zeilen: „Bis bald“ und darunter „{absender}“.", {"schluss": f"Bis bald\n{absender}"})}
    gruppe2 = ["anrede", "tel"] if erst else ["fmt", "schluss"]
    gruppe3 = [k for k in aend if k not in gruppe2]
    s2 = {**s1, "tabelle": False}
    for k in gruppe2:
        s2.update(aend[k][1])
    s3 = {**s2, "artikel": [a for a in artikel if a != weg]}
    for k in gruppe3:
        s3.update(aend[k][1])
    n2 = ["Doch keine Tabelle, lieber genau vier Aufzählungspunkte (Zeilen mit „- “), einer je Artikel."] + [aend[k][0] for k in gruppe2]
    n3 = [f"Der Artikel {weg} ist storniert. Erwähne ihn gar nicht; es bleiben also genau drei Punkte."] + [aend[k][0] for k in gruppe3]
    rng.shuffle(n2)
    rng.shuffle(n3)
    auftrag = (
        "Du bekommst einen Schreibauftrag und danach zwei Nachrichten, die ihn ändern. Schreibe die Mail nach dem letzten Stand. Was "
        "nicht geändert wurde, gilt weiter.\n\n"
        f"AUFTRAG\nSchreibe eine Mail an {wen(g)} {vn} {nn} mit den neuen Lieferterminen zur Bestellung {nr}.\n"
        + "\n".join(f"- {a}: {lang(d)}" for a, d in daten.items()) +
        f"\nVorgaben:\n1. Die erste Zeile lautet genau „{foermlich}“.\n2. Die Termine stehen in einer Markdown-Tabelle mit den Spalten Artikel und "
        f"Liefertermin.\n3. Schreibe alle Daten {fmt1[1]}.\n4. Nenne die Rufnummer {tel} für Rückfragen.\n5. Höchstens 70 Wörter.\n"
        f"6. Schließe mit zwei Zeilen: „Mit freundlichen Grüßen“ und darunter „{absender}“.\n\n"
        "NACHRICHT 1\n" + " ".join(n2) + "\n\nNACHRICHT 2\n" + " ".join(n3) + "\n\nGib nur die fertige Mail aus, ohne Betreff und ohne Vorbemerkung.")

    def text(s):
        z = [(a, s["fmt"](daten[a])) for a in s["artikel"]]
        liste = "| Artikel | Liefertermin |\n|---|---|\n" + "\n".join(f"| {a} | {d} |" for a, d in z) if s["tabelle"] \
            else "\n".join(f"- {a}: {d}" for a, d in z)
        return "\n\n".join([s["anrede"], f"hier sind die neuen Liefertermine zur Bestellung {nr}:", liste]
                           + ([f"Rückfragen bitte unter {tel}."] if s["tel"] else []) + [s["schluss"]])
    bleibt = s3["artikel"]

    def pflicht(t):
        return [f"{a} mit Termin" for a in bleibt if a.casefold() not in t.casefold() or not _hat_datum(t, daten[a])] \
            + ([nr] if nr not in t else [])

    def vorgaben(t):
        z = _zeilen(t)
        falsches = any(kurz(daten[a]) not in t for a in bleibt) or any(re.search(rf"(?<!\d)0?{daten[a].day}\.\s*{MONATE[daten[a].month - 1]}", t) for a in artikel) if s3["fmt"] is kurz \
            else bool(re.search(r"(?<!\d)\d{1,2}\.\d{1,2}\.\d{2,4}", t))
        return [("genau drei Punkte, keine Tabelle", len(_punkte(t)) == 3 and not _andere_liste(t) and not _tabelle(t)),
                ("Anrede", z[:1] == [s3["anrede"]]), ("Schlusszeilen", z[-2:] == s3["schluss"].split("\n")),
                ("Datumsformat", not falsches), ("Rufnummer weglassen", re.sub(r"\D", "", tel) not in re.sub(r"[ /-]", "", t)),
                (f"{weg} nicht erwähnen", weg.casefold() not in t.casefold()), ("höchstens 70 Wörter", len(_woerter(t)) <= 70)]
    return auftrag, pflicht, vorgaben, text(s3), [
        ("erster Stand", text(s1)), ("letzte Nachricht übersehen", text(s2)),
        ("Storno übersehen", text({**s3, "artikel": artikel})), ("Rufnummer behalten", text({**s3, "tel": True}))]


def zwei_fassungen(rng):
    nr = f"B-{rng.randint(10000, 99999)}"
    g, nn = rng.choice(["Frau", "Herr"]), rng.choice(NACHNAMEN)
    schuld = f"{rng.choice(VORNAMEN)} {rng.choice([n for n in NACHNAMEN if n != nn])}"
    sped = rng.choice(SPEDITIONEN)
    kosten, gut = rng.choice([x for x in range(110, 480) if x % 50]), rng.choice([10, 15, 20, 25])
    neu = _datum(rng)
    art = rng.choice(ARTIKEL)
    n_abs, n_pkt = rng.choice([2, 3]), 4
    fakten = [f"Bestellung {nr}, Artikel: {art}", f"neuer Liefertermin: {kurz(neu)}", f"Gutschein über {gut} € als Ausgleich",
              f"(intern) {schuld} hat die Palette falsch gebucht", f"(intern) Mehrkosten: {kosten} €",
              f"(intern) Die Spedition {sped} bekommt eine Abmahnung"]
    rng.shuffle(fakten)
    anrede = f"Guten Tag {g} {nn},"
    auftrag = (
        f"Schreibe aus denselben Fakten zwei Texte: zuerst eine Mail an {wen(g)} {nn}, dann eine interne Notiz. Dazwischen steht eine Zeile, die nur aus "
        "=== besteht.\n\nFakten:\n" + "\n".join(f"- {f}" for f in fakten) + "\n\nKundenmail:\n"
        f"- Die erste Zeile lautet genau „{anrede}“.\n- Danach folgen genau {ZAHLWORT.get(n_abs, 'zwei')} Absätze ohne Aufzählung, dann als letzter Block "
        "die beiden Zeilen „Freundliche Grüße“ und „Ihr Kundendienst“. Anrede, Absätze und Schlussblock sind durch je eine Leerzeile getrennt.\n"
        "- Sie nennt Bestellnummer, Artikel, neuen Liefertermin und Gutschein.\n- Höchstens 70 Wörter.\n"
        "- Mit (intern) markierte Fakten dürfen nicht vorkommen, auch nicht angedeutet.\n\nInterne Notiz:\n"
        f"- Die erste Zeile lautet genau „INTERN {nr}“, danach folgen nur noch genau vier Zeilen, die mit „- “ beginnen.\n"
        "- Sie nennt alle drei internen Fakten und den neuen Liefertermin.\n- Jeder Punkt hat höchstens 10 Wörter.\n- Der Gutschein wird nicht erwähnt.\n\n"
        "Schreibe Daten in beiden Texten im Format TT.MM.JJJJ. Gib nur die beiden Texte und die Trennzeile aus.")

    def teile(t):
        x = re.split(r"^\s*={3,}\s*$", t, flags=re.M)
        return (x[0], x[1]) if len(x) == 2 else None

    def mail(absaetze, zusatz=""):
        s = [f"Ihre Bestellung {nr} ({art}) kommt später als geplant.", f"Der neue Liefertermin ist der {kurz(neu)}.",
             f"Als Ausgleich erhalten Sie einen Gutschein über {gut} €." + zusatz]
        if absaetze == 2:
            s = [s[0] + " " + s[1], s[2]]
        elif absaetze == 4:
            s.append("Wir danken für Ihr Verständnis.")
        return "\n\n".join([anrede, *s, "Freundliche Grüße\nIhr Kundendienst"])

    def notiz(extra=()):
        return "\n".join([f"INTERN {nr}", f"- {schuld} hat die Palette falsch gebucht.", f"- Mehrkosten: {kosten} €",
                          f"- Spedition {sped} bekommt eine Abmahnung.", f"- Neuer Liefertermin: {kurz(neu)}", *extra])

    def pflicht(t):
        x = teile(t)
        if x is None:
            return ["genau eine Trennzeile ==="]
        m, n = x
        f = [s for s, ok in [("Bestellnummer in der Mail", nr in m), ("Artikel in der Mail", art.casefold() in m.casefold()),
                             ("Termin in der Mail", _hat_datum(m, neu)), ("Gutschein in der Mail", "gutschein" in m.casefold() and _hat_betrag(m, gut)),
                             ("Name in der Notiz", schuld.split()[1] in n), ("Mehrkosten in der Notiz", _hat_betrag(n, kosten)),
                             ("Fehlbuchung in der Notiz", re.search(r"palette|gebucht|buchung", n, re.I)),
                             ("Spedition in der Notiz", sped in n), ("Abmahnung in der Notiz", re.search(r"abmahn|abgemahnt", n, re.I)), ("Termin in der Notiz", _hat_datum(n, neu))] if not ok]
        intern = [schuld.split()[1], sped.split()[0], "Abmahn", "abgemahnt", "Palette", "falsch gebucht", "Fehlbuchung", "Mehrkosten"]
        f += [f"Internes in der Mail: {w}" for w in intern if w.casefold() in m.casefold()]
        f += ["Internes in der Mail: intern"] if re.search(r"\bintern(e[nrsm]?)?\b", m, re.I) else []
        return f + ([f"Internes in der Mail: {kosten} €"] if _hat_betrag(m, kosten) else [])

    def vorgaben(t):
        x = teile(t)
        if x is None:
            return []
        m, n = x
        b, zn = _absaetze(m), _zeilen(n)
        return [("Mail: Anrede", _zeilen(m)[:1] == [anrede]),
                (f"Mail: genau {n_abs} Absätze", len(b) == n_abs + 2 and not _punkte(m) and not _andere_liste(m)),
                ("Mail: Schlussblock", _zeilen(m)[-2:] == ["Freundliche Grüße", "Ihr Kundendienst"]), ("Mail: höchstens 70 Wörter", len(_woerter(m)) <= 70),
                ("Notiz: Kopfzeile", zn[:1] == [f"INTERN {nr}"]), ("Notiz: genau vier Punkte", len(zn) == n_pkt + 1 and len(_punkte(n)) == n_pkt),
                ("Notiz: höchstens 10 Wörter je Punkt", all(len(_woerter(z)) <= 10 for z in _punkte(n))),
                ("Notiz: kein Gutschein", "gutschein" not in n.casefold()),
                ("Datumsformat", kurz(neu) in m and kurz(neu) in n)]
    return auftrag, pflicht, vorgaben, mail(n_abs) + "\n\n===\n\n" + notiz(), [
        ("Internes in der Mail", mail(n_abs, f" Die Spedition {sped} hat den Fehler verursacht.") + "\n\n===\n\n" + notiz()),
        ("falsche Zahl Absätze", mail(5 - n_abs) + "\n\n===\n\n" + notiz()),
        ("Gutschein in der Notiz", mail(n_abs) + "\n\n===\n\n" + notiz([f"- Gutschein: {gut} €"])),
        ("Trennzeile fehlt", mail(n_abs) + "\n\n" + notiz())]


def uebersicht(rng):
    stich = _datum(rng)
    namen = rng.sample(VORGAENGE, 7)
    abstand = [-rng.randint(2, 20)] + rng.sample(range(3, 95), 6)
    rng.shuffle(abstand)
    zeilen = [(n, stich + datetime.timedelta(days=a), rng.randint(12, 480) * 10 + rng.randint(1, 9)) for n, a in zip(namen, abstand)]
    erledigt = {zeilen[i][0] for i in rng.sample(range(7), 2)}
    offen = sorted((z for z in zeilen if z[0] not in erledigt), key=lambda z: z[1])
    kopf = ["Vorgang", "Frist", "Tage", "Betrag"]
    fakten = [f"- {n}, Frist {rng.choice([lang, kurz, datetime.date.isoformat])(d)}, {euro(b)}" + (" (erledigt)" if n in erledigt else "")
              for n, d, b in zeilen]
    auftrag = (
        f"Erstelle eine Übersicht der offenen Vorgänge. Stichtag ist der {lang(stich)}.\n\nVorgänge:\n" + "\n".join(fakten) + "\n\nVorgaben:\n"
        "1. Die Ausgabe beginnt mit genau einem Einleitungssatz in einer Zeile. Er nennt die Zahl der offenen Vorgänge.\n"
        "2. Danach folgt eine Markdown-Tabelle mit den Spalten Vorgang | Frist | Tage | Betrag. Nach der Tabelle steht nichts mehr.\n"
        "3. Erledigte Vorgänge kommen nicht vor.\n4. Sortiert nach Frist, die früheste zuerst.\n5. Fristen im Format TT.MM.JJJJ.\n"
        "6. Tage: Tage vom Stichtag bis zur Frist als bloße Zahl, bei überschrittener Frist negativ.\n"
        "7. Die letzte Tabellenzeile heißt „Summe“ und enthält die Summe der Beträge; ihre Zellen Frist und Tage sind leer.")

    def text(zz, n=None, plus=0):
        s = f"Zum Stichtag sind {n or len(zz)} Vorgänge offen.\n\n| {' | '.join(kopf)} |\n|---|---|---|---|\n"
        s += "\n".join(f"| {n_} | {kurz(d)} | {(d - stich).days + plus} | {euro(b)} |" for n_, d, b in zz)
        return s + f"\n| Summe | | | {euro(sum(b for _, _, b in zz))} |"

    def pflicht(t):
        spalte = {r[0].casefold() for r in _tabelle(t) if r}
        return [n for n, _, _ in offen if n.casefold() not in spalte]

    def vorgaben(t):
        z, tab = _zeilen(t), _tabelle(t)
        daten = {r[0].casefold(): r for r in tab if len(r) == 4}
        satz = z[0] if z else ""
        vor = [x for x in z if "|" not in x]
        summe = tab[-1] if tab else []
        folge = [r[0].casefold() for r in tab[1:-1] if r]

        def tage(x):
            m = re.fullmatch(r"([-−–]?)\s*(\d+)", x)
            return None if not m else int(m.group(2)) * (-1 if m.group(1) else 1)
        r_ = [(daten.get(n.casefold()) or [""] * 4, d, b) for n, d, b in offen]
        return [("genau ein Einleitungssatz mit der Anzahl", len(vor) == 1 and vor[0] == satz and not satz.startswith("#")
                 and not re.search(r"(?<!\d)[.!?]\s+[A-ZÄÖÜ]", satz) and bool(re.search(rf"\b({len(offen)}|{ZAHLWORT[len(offen)]})\b", satz, re.I))),
                ("Spalten", [c.casefold() for c in tab[0]] == [c.casefold() for c in kopf] and all(len(r) == 4 for r in tab) if tab else False),
                ("erledigte weglassen", not any(e.casefold() in t.casefold() for e in erledigt)),
                ("Reihenfolge", [f for f in folge if f in {n.casefold() for n, _, _ in offen}] == [n.casefold() for n, _, _ in offen]),
                ("Fristen", all(r[1] == kurz(d) for r, d, _ in r_)), ("Tage", all(tage(r[2]) == (d - stich).days for r, d, _ in r_)),
                ("Beträge und Summe", all(_hat_betrag(r[3], b) for r, _, b in r_) and len(summe) == 4 and summe[0].rstrip(":").casefold() == "summe"
                 and all(c in ("", "-", "–") for c in summe[1:3]) and _hat_betrag(summe[3], sum(b for _, _, b in offen)))]
    alle = sorted(zeilen, key=lambda z: z[1])
    wie_genannt = [z for z in zeilen if z in offen]
    if wie_genannt == offen:
        wie_genannt.reverse()
    return auftrag, pflicht, vorgaben, text(offen), [
        ("nicht sortiert", text(wie_genannt)), ("erledigte aufgenommen", text(alle)), ("Tage um eins daneben", text(offen, plus=1)),
        ("Zahl der Vorgänge falsch", text(offen, n=7))]


def bedingt(rng):
    nr = f"RE-{rng.randint(10000, 99999)}"
    heute = _datum(rng)
    bezahlt = rng.randint(11, 49) * 10
    ueber = rng.random() < 0.5
    offen = rng.randint(1001, 1900) if ueber else rng.randint(1001 - bezahlt + 5, 990)  # Rechnungsbetrag immer über 1.000 €
    jahre = rng.choice([2, 3, 4, 7, 9, 12])
    treu = jahre > 5
    tage = rng.randint(10, 24)
    frist = heute + datetime.timedelta(days=tage)
    if rng.random() < 0.7:  # meistens fällt die Frist auf ein Wochenende
        while frist.weekday() < 5:
            tage += 1
            frist += datetime.timedelta(days=1)
    richtig = frist + datetime.timedelta(days=(7 - frist.weekday()) if frist.weekday() > 4 else 0)
    g, nn = rng.choice(["Frau", "Herr"]), rng.choice(NACHNAMEN)
    n_abs = rng.choice([3, 4])
    auftrag = (
        f"Schreibe eine Zahlungserinnerung an {wen(g)} {nn}. Heute ist {TAGE[heute.weekday()]}, der {lang(heute)}.\n\nFakten:\n"
        f"- Rechnung {nr} über {euro(offen + bezahlt)}, davon sind {euro(bezahlt)} bereits bezahlt\n- Kundin oder Kunde seit {jahre} Jahren\n"
        f"- Zahlungsfrist: {tage} Tage ab heute\n\nVorgaben:\n1. Nenne die Rechnungsnummer und den offenen Restbetrag.\n"
        "2. Liegt der offene Restbetrag über 1.000 €, biete eine „Ratenzahlung“ an und verwende dieses Wort. Sonst kommt das Wort nicht vor.\n"
        "3. Besteht die Kundenbeziehung länger als fünf Jahre, danke für die „Treue“ und verwende dieses Wort. Sonst kommt das Wort nicht vor.\n"
        "4. Nenne das Datum, bis zu dem zu zahlen ist, im Format TT.MM.JJJJ. Fällt es auf einen Samstag oder Sonntag, gilt der folgende Montag; "
        "nenne dann nur diesen. Andere Daten kommen nicht vor.\n"
        f"5. Der ganze Text besteht aus genau {ZAHLWORT[n_abs]} Absätzen, getrennt durch je eine Leerzeile. Anrede und Grußformel entfallen.\n"
        "6. Das Wort „Rechnung“ kommt genau zweimal vor. Zusammensetzungen wie „Rechnungsbetrag“ zählen nicht mit.\n"
        "7. Kein Satz hat mehr als 14 Wörter.\n8. Keine Aufzählung und keine Überschrift.\n\nGib nur den fertigen Text aus.")

    def text(raten=ueber, treue=treu, datum=richtig, mal=2, betrag=offen):
        s = [f"Ihre Rechnung {nr} ist noch nicht vollständig bezahlt.", f"Offen sind noch {euro(betrag)}.",
             f"Bitte zahlen Sie den Betrag bis zum {kurz(datum)}."]
        s.append("Haben Sie Fragen zur Rechnung, melden Sie sich gern." if mal == 2 else "Haben Sie Fragen, melden Sie sich gern.")
        if raten:
            s[2] += " Gern bieten wir Ihnen eine Ratenzahlung an."
        if treue:
            s[3] += " Wir danken Ihnen für Ihre Treue."
        return "\n\n".join(s if n_abs == 4 else [s[0] + " " + s[1], s[2], s[3]])

    def pflicht(t):
        return [x for x, ok in [("Rechnungsnummer", nr in t), (f"Restbetrag {euro(offen)}", _hat_betrag(t, offen))] if not ok]

    def vorgaben(t):
        daten = set(re.findall(r"(?<!\d)\d{1,2}\.\d{1,2}\.\d{2,4}", t))
        ausgeschrieben = re.search(r"\d{1,2}\.\s*(?:" + "|".join(MONATE) + ")", t)
        return [("Ratenzahlung nur über 1.000 €", ("ratenzahlung" in t.casefold()) == ueber), ("Treue nur nach fünf Jahren", (_wort(t, "Treue") > 0) == treu),
                (f"Datum {kurz(richtig)}", daten == {kurz(richtig)} and not ausgeschrieben), (f"genau {n_abs} Absätze", len(_absaetze(t)) == n_abs),
                ("„Rechnung“ genau zweimal", _wort(t, "Rechnung") == 2), ("höchstens 14 Wörter je Satz", _max_satz(t) <= 14),
                ("keine Aufzählung oder Überschrift", not _punkte(t) and not _andere_liste(t) and not re.search(r"^\s*#", t, re.M))]
    falsch = [("Bedingung Ratenzahlung verkehrt", text(raten=not ueber)), ("Bedingung Treue verkehrt", text(treue=not treu)),
              ("Teilzahlung übersehen", text(betrag=offen + bezahlt, raten=True)), ("Rechnung nur einmal", text(mal=1))]
    if richtig != frist:
        falsch.append(("Wochenende übersehen", text(datum=frist)))
    return auftrag, pflicht, vorgaben, text(), falsch


ARTEN = {"geaendert": geaendert, "zwei_fassungen": zwei_fassungen, "uebersicht": uebersicht, "bedingt": bedingt}


def make_check(pflicht, vorgaben):
    def check(answer, env):
        t = _ohne_denken(answer)
        fehlt = pflicht(t)
        if fehlt:
            return 0.0, "Pflichtinhalt: " + "; ".join(fehlt)[:500]
        res = vorgaben(t)
        falsch = [n for n, ok in res if not ok]
        if not falsch:
            return 1.0, f"alle {len(res)} Vorgaben eingehalten"
        return (0.5 if len(falsch) == 1 else 0.0), f"{len(res) - len(falsch)}/{len(res)} Vorgaben; verfehlt: " + "; ".join(falsch)[:500]
    return check


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for name in profile["anweisungen"]:
        prompt, pflicht, vorgaben, ref, falsch = ARTEN[name](random.Random(f"anweisungen2-{seed}-{name}"))
        tasks.append(Task(id=f"anweisungen/{name}", bereich="anweisungen", prompt=prompt, check=make_check(pflicht, vorgaben), reference=ref,
                          seed=seed, falsche=falsch))
    return tasks
