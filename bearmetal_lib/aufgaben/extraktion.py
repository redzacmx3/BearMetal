"""Bereich Extraktion: Alltagsdokumente in JSON überführen, mit kleinen Rechen- und Verständnisschritten.

Dokumentarten: Rechnung (Summen und Fälligkeit berechnen), Terminmail (Verschiebung im Nachtrag),
Lieferavis (Teillieferung, Gewicht), Adressänderung (Gültigkeitsdatum, Jahreswechsel).
Alle Namen und Firmen sind erfunden und werden aus dem Seed gewürfelt.
Ab v3: Jede Dokumentart hat ein Feld, das nur in etwa der Hälfte der Dokumente vorkommt (Lieferdatum, Videolink,
Zustelltermin, Telefon des Kunden); fehlt es, ist null richtig und ein erfundener Wert falsch. Die Hälfte der
Dokumente ist unordentlich wie im Alltag: Mailverlauf mit älterer Nachricht darunter, Signatur und Hinweistext,
Fußzeile mit Bankdaten und Registernummer, Werbezeile, harte Zeilenumbrüche und doppelte Leerzeichen.
Bewertung streng: ein Dokument zählt nur, wenn alle Felder stimmen; das Detail nennt die falschen Felder.
"""
import datetime
import random
import textwrap

from . import Task, extract_json, norm_text, same_number

MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember"]
TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
VORNAMEN = ["Anna", "Jonas", "Mara", "Tobias", "Lena", "Felix", "Sophie", "Emil", "Clara", "Noah", "Ida", "Paul",
            "Greta", "Lukas", "Hanna", "Moritz"]
NACHNAMEN = ["Keller", "Wirth", "Lenz", "Brandt", "Vogel", "Hartmann", "Sommer", "Krüger", "Albers", "Petersen",
             "Roth", "Fuchs", "Lorenz", "Jansen"]
FIRMEN = ["Brenner & Söhne GmbH", "Nordlicht Bürobedarf KG", "Elbtal Technik GmbH", "Kranich Druckerei OHG",
          "Seewind Logistik GmbH", "Grünfeld Gartenbau e. K.", "Atlas Werkzeuge GmbH"]
ARTIKEL = [("Druckerpapier A4, 500 Blatt", 4.89), ("Toner schwarz XL", 89.90), ("Schreibtischlampe LED", 34.50),
           ("Ordner breit, blau", 2.35), ("USB-C-Kabel 2 m", 9.99), ("Whiteboard 120x90", 129.00),
           ("Bürostuhl Comfort", 249.00), ("Monitorarm doppelt", 79.95), ("Kabelkanal 1 m", 6.40),
           ("Fachbuch Netzwerktechnik", 49.80)]
RAEUME = ["Elbe", "Weser", "Rhein", "Mosel", "Saale", "Spree"]
STRASSEN = ["Lindenweg", "Am Markt", "Hafenstraße", "Birkenallee", "Mühlenkamp", "Gartenstraße", "Uferweg"]
ORTE = [("24103", "Kiel"), ("20095", "Hamburg"), ("28195", "Bremen"), ("30159", "Hannover"), ("23552", "Lübeck"),
        ("18055", "Rostock"), ("26122", "Oldenburg")]


def de_datum(d: datetime.date, wochentag=False) -> str:
    s = f"{d.day}. {MONATE[d.month - 1]} {d.year}"
    return f"{TAGE[d.weekday()]}, {s}" if wochentag else s


