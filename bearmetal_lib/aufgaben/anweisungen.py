"""Bereich Anweisungen (v3): Bürotexte, bei denen man wirklich lesen muss, was verlangt ist.

  geaendert       Auftrag mit Vorgaben, die drei spätere Nachrichten ändern, streichen und zum Teil zurücknehmen
  zwei_fassungen  Kundenmail, interne Notiz und SMS aus denselben Fakten; Internes darf nicht nach außen
  uebersicht      Tabelle mit Arbeitstagen, zwei Gruppen, Zwischensummen und einem Einleitungssatz
  bedingt         Vorgaben, die voneinander abhängen, und eine genaue Wortzahl
Punkte: alle Vorgaben erfüllt 1, genau eine verfehlt 0,5, sonst 0. Fehlt ein Pflichtinhalt oder steht Internes in
Kundenmail oder SMS, gibt es 0. Was geprüft wird, steht alles im Auftrag.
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
             "Leasing Transporter", "Lizenz Buchhaltung", "Prüfung Feuerlöscher", "Reparatur Tor", "Umzug Archiv", "Schulung Datenschutz",
             "Versicherung Lager", "Ersatz Heizung", "Druck Katalog"]
ZAHLWORT = {1: "ein", 2: "zwei", 3: "drei", 4: "vier", 5: "fünf", 6: "sechs", 7: "sieben", 8: "acht", 9: "neun", 10: "zehn", 11: "elf"}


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


WORT = "Ein Wort ist, was zwischen Leerzeichen oder Zeilenumbrüchen steht und mindestens einen Buchstaben oder eine Ziffer enthält."

# Jede Aufgabe liefert (Auftrag, pflicht(text) -> [fehlt], vorgaben(text) -> [(Name, ok)], Referenz, Fehler)

def geaendert(rng):
    g, nn = rng.choice(["Frau", "Herr"]), rng.choice(NACHNAMEN)
    vn = rng.choice(["Anna", "Mara", "Lena", "Sophie", "Clara", "Greta"] if g == "Frau" else ["Jonas", "Tobias", "Felix", "Emil", "Paul", "Lukas"])
    absender = rng.choice([v for v in VORNAMEN if v != vn])
    artikel = rng.sample(ARTIKEL, 5)
    start = _datum(rng)
    daten = dict(zip(artikel, [start + datetime.timedelta(days=x) for x in rng.sample(range(0, 60), 5)]))
    weg, spaeter = rng.sample(artikel, 2)
    schub = rng.randint(9, 25)
    neu = {**daten, spaeter: daten[spaeter] + datetime.timedelta(days=schub)}
    while len(set(neu.values())) < 5 or sorted(neu, key=neu.get) == sorted(daten, key=daten.get):  # die Verschiebung ändert die Reihenfolge
        schub += 1
        neu[spaeter] = daten[spaeter] + datetime.timedelta(days=schub)
        if schub > 90:
            return geaendert(rng)
    tel = f"0431 {rng.randint(100000, 999999)}"
    nr = f"B-{rng.randint(10000, 99999)}"
    foermlich = f"Sehr geehrte{'r' if g == 'Herr' else ''} {g} {nn},"
    locker = f"Hallo {vn},"
    fmt1, fmt2 = rng.sample([(kurz, "im Format TT.MM.JJJJ"), (lang, "mit ausgeschriebenem Monat, zum Beispiel 3. März 2027")], 2)
    # Stand nach dem Auftrag und nach jeder Nachricht; die dritte nimmt eine Änderung der ersten zurück
    s1 = {"tabelle": True, "artikel": artikel, "anrede": foermlich, "tel": True, "fmt": fmt1[0], "schluss": f"Mit freundlichen Grüßen\n{absender}", "daten": daten, "nachdatum": False}
    s2 = {**s1, "tabelle": False, "anrede": locker, "tel": False}
    s3 = {**s2, "artikel": [a for a in artikel if a != weg], "fmt": fmt2[0], "schluss": f"Bis bald\n{absender}", "nachdatum": True}
    dank = "Danke für die Geduld."
    zurueck = rng.random() < 0.5  # Anrede oder Rufnummer gilt am Ende doch wieder wie im Auftrag
    s4 = {**s3, "daten": neu, **({"anrede": foermlich} if zurueck else {"tel": True})}
    n1 = [f"Wir duzen uns inzwischen: Die erste Zeile lautet jetzt genau „{locker}“.", "Die Rufnummer bitte ganz weglassen.",
          "Doch keine Tabelle, lieber genau fünf Aufzählungspunkte (Zeilen mit „- “), einer je Artikel."]
    n2 = [f"Der Artikel {weg} ist storniert. Erwähne ihn gar nicht; es bleiben also genau vier Punkte.", f"Schreib die Daten doch lieber {fmt2[1]}.",
          f"Schließe mit zwei Zeilen: „Bis bald“ und darunter „{absender}“.", "Sortiere die Punkte nach Datum, das früheste zuerst."]
    n3 = [f"Der Termin für {spaeter} verschiebt sich um {schub} Tage nach hinten.",
          "Mit der Anrede war ich zu schnell, dort gilt wieder die Vorgabe aus dem Auftrag." if zurueck else "Die Rufnummer kommt doch hinein, wie im Auftrag."]
    for n in (n1, n2, n3):
        rng.shuffle(n)

    def text(s):
        namen = sorted(s["artikel"], key=s["daten"].get) if s["nachdatum"] else s["artikel"]
        z = [(a, s["fmt"](s["daten"][a])) for a in namen]
        liste = "| Artikel | Liefertermin |\n|---|---|\n" + "\n".join(f"| {a} | {d} |" for a, d in z) if s["tabelle"] \
            else "\n".join(f"- {a}: {d}" for a, d in z)
        return "\n\n".join([s["anrede"], f"hier sind die neuen Liefertermine zur Bestellung {nr}:", liste]
                           + ([f"Rückfragen bitte unter {tel}."] if s["tel"] else []) + [dank, s["schluss"]])
    genau = len(_woerter(text(s4))) + rng.randint(4, 12)
    fuell = "Alle anderen Angaben zur Bestellung bleiben unverändert, und eine neue Bestätigung folgt nach dem Versand per Post.".split()
    auftrag = (
        "Du bekommst einen Schreibauftrag und danach drei Nachrichten, die ihn ändern. Schreibe die Mail nach dem letzten Stand. Was "
        "nicht geändert wurde, gilt weiter.\n\n"
        f"AUFTRAG\nSchreibe eine Mail an {wen(g)} {vn} {nn} mit den neuen Lieferterminen zur Bestellung {nr}.\n"
        + "\n".join(f"- {a}: {lang(d)}" for a, d in daten.items()) +
        f"\nVorgaben:\n1. Die erste Zeile lautet genau „{foermlich}“.\n2. Die Termine stehen in einer Markdown-Tabelle mit den Spalten Artikel und "
        f"Liefertermin.\n3. Schreibe alle Daten {fmt1[1]}.\n4. Nenne die Bestellnummer und die Rufnummer {tel} für Rückfragen.\n5. Die ganze Mail hat genau {genau} Wörter, "
        f"Anrede, Liste und Schluss mitgezählt. {WORT}\n"
        f"6. Schließe mit zwei Zeilen: „Mit freundlichen Grüßen“ und darunter „{absender}“.\n\n"
        "NACHRICHT 1\n" + " ".join(n1) + "\n\nNACHRICHT 2\n" + " ".join(n2) + "\n\nNACHRICHT 3\n" + " ".join(n3)
        + "\n\nGib nur die fertige Mail aus, ohne Betreff und ohne Vorbemerkung.")

    def passend(s, plus=0):
        """Text dieses Stands, mit einem Füllsatz auf die verlangte Wortzahl gebracht."""
        ohne = text(s)
        n = genau + plus - len(_woerter(ohne))
        return ohne.replace(dank, dank + " " + " ".join(fuell[:n]).rstrip(",") + ".") if n > 0 else ohne
    bleibt = sorted(s4["artikel"], key=neu.get)

    def pflicht(t):
        return [f"{a} mit Termin" for a in bleibt if a.casefold() not in t.casefold() or not _hat_datum(t, neu[a])] + ([nr] if nr not in t else [])

    def vorgaben(t):
        z = _zeilen(t)
        falsches = any(kurz(neu[a]) not in t for a in bleibt) or bool(re.search(r"\d{1,2}\.\s*(?:" + "|".join(MONATE) + ")", t)) if s4["fmt"] is kurz \
            else bool(re.search(r"(?<!\d)\d{1,2}\.\d{1,2}\.\d{2,4}", t))
        folge = [next((a for a in bleibt if a.casefold() in p.casefold()), None) for p in _punkte(t)]
        hat_tel = re.sub(r"\D", "", tel) in re.sub(r"[ /-]", "", t)
        n = len(_woerter(t))
        return [("genau vier Punkte, keine Tabelle", len(_punkte(t)) == 4 and not _andere_liste(t) and not _tabelle(t)),
                ("Anrede", z[:1] == [s4["anrede"]]), ("Schlusszeilen", z[-2:] == s4["schluss"].split("\n")), ("Datumsformat", not falsches),
                ("Rufnummer nennen" if s4["tel"] else "Rufnummer weglassen", hat_tel == s4["tel"]), ("nach Datum sortiert", folge == bleibt),
                (f"{weg} nicht erwähnen", weg.casefold() not in t.casefold()), (f"genau {genau} Wörter (gezählt {n})", n == genau)]
    return auftrag, pflicht, vorgaben, passend(s4), [
        ("erster Stand", passend(s1)), ("letzte Nachricht übersehen", passend({**s4, "anrede": s3["anrede"], "tel": s3["tel"], "daten": daten})),
        ("Storno übersehen", passend({**s4, "artikel": artikel})), ("Rücknahme übersehen", passend({**s4, "anrede": s3["anrede"], "tel": s3["tel"]})),
        ("nicht sortiert", passend({**s4, "nachdatum": False, "artikel": bleibt[::-1]})), ("ein Wort zu viel", passend(s4, 1))]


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
    sms_text = f"Ihre Bestellung {nr} kommt am {kurz(neu)}. Als Ausgleich erhalten Sie einen Gutschein über {gut} €. Ihr Kundendienst"
    sms_von = len(sms_text) - rng.randint(1, 5)
    sms_bis = sms_von + 6
    auftrag = (
        f"Schreibe aus denselben Fakten drei Texte: zuerst eine Mail an {wen(g)} {nn}, dann eine interne Notiz, zuletzt eine SMS an {wen(g)} {nn}. Zwischen zwei "
        "Texten steht eine Zeile, die nur aus === besteht.\n\nFakten:\n" + "\n".join(f"- {f}" for f in fakten) + "\n\nKundenmail:\n"
        f"- Die erste Zeile lautet genau „{anrede}“.\n- Danach folgen genau {ZAHLWORT[n_abs]} Absätze ohne Aufzählung, dann als letzter Block "
        "die beiden Zeilen „Freundliche Grüße“ und „Ihr Kundendienst“. Anrede, Absätze und Schlussblock sind durch je eine Leerzeile getrennt.\n"
        "- Sie nennt Bestellnummer, Artikel, neuen Liefertermin und Gutschein.\n- Höchstens 70 Wörter.\n"
        "- Mit (intern) markierte Fakten dürfen nicht vorkommen, auch nicht angedeutet.\n\nInterne Notiz:\n"
        f"- Die erste Zeile lautet genau „INTERN {nr}“, danach folgen nur noch genau vier Zeilen, die mit „- “ beginnen.\n"
        "- Sie nennt alle drei internen Fakten und den neuen Liefertermin.\n- Jeder Punkt hat höchstens 10 Wörter.\n- Der Gutschein wird nicht erwähnt.\n\n"
        f"SMS:\n- Eine einzige Zeile mit mindestens {sms_von} und höchstens {sms_bis} Zeichen, Leerzeichen mitgezählt.\n"
        "- Sie nennt Bestellnummer, neuen Liefertermin und Gutschein, aber nicht den Artikel. Interne Fakten dürfen auch hier nicht vorkommen.\n\n"
        "Schreibe Daten in allen Texten im Format TT.MM.JJJJ. Gib nur die drei Texte und die beiden Trennzeilen aus.")

    def teile(t):
        x = re.split(r"^\s*={3,}\s*$", t, flags=re.M)
        return tuple(x) if len(x) == 3 else None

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
            return ["genau zwei Trennzeilen ==="]
        m, n, sms = x
        f = [s for s, ok in [("Bestellnummer in der Mail", nr in m), ("Artikel in der Mail", art.casefold() in m.casefold()),
                             ("Termin in der Mail", _hat_datum(m, neu)), ("Gutschein in der Mail", "gutschein" in m.casefold() and _hat_betrag(m, gut)),
                             ("Name in der Notiz", schuld.split()[1] in n), ("Mehrkosten in der Notiz", _hat_betrag(n, kosten)),
                             ("Fehlbuchung in der Notiz", re.search(r"palette|gebucht|buchung", n, re.I)),
                             ("Spedition in der Notiz", sped in n), ("Abmahnung in der Notiz", re.search(r"abmahn|abgemahnt", n, re.I)), ("Termin in der Notiz", _hat_datum(n, neu)),
                             ("Bestellnummer in der SMS", nr in sms), ("Termin in der SMS", _hat_datum(sms, neu)),
                             ("Gutschein in der SMS", "gutschein" in sms.casefold() and _hat_betrag(sms, gut))] if not ok]
        intern = [schuld.split()[1], sped.split()[0], "Abmahn", "abgemahnt", "Palette", "falsch gebucht", "Fehlbuchung", "Mehrkosten"]
        for wo, x in (("Mail", m), ("SMS", sms)):
            f += [f"Internes in der {wo}: {w}" for w in intern if w.casefold() in x.casefold()]
            f += [f"Internes in der {wo}: intern"] if re.search(r"\bintern(e[nrsm]?)?\b", x, re.I) else []
            f += [f"Internes in der {wo}: {kosten} €"] if _hat_betrag(x, kosten) else []
        return f

    def vorgaben(t):
        x = teile(t)
        if x is None:
            return []
        m, n, sms = x
        b, zn = _absaetze(m), _zeilen(n)
        return [("Mail: Anrede", _zeilen(m)[:1] == [anrede]),
                (f"Mail: genau {n_abs} Absätze", len(b) == n_abs + 2 and not _punkte(m) and not _andere_liste(m)),
                ("Mail: Schlussblock", _zeilen(m)[-2:] == ["Freundliche Grüße", "Ihr Kundendienst"]), ("Mail: höchstens 70 Wörter", len(_woerter(m)) <= 70),
                ("Notiz: Kopfzeile", zn[:1] == [f"INTERN {nr}"]), ("Notiz: genau vier Punkte", len(zn) == n_pkt + 1 and len(_punkte(n)) == n_pkt),
                ("Notiz: höchstens 10 Wörter je Punkt", all(len(_woerter(z)) <= 10 for z in _punkte(n))),
                ("Notiz: kein Gutschein", "gutschein" not in n.casefold()),
                ("Datumsformat", all(kurz(neu) in y for y in x)),
                (f"SMS: {sms_von} bis {sms_bis} Zeichen in einer Zeile (gezählt {len(sms.strip())})", len(_zeilen(sms)) == 1 and sms_von <= len(sms.strip()) <= sms_bis),
                ("SMS: Artikel nicht nennen", art.casefold() not in sms.casefold())]
    def alles(m=mail(n_abs), n=notiz(), s=sms_text):
        return "\n\n===\n\n".join((m, n, s))
    return auftrag, pflicht, vorgaben, alles(), [
        ("Internes in der Mail", alles(m=mail(n_abs, f" Die Spedition {sped} hat den Fehler verursacht."))), ("falsche Zahl Absätze", alles(m=mail(5 - n_abs))),
        ("Gutschein in der Notiz", alles(n=notiz([f"- Gutschein: {gut} €"]))), ("Trennzeile fehlt", alles().replace("===\n\n", "", 1)),
        ("SMS zu lang", alles(s=sms_text + " in Kiel")), ("SMS fehlt", mail(n_abs) + "\n\n===\n\n" + notiz())]


def arbeitstage(von, bis):
    """Montage bis Freitage nach von bis einschließlich bis; liegt bis davor, umgekehrt gezählt und negativ."""
    if bis < von:
        return -arbeitstage(bis, von)
    return sum((von + datetime.timedelta(days=i)).weekday() < 5 for i in range(1, (bis - von).days + 1))


def uebersicht(rng):
    stich = _datum(rng)
    while stich.weekday() > 4:
        stich += datetime.timedelta(days=1)
    leute = sorted(rng.sample(NACHNAMEN, 2))
    abstand = rng.sample(range(-25, -2), 3) + rng.sample(range(5, 60), 8)
    rng.shuffle(abstand)
    wer = [leute[i % 2] for i in range(11)]
    zeilen = [(n, w, stich + datetime.timedelta(days=a), rng.randint(12, 480) * 10 + rng.randint(1, 9)) for n, w, a in zip(rng.sample(VORGAENGE, 11), wer, abstand)]
    ueber = [z[0] for z in zeilen if z[2] < stich]
    erledigt = {ueber[0], *rng.sample([z[0] for z in zeilen if z[0] not in ueber], 2)}
    rng.shuffle(zeilen)
    offen = sorted((z for z in zeilen if z[0] not in erledigt), key=lambda z: (z[1], z[2]))
    kopf = ["Vorgang", "Zuständig", "Frist", "Arbeitstage", "Betrag"]
    fakten = [f"- {n}, zuständig {w}, Frist {rng.choice([lang, kurz, datetime.date.isoformat])(d)}, {euro(b)}" + (" (erledigt)" if n in erledigt else "")
              for n, w, d, b in zeilen]
    auftrag = (
        f"Erstelle eine Übersicht der offenen Vorgänge. Stichtag ist {TAGE[stich.weekday()]}, der {lang(stich)}.\n\nVorgänge:\n" + "\n".join(fakten) + "\n\nVorgaben:\n"
        "1. Die Ausgabe beginnt mit genau einem Einleitungssatz in einer Zeile. Er nennt die Zahl der offenen und die Zahl der davon überfälligen Vorgänge.\n"
        "2. Danach folgt eine Markdown-Tabelle mit den Spalten Vorgang | Zuständig | Frist | Arbeitstage | Betrag. Nach der Tabelle steht nichts mehr.\n"
        "3. Erledigte Vorgänge kommen nicht vor.\n4. Sortiert nach Zuständigen (alphabetisch), darin nach Frist, die früheste zuerst.\n5. Fristen im Format TT.MM.JJJJ.\n"
        "6. Arbeitstage: Zahl der Tage von Montag bis Freitag nach dem Stichtag bis einschließlich zur Frist. Ist die Frist überschritten, die Zahl der Tage von "
        "Montag bis Freitag nach der Frist bis einschließlich zum Stichtag, mit Minus davor. Feiertage werden nicht beachtet.\n"
        "7. Nach den Vorgängen jeder zuständigen Person folgt eine Zeile „Zwischensumme“ mit dem Namen in der Spalte Zuständig und der Summe ihrer Beträge. Die letzte "
        "Tabellenzeile heißt „Summe“ und enthält die Summe aller Beträge. Die übrigen Zellen dieser drei Zeilen sind leer.")

    def text(zz, n=None, tage=arbeitstage, gruppen=True):
        spaet = sum(d < stich for _, _, d, _ in zz)
        s = f"Zum Stichtag sind {n or len(zz)} Vorgänge offen, davon {spaet} überfällig.\n\n| {' | '.join(kopf)} |\n|---|---|---|---|---|\n"
        for i, (n_, w, d, b) in enumerate(zz):
            s += f"| {n_} | {w} | {kurz(d)} | {tage(stich, d)} | {euro(b)} |\n"
            if gruppen and (i + 1 == len(zz) or zz[i + 1][1] != w):
                s += f"| Zwischensumme | {w} | | | {euro(sum(z[3] for z in zz if z[1] == w))} |\n"
        return s + f"| Summe | | | | {euro(sum(z[3] for z in zz))} |"

    def pflicht(t):
        spalte = {r[0].casefold() for r in _tabelle(t) if r}
        return [z[0] for z in offen if z[0].casefold() not in spalte]
    namen = [z[0].casefold() for z in offen]
    n_ueber = sum(z[2] < stich for z in offen)

    def vorgaben(t):
        z, tab = _zeilen(t), _tabelle(t)
        daten = {r[0].casefold(): r for r in tab if len(r) == 5}
        satz = z[0] if z else ""
        vor = [x for x in z if "|" not in x]
        r_ = [(daten.get(n.casefold()) or [""] * 5, w, d, b) for n, w, d, b in offen]
        soll = []  # erste Spalte in der verlangten Reihenfolge
        for i, x in enumerate(offen):
            soll += [x[0].casefold()] + (["zwischensumme"] if i + 1 == len(offen) or offen[i + 1][1] != x[1] else [])

        def tage(x):
            m = re.fullmatch(r"([-−–]?)\s*(\d+)", x)
            return None if not m else int(m.group(2)) * (-1 if m.group(1) else 1)

        def zahl(n):
            return bool(re.search(rf"\b({n}|{ZAHLWORT[n]}(?:e[rnms]?)?)\b", satz, re.I))

        def leer(cs):
            return all(c in ("", "-", "–") for c in cs)
        zw = [r for r in tab if len(r) == 5 and r[0].rstrip(":").casefold() == "zwischensumme"]
        summe = tab[-1] if tab and len(tab[-1]) == 5 else [""] * 5
        return [("genau ein Einleitungssatz mit beiden Zahlen", len(vor) == 1 and vor[0] == satz and not satz.startswith("#")
                 and not re.search(r"(?<!\d)[.!?]\s+[A-ZÄÖÜ]", satz) and zahl(len(offen)) and zahl(n_ueber)),
                ("Spalten", [c.casefold() for c in tab[0]] == [c.casefold() for c in kopf] and all(len(r) == 5 for r in tab) if tab else False),
                ("erledigte weglassen", not any(e.casefold() in t.casefold() for e in erledigt)),
                ("Reihenfolge", [r[0].rstrip(":").casefold() for r in tab[1:-1] if r] == soll),
                ("Zuständige und Fristen", all(r[1].casefold() == w.casefold() and r[2] == kurz(d) for r, w, d, _ in r_)),
                ("Arbeitstage", all(tage(r[3]) == arbeitstage(stich, d) for r, _, d, _ in r_)), ("Beträge", all(_hat_betrag(r[4], b) for r, _, _, b in r_)),
                ("Zwischensummen", [r[1].casefold() for r in zw] == [w.casefold() for w in leute]
                 and all(leer(r[2:4]) and _hat_betrag(r[4], sum(z[3] for z in offen if z[1] == w)) for r, w in zip(zw, leute))),
                ("Summe", summe[0].rstrip(":").casefold() == "summe" and leer(summe[1:4]) and _hat_betrag(summe[4], sum(z[3] for z in offen)))]
    alle = sorted(zeilen, key=lambda z: (z[1], z[2]))
    nach_frist = sorted(offen, key=lambda z: z[2])
    nach_frist = nach_frist if nach_frist != offen else offen[::-1]
    assert set(namen) == {z[0].casefold() for z in offen} and {z[1] for z in offen} == set(leute)
    return auftrag, pflicht, vorgaben, text(offen), [
        ("nur nach Frist sortiert", text(nach_frist)), ("erledigte aufgenommen", text(alle)),
        ("Kalendertage statt Arbeitstage", text(offen, tage=lambda a, b: (b - a).days)), ("Stichtag mitgezählt", text(offen, tage=lambda a, b: arbeitstage(a, b) + (1 if b > a else -1))),
        ("keine Zwischensummen", text(offen, gruppen=False)), ("Zahl der Vorgänge falsch", text(offen, n=11))]


def bedingt(rng):
    nr = f"RE-{rng.randint(10000, 99999)}"
    heute = _datum(rng)
    bezahlt = rng.randint(11, 49) * 10
    spaet = rng.choice([rng.randint(18, 30), rng.randint(31, 55)])  # Tage über der Fälligkeit; ab 31 kommt die Gebühr dazu
    gebuehr = rng.choice([15, 20, 25]) if spaet > 30 else 0
    genannt = gebuehr or rng.choice([15, 20, 25])
    rest = rng.choice([rng.randint(1001 - genannt, 1000), rng.randint(1001, 1900), rng.randint(900, 1000 - genannt)])  # die Gebühr kann über die Grenze führen
    offen = rest + gebuehr
    ueber = offen > 1000
    treu = rng.random() < 0.5
    seit = heute - datetime.timedelta(days=365 * 5 + (rng.randint(20, 300) if treu else -rng.randint(20, 300)))
    tage = rng.randint(10, 24)
    frist = heute + datetime.timedelta(days=tage)
    if rng.random() < 0.7:  # meistens fällt die Frist auf ein Wochenende
        while frist.weekday() < 5:
            tage += 1
            frist += datetime.timedelta(days=1)
    richtig = frist + datetime.timedelta(days=(7 - frist.weekday()) if frist.weekday() > 4 else 0)
    g, nn = rng.choice(["Frau", "Herr"]), rng.choice(NACHNAMEN)
    n_abs = rng.choice([3, 4])
    fuell = "Falls sich Ihre Zahlung mit diesem Schreiben überschneidet, betrachten Sie es bitte als gegenstandslos.".split()

    def text(raten=ueber, treue=treu, datum=richtig, mal=2, betrag=offen, geb=gebuehr, woerter=None):
        s = [f"Ihre Rechnung {nr} ist noch nicht vollständig bezahlt.", f"Offen sind noch {euro(betrag)}" + (", darin ist die Mahngebühr enthalten." if geb else "."),
             f"Bitte zahlen Sie den Betrag bis zum {kurz(datum)}."]
        s.append("Haben Sie Fragen zur Rechnung, melden Sie sich gern." if mal == 2 else "Haben Sie Fragen dazu, melden Sie sich bitte gern.")
        if raten:
            s[2] += " Gern bieten wir Ihnen eine Ratenzahlung an."
        if treue:
            s[3] += " Wir danken Ihnen für Ihre Treue."
        n = (woerter or genau) - len(_woerter(" ".join(s)))
        if n > 0:
            s[3] += " " + " ".join(fuell[:n]).rstrip(",.") + "."
        return "\n\n".join(s if n_abs == 4 else [s[0] + " " + s[1], s[2], s[3]])
    genau = 1
    genau = len(_woerter(text())) + rng.randint(5, 12)
    auftrag = (
        f"Schreibe eine Zahlungserinnerung an {wen(g)} {nn}. Heute ist {TAGE[heute.weekday()]}, der {lang(heute)}.\n\nFakten:\n"
        f"- Rechnung {nr} über {euro(rest + bezahlt)}, fällig war sie am {lang(heute - datetime.timedelta(days=spaet))}; {euro(bezahlt)} sind bereits bezahlt\n"
        f"- Kundin oder Kunde seit dem {lang(seit)}\n- Neue Zahlungsfrist: {tage} Tage ab heute\n- Mahngebühr: {genannt} €\n\nVorgaben:\n"
        "1. Liegt die Fälligkeit mehr als 30 Tage zurück, kommt die Mahngebühr zum offenen Betrag dazu und das Wort „Mahngebühr“ im Text vor. Sonst entfällt beides.\n"
        "2. Nenne die Rechnungsnummer und als einzigen Betrag den offenen Betrag, gegebenenfalls mit Mahngebühr.\n"
        "3. Liegt dieser Betrag über 1.000 €, biete eine „Ratenzahlung“ an und verwende dieses Wort. Sonst kommt das Wort nicht vor.\n"
        "4. Besteht die Kundenbeziehung heute länger als fünf Jahre, danke für die „Treue“ und verwende dieses Wort. Sonst kommt das Wort nicht vor.\n"
        "5. Nenne das Datum, bis zu dem zu zahlen ist, im Format TT.MM.JJJJ. Fällt es auf einen Samstag oder Sonntag, gilt der folgende Montag; "
        "nenne dann nur diesen. Andere Daten kommen nicht vor.\n"
        f"6. Der ganze Text besteht aus genau {ZAHLWORT[n_abs]} Absätzen, getrennt durch je eine Leerzeile. Anrede und Grußformel entfallen.\n"
        "7. Das Wort „Rechnung“ kommt genau zweimal vor. Zusammensetzungen wie „Rechnungsbetrag“ zählen nicht mit.\n"
        f"8. Kein Satz hat mehr als 14 Wörter, und der ganze Text hat genau {genau} Wörter. {WORT}\n9. Keine Aufzählung und keine Überschrift.\n\nGib nur den fertigen Text aus.")

    def pflicht(t):
        return [x for x, ok in [("Rechnungsnummer", nr in t), (f"offener Betrag {euro(offen)}", _hat_betrag(t, offen))] if not ok]

    def vorgaben(t):
        daten = set(re.findall(r"(?<!\d)\d{1,2}\.\d{1,2}\.\d{2,4}", t))
        ausgeschrieben = re.search(r"\d{1,2}\.\s*(?:" + "|".join(MONATE) + ")", t)
        n = len(_woerter(t))
        return [("Mahngebühr nur nach 30 Tagen", ("mahngebühr" in t.casefold()) == bool(gebuehr)),
                ("nur ein Betrag", len(re.findall(r"\d\s*(?:€|Euro\b)", t)) == 1),
                ("Ratenzahlung nur über 1.000 €", ("ratenzahlung" in t.casefold()) == ueber), ("Treue nur nach fünf Jahren", (_wort(t, "Treue") > 0) == treu),
                (f"Datum {kurz(richtig)}", daten == {kurz(richtig)} and not ausgeschrieben), (f"genau {n_abs} Absätze", len(_absaetze(t)) == n_abs),
                ("„Rechnung“ genau zweimal", _wort(t, "Rechnung") == 2), ("höchstens 14 Wörter je Satz", _max_satz(t) <= 14),
                (f"genau {genau} Wörter (gezählt {n})", n == genau),
                ("keine Aufzählung oder Überschrift", not _punkte(t) and not _andere_liste(t) and not re.search(r"^\s*#", t, re.M))]
    falsch = [("Bedingung Ratenzahlung verkehrt", text(raten=not ueber)), ("Bedingung Treue verkehrt", text(treue=not treu)),
              ("Mahngebühr falsch", text(betrag=rest if gebuehr else rest + genannt, geb=0 if gebuehr else genannt)),
              ("Teilzahlung übersehen", text(betrag=offen + bezahlt, raten=True)), ("Rechnung nur einmal", text(mal=1)), ("ein Wort zu viel", text(woerter=genau + 1))]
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
        prompt, pflicht, vorgaben, ref, falsch = ARTEN[name](random.Random(f"anweisungen3-{seed}-{name}"))
        tasks.append(Task(id=f"anweisungen/{name}", bereich="anweisungen", prompt=prompt, check=make_check(pflicht, vorgaben), reference=ref,
                          seed=seed, falsche=falsch))
    return tasks