def euro(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def person(rng, used):
    while True:
        n = f"{rng.choice(VORNAMEN)} {rng.choice(NACHNAMEN)}"
        if n not in used and n.split()[0] not in {u.split()[0] for u in used}:
            used.add(n)
            return n


# ---------- Dokumentarten ----------

def rechnung(rng, schwer=False):
    firma = rng.choice(FIRMEN)
    nr = f"RE-2026-{rng.randint(10000, 99999)}"
    datum = datetime.date(2026, 1, 1) + datetime.timedelta(days=rng.randint(0, 330))
    ziel = rng.choice([14, 30])
    if schwer:
        faellig = datetime.date(datum.year + (datum.month == 12), datum.month % 12 + 1, 15)
        zahlung = "Zahlbar ohne Abzug bis zum 15. des Folgemonats."
    else:
        faellig = datum + datetime.timedelta(days=ziel)
        zahlung = f"Zahlbar innerhalb von {ziel} Tagen ab Rechnungsdatum ohne Abzug."
    pos = rng.sample(ARTIKEL, rng.randint(2, 5))
    buch = next(a for a in ARTIKEL if a[0].startswith("Fachbuch"))
    if schwer and buch not in pos:
        pos[-1] = buch
    zeilen, netto = [], {19: 0, 7: 0}
    for i, (name, preis) in enumerate(pos, 1):
        menge = rng.randint(1, 12)
        satz = 7 if name.startswith("Fachbuch") else 19
        netto[satz] += round(menge * preis * 100)
        zeilen.append(f"{i:>2}  {name:<28} {menge:>3} x {euro(preis):>10}   {euro(menge * preis):>11}   {satz} %")
    gutschrift = ""
    if schwer and netto[19] > 0:
        g = round(netto[19] * rng.choice([0.05, 0.1, 0.15]))
        netto[19] -= g
        gutschrift = (f"\n    Gutschrift aus RE-2026-{rng.randint(10000, 99999)} (Reklamation)"
                      f"{euro(-g / 100):>22}   19 %")
    summe_netto = sum(netto.values())
    mwst = sum((v * s + 50) // 100 for s, v in netto.items())  # kaufmännisch gerundet, je Steuersatz
    lieferdatum = datum - datetime.timedelta(days=rng.randint(1, 6)) if rng.random() < 0.5 else None
    doc = f"""{firma}
Industriestraße {rng.randint(1, 90)} · {" ".join(rng.choice(ORTE))}

RECHNUNG {nr}
Rechnungsdatum: {de_datum(datum)}{f"{chr(10)}Lieferdatum: {de_datum(lieferdatum)}" if lieferdatum else ""}
Kundennummer: K-{rng.randint(10000, 99999)}     Ihre Bestellung: B-{rng.randint(100000, 999999)}

Pos Bezeichnung                  Menge  Einzelpreis       Gesamt   USt
{chr(10).join(zeilen)}{gutschrift}

Alle Preise netto zuzüglich gesetzlicher Umsatzsteuer.
{zahlung}
Bei Zahlung innerhalb von 7 Tagen gewähren wir 2 % Skonto."""
    soll = {
        "lieferant": ("text", firma),
        "rechnungsnummer": ("text", nr),
        "rechnungsdatum": ("text", datum.isoformat()),
        "faellig_am": ("text", faellig.isoformat()),
        "anzahl_positionen": ("num", len(pos)),
        "summe_netto": ("num", summe_netto / 100),
        "summe_brutto": ("num3", (summe_netto + mwst) / 100),
        "lieferdatum": ("text", lieferdatum.isoformat() if lieferdatum else None),
    }
    schema = ('{"lieferant": str, "rechnungsnummer": str, "rechnungsdatum": "JJJJ-MM-TT", '
              '"faellig_am": "JJJJ-MM-TT" (Datum, bis zu dem ohne Abzug zu zahlen ist), "anzahl_positionen": int (nur Artikelpositionen), '
              '"summe_netto": float, "summe_brutto": float (inkl. Umsatzsteuer, auf Cent gerundet), '
              '"lieferdatum": "JJJJ-MM-TT" oder null}')
    return doc, schema, soll


def terminmail(rng, schwer=False):
    used = set()
    absender = person(rng, used)
    leute = [person(rng, used) for _ in range(rng.randint(2, 4))]
    absage = person(rng, used)
    sent = datetime.date(2026, 1, 5) + datetime.timedelta(days=rng.randint(0, 300))
    while sent.weekday() > 4:
        sent += datetime.timedelta(days=1)
    termin = sent + datetime.timedelta(days=rng.randint(7, 14))
    while termin.weekday() > 3:
        termin += datetime.timedelta(days=1)
    std, minute = rng.choice([9, 10, 13, 14, 15]), rng.choice([0, 30])
    raum = rng.choice(RAEUME)
    dauer = rng.choice([(60, "eine Stunde"), (90, "anderthalb Stunden"), (45, "eine Dreiviertelstunde"),
                        (120, "zwei Stunden")])
    aenderungen = rng.sample(["tag", "zeit", "raum"], rng.randint(1, 2))
    nachtrag = []
    f_termin, f_std, f_min, f_raum = termin, std, minute, raum
    if "tag" in aenderungen:
        n = rng.randint(1, 2)
        f_termin = termin + datetime.timedelta(days=n)
        nachtrag.append(f"Wir müssen den Termin um {'einen Tag' if n == 1 else 'zwei Tage'} nach hinten schieben.")
    if "zeit" in aenderungen:
        delta = rng.choice([30, 60, -30])
        t = std * 60 + minute + delta
        f_std, f_min = divmod(t, 60)
        nachtrag.append({30: "Wir fangen eine halbe Stunde später an.", 60: "Wir starten eine Stunde später.",
                         -30: "Bitte schon eine halbe Stunde früher kommen."}[delta])
    if "raum" in aenderungen:
        f_raum = rng.choice([r for r in RAEUME if r != raum])
        nachtrag.append(f"Der Raum {raum} ist belegt, wir weichen in den Raum {f_raum} aus.")
    video = f"https://meet.example.org/{rng.choice(['proj', 'team', 'plan'])}-{rng.randint(1000, 9999)}" \
        if rng.random() < 0.5 else None
    video_satz = f" Wer nicht vor Ort sein kann, wählt sich über {video} ein." if video else ""
    teil = leute + [absender]
    nachtrag2 = []
    if schwer:
        if "zeit" in aenderungen:
            nachtrag2.append("Die Uhrzeit bleibt doch wie ursprünglich geplant.")
            f_std, f_min = std, minute
        elif "raum" in aenderungen:
            nachtrag2.append(f"Der Raum {raum} ist doch frei, wir bleiben also dort.")
            f_raum = raum
        else:
            nachtrag2.append("Wir müssen leider noch einen weiteren Tag nach hinten schieben.")
            f_termin += datetime.timedelta(days=1)
        if rng.random() < 0.5:
            nachtrag2.append(f"{absage.split()[0]} kann nun doch teilnehmen.")
            teil.append(absage)
        else:
            weg = leute[0]
            nachtrag2.append(f"{weg.split()[0]} muss leider absagen.")
            teil.remove(weg)
    zusatz = f"\n\nNachtrag 2: {' '.join(nachtrag2)}" if nachtrag2 else ""
    doc = f"""Von: {absender}
Datum: {de_datum(sent, True)}
Betreff: Abstimmung Projektplanung

Hallo zusammen,

wie besprochen treffen wir uns am {de_datum(termin, True)} um {std}:{minute:02d} Uhr im Raum {raum}.
Dabei sind {", ".join(leute[:-1])} und {leute[-1]}, und ich bin natürlich auch da. {absage.split()[0]} \
({absage}) hat leider abgesagt. Geplant ist {dauer[1]}.{video_satz}

Nachtrag: {" ".join(nachtrag)} Alles andere bleibt wie besprochen.{zusatz}

Viele Grüße
{absender.split()[0]}"""
    soll = {
        "datum": ("text", f_termin.isoformat()),
        "uhrzeit": ("zeit", f"{f_std:02d}:{f_min:02d}"),
        "ort": ("ort", f"Raum {f_raum}"),
        "teilnehmer": ("liste", sorted(teil)),
        "dauer_minuten": ("num", dauer[0]),
        "videolink": ("text", video),
    }
    schema = ('{"datum": "JJJJ-MM-TT", "uhrzeit": "HH:MM", "ort": str, '
              '"teilnehmer": [vollständige Namen aller Teilnehmenden inkl. Absender, alphabetisch], '
              '"dauer_minuten": int, "videolink": str oder null} – maßgeblich ist der endgültige Stand nach allen '
              'Nachträgen')
    return doc, schema, soll


def lieferavis(rng, schwer=False):
    bestellnr = f"{rng.randint(4000000, 4999999)}"
    pos = rng.sample(ARTIKEL, rng.randint(3, 6))
    items = []
    for name, _ in pos:
        items.append({"nr": f"A-{rng.randint(10000, 99999)}", "name": name, "menge": rng.randint(1, 10),
                      "kg": rng.choice([0.25, 0.4, 1.2, 2.5, 3.75, 0.08, 6.1])})
    fehlt = rng.choice(items)
    rest = [i for i in items if i is not fehlt]
    kandidaten = [i for i in rest if i["menge"] > 1]
    teile = rng.sample(kandidaten, min(len(kandidaten), 2 if schwer else 1))
    geliefert = {i["nr"]: i["menge"] for i in items}
    geliefert[fehlt["nr"]] = 0
    hinweise = [f"Artikel {fehlt['nr']} ({fehlt['name']}) ist derzeit nicht lieferbar und folgt separat."]
    for teil in teile:
        n = rng.randint(1, teil["menge"] - 1)
        geliefert[teil["nr"]] = n
        hinweise.append(f"Von Artikel {teil['nr']} können wir zunächst nur {n} statt {teil['menge']} Stück senden, "
                        "der Rest folgt.")
    zustellung = datetime.date(2026, 1, 5) + datetime.timedelta(days=rng.randint(0, 340)) if rng.random() < 0.5 else None
    tabelle = "\n".join(f"{i['nr']}  {i['name']:<28} bestellt: {i['menge']:>2} Stk.  Gewicht je Stk.: "
                        f"{str(i['kg']).replace('.', ',')} kg" for i in items)
    doc = f"""{rng.choice(FIRMEN)} · Versandabteilung

Lieferavis zu Ihrer Bestellung {bestellnr}
Sendungsnummer: {rng.randint(10 ** 11, 10 ** 12 - 1)}{f"{chr(10)}Voraussichtliche Zustellung: {de_datum(zustellung, True)}" if zustellung else ""}

{tabelle}

Hinweise zur Lieferung:
{chr(10).join("- " + h for h in hinweise)}
Alle übrigen Positionen werden vollständig geliefert."""
    gewicht = sum(geliefert[i["nr"]] * i["kg"] for i in items)
    soll = {
        "bestellnummer": ("text", bestellnr),
        "gelieferte_artikel": ("liste", sorted(n for n, m in geliefert.items() if m > 0)),
        "offene_artikel": ("liste", sorted(i["nr"] for i in items if geliefert[i["nr"]] < i["menge"])),
        "gesamtgewicht_kg": ("num", round(gewicht, 2)),
        "zustelltermin": ("text", zustellung.isoformat() if zustellung else None),
    }
    schema = ('{"bestellnummer": str, "gelieferte_artikel": [Artikelnummern, von denen jetzt mindestens ein Stück '
              'kommt], "offene_artikel": [Artikelnummern, von denen noch etwas nachgeliefert wird], '
              '"gesamtgewicht_kg": float (Gewicht dieser Sendung), "zustelltermin": "JJJJ-MM-TT" oder null}')
    return doc, schema, soll


def adressaenderung(rng, schwer=False):
    used = set()
    kunde = person(rng, used)
    knr = f"{rng.randint(100, 999)}-{rng.randint(10000, 99999)}"
    sent = (datetime.date(2026, 12, rng.randint(1, 20)) if schwer
            else datetime.date(2026, 1, 1) + datetime.timedelta(days=rng.randint(0, 360)))
    ab = sent + datetime.timedelta(days=rng.randint(14, 75))
    ab = ab.replace(day=1) if rng.random() < 0.5 else ab
    if ab <= sent:
        ab = (ab.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
    alt_ort, neu_ort = rng.sample(ORTE, 2)
    alt = f"{rng.choice(STRASSEN)} {rng.randint(1, 60)}"
    strasse, nr = rng.choice(STRASSEN), rng.randint(1, 60)
    neu = f"{strasse} {nr}{rng.choice(['', 'a', 'b'])}"
    neu_text, ps = neu, ""
    if schwer:
        falsch = nr + rng.choice([1, 2, 10])
        neu_text = f"{strasse} {falsch}"
        ps = f"\n\nPS: Die neue Hausnummer ist natürlich {neu.split()[-1]}, nicht {falsch} – Tippfehler, Entschuldigung."
    rechnung_nr = f"RE-{rng.randint(10000, 99999)}"
    tel = f"0{rng.choice(['431', '40', '421', '511'])}/{rng.randint(100000, 9999999)}" if rng.random() < 0.5 else None
    tel_satz = f" Für Rückfragen erreichen Sie mich unter {tel}." if tel else ""
    ab_text = f"dem {ab.day}. {MONATE[ab.month - 1]}"
    doc = f"""Gesendet: {de_datum(sent)}
Von: {kunde}

Guten Tag,

wir ziehen um und ich wollte rechtzeitig Bescheid geben. Meine Kundennummer ist {knr}, \
die letzte Rechnung hatte die Nummer {rechnung_nr}. Bis zum Umzug bitte noch an die alte Adresse \
{alt}, {alt_ort[0]} {alt_ort[1]} schicken. Ab {ab_text} gilt dann die neue Anschrift: {neu_text} in \
{neu_ort[1]}, Postleitzahl {neu_ort[0]}.{tel_satz}

Danke und freundliche Grüße
{kunde}{ps}"""
    soll = {
        "kundennummer": ("text", knr),
        "neue_strasse": ("text", neu),
        "neue_plz": ("text", neu_ort[0]),
        "neue_stadt": ("text", neu_ort[1]),
        "gueltig_ab": ("text", ab.isoformat()),
        "alte_plz": ("text", alt_ort[0]),
        "telefon": ("tel", tel),
    }
    schema = ('{"kundennummer": str, "neue_strasse": str (Straße und Hausnummer), "neue_plz": str, '
              '"neue_stadt": str, "gueltig_ab": "JJJJ-MM-TT", "alte_plz": str, '
              '"telefon": str oder null (Telefonnummer des Kunden)}')
    return doc, schema, soll


ARTEN = [rechnung, terminmail, lieferavis, adressaenderung]


# ---------- Alltagsdreck ----------

def _umbrechen(doc, rng):
    """Lange Fließtextzeilen hart umbrechen wie in weitergeleiteten Mails; Tabellenzeilen bleiben."""
    out = []
    for z in doc.split("\n"):
        if len(z) > 70 and "  " not in z:
            out += textwrap.wrap(z, rng.randint(58, 72), break_long_words=False, break_on_hyphens=False)
        else:
            out.append(z)
    return "\n".join(out)


def _leerzeichen(doc, rng):
    return "\n".join((z.replace(", ", ",  ", 1) if rng.random() < 0.3 else z) + (" " if rng.random() < 0.2 else "")
                     for z in doc.split("\n"))


def verschmutze(doc, art, rng):
    """Unordentliche Fassung: Ablenkungen mit eigenen Zahlen, Daten und Namen, aber kein Widerspruch zur Antwort."""
    alt = datetime.date(2025, 1, 1) + datetime.timedelta(days=rng.randint(0, 300))
    hotline = f"0800 {rng.randint(100000, 999999)}"
    if art == "rechnung":
        doc = ("Seite 1 von 1\n\n" + doc
               + f"\n\nNur diesen Monat: {rng.choice([5, 10, 15])} % Rabatt auf alle Ordner bis zum {de_datum(alt.replace(year=2027))}."
               + f"\n\n{rng.choice(FIRMEN)} · Geschäftsführer: {rng.choice(VORNAMEN)} {rng.choice(NACHNAMEN)} · "
               f"Amtsgericht Kiel HRB {rng.randint(1000, 99999)}\nUSt-IdNr. DE{rng.randint(10 ** 8, 10 ** 9 - 1)} · "
               f"IBAN DE{rng.randint(10 ** 19, 10 ** 20 - 1)} · Service-Hotline {hotline}")
    elif art == "lieferavis":
        doc = (_umbrechen(doc, rng) + f"\n\nFragen zur Sendung? Hotline {hotline} (Mo–Fr 8–18 Uhr). "
               f"Retouren bitte innerhalb von 14 Tagen anmelden.\nDiese Nachricht wurde automatisch erstellt.")
    else:
        zitat = {
            "terminmail": [f"Hallo {rng.choice(VORNAMEN)},", "können wir uns zur Projektplanung abstimmen?",
                           f"Mein Vorschlag wäre der {de_datum(alt)} um {rng.choice([8, 11, 16])}:00 Uhr im Raum "
                           f"{rng.choice(RAEUME)}.", "Gruß"],
            "adressaenderung": ["Sehr geehrte Kundin, sehr geehrter Kunde,",
                                f"vielen Dank für Ihre Bestellung vom {de_datum(alt)}.",
                                f"Bei Fragen erreichen Sie unseren Kundenservice unter {hotline}.",
                                "Ihr Serviceteam"],
        }[art]
        doc = (_umbrechen(doc, rng) + "\n\n-- \nGesendet von unterwegs. Diese E-Mail kann vertrauliche Informationen "
               "enthalten. Wenn Sie nicht der richtige Empfänger sind, informieren Sie bitte den Absender."
               f"\n\n-----Ursprüngliche Nachricht-----\nGesendet: {de_datum(alt, True)}\n"
               + "\n".join("> " + z for z in zitat))
    return _leerzeichen(doc, rng)


# ---------- Prüfung ----------

LEER = {"", "null", "none", "unbekannt", "nicht bekannt", "nicht angegeben", "keine angabe", "-", "n/a"}


def _same(kind, got, exp) -> bool:
    if exp is None:
        return got is None or norm_text(got) in LEER
    if kind == "tel":
        return "".join(c for c in str(got) if c.isdigit()) == "".join(c for c in exp if c.isdigit())
    if kind == "num":
        return same_number(got, exp)
    if kind == "num3":
        return same_number(got, exp, tol=0.031)
    if kind == "zeit":
        try:
            h, m = str(got).strip().split(":")[:2]
            return f"{int(h):02d}:{int(m):02d}" == exp
        except ValueError:
            return False
    if kind == "ort":
        g = norm_text(got)
        return g == norm_text(exp) or g == norm_text(exp.split()[-1])
    if kind == "liste":
        return isinstance(got, list) and sorted(map(norm_text, got)) == sorted(map(norm_text, exp))
    return norm_text(got) == norm_text(exp)


def make_check(soll):
    def check(answer, env):
        data = extract_json(answer)
        if data is None:
            return 0.0, "kein JSON-Objekt in der Antwort"
        wrong = [f"{k}: {'steht nicht im Dokument, erfunden' if exp is None else f'erwartet {exp!r}, erhalten'} "
                 f"{data.get(k)!r}" for k, (kind, exp) in soll.items() if not _same(kind, data.get(k), exp)]
        if not wrong:
            return 1.0, "alle Felder richtig"
        # streng (ab v2): ein Dokument mit falschem Feld ist im Alltag unbrauchbar
        return 0.0, f"{len(soll) - len(wrong)}/{len(soll)} Felder richtig; " + "; ".join(wrong)[:600]
    return check


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for i in range(profile["extraktion"]):
        art = ARTEN[i % len(ARTEN)]
        schwer = (i % 2 == 1) if i < len(ARTEN) else (i % 2 == 0)
        rng = random.Random(f"extraktion-{seed}-{i}")
        doc, schema, soll = art(rng, schwer)
        unordentlich = (i // 2) % 2 == 1
        if unordentlich:
            doc = verschmutze(doc, art.__name__, random.Random(f"extraktion-dreck-{seed}-{i}"))
        prompt = ("Extrahiere die folgenden Angaben aus dem Dokument. Antworte nur mit einem JSON-Objekt in einem "
                  f"```json-Block, genau mit diesen Feldern:\n{schema}\n\nFehlt eine Angabe im Dokument, setze null; "
                  f"erfinde nichts.\n\nDokument:\n\"\"\"\n{doc}\n\"\"\"")
        ref = {k: v for k, (_, v) in soll.items()}
        import json
        tasks.append(Task(id=f"extraktion/{art.__name__}-{i // len(ARTEN) + 1}", bereich="extraktion",
                          prompt=prompt, check=make_check(soll),
                          reference=f"```json\n{json.dumps(ref, ensure_ascii=False)}\n```", seed=seed,
                          meta={"felder": len(soll), "schwer": schwer, "unordentlich": unordentlich}))
    return tasks
