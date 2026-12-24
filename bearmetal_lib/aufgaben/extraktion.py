"""Bereich Extraktion (v5): Dokumente mit Verlauf, Widersprüchen und Rechenschritten in JSON überführen.

  bestellverlauf  sechs Mails, neueste oben: relative Änderungen, Streichungen, eine Mail wird nachträglich hinfällig
  feststand       zehn Angaben: fest, offen oder widerspruch; mit Berichtigungen von Berichtigungen und Klarstellungen
  sammelrechnung  14 Zeilen mit drei falschen Zeilensummen, zwei Steuersätze, Rabatte, Gutschrift, Skonto
  abgleich        Bestellung, zwei Lieferscheine und Rechnung vergleichen, mit Preistoleranz
Alle Namen und Firmen sind erfunden und kommen aus dem Seed.
Bewertung streng: Ein Dokument zählt nur, wenn alles stimmt; das Detail nennt die falschen Felder.
"""
import datetime
import json
import random
import re
from decimal import ROUND_HALF_UP, Decimal

from . import Task, extract_json, norm_text, same_number

MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember"]
VORNAMEN = ["Anna", "Jonas", "Mara", "Tobias", "Lena", "Felix", "Sophie", "Emil", "Clara", "Noah", "Ida", "Paul"]
NACHNAMEN = ["Keller", "Wirth", "Lenz", "Brandt", "Vogel", "Hartmann", "Sommer", "Krüger", "Albers", "Petersen"]
FIRMEN = ["Brenner & Söhne GmbH", "Nordlicht Bürobedarf KG", "Elbtal Technik GmbH", "Kranich Druckerei OHG",
          "Seewind Logistik GmbH", "Atlas Werkzeuge GmbH"]
ARTIKEL = ["Druckerpapier A4", "Toner schwarz XL", "Schreibtischlampe LED", "Ordner breit", "USB-C-Kabel 2 m",
           "Whiteboard 120x90", "Bürostuhl Comfort", "Monitorarm doppelt", "Kabelkanal 1 m", "Headset Pro",
           "Aktenschrank Stahl", "Dockingstation", "Rollcontainer", "Fußstütze", "Etiketten weiß", "Laminiergerät",
           "Aktenvernichter", "Garderobenständer"]
CENT = Decimal("0.01")


def de_datum(d) -> str:
    return f"{d.day}. {MONATE[d.month - 1]} {d.year}"


def euro(v) -> str:
    return f"{Decimal(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def runden(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def _person(rng):
    return f"{rng.choice(VORNAMEN)} {rng.choice(NACHNAMEN)}"


def _tag(rng):
    return datetime.date(2027, 1, 4) + datetime.timedelta(days=rng.randint(0, 300))


def _block(d) -> str:
    return "```json\n" + json.dumps(d, ensure_ascii=False) + "\n```"


def _liste(v):
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


# Jede Dokumentart liefert (Auftrag, Dokument, Lösung, prüfen(daten) -> [Fehler], [(Name, falsche Lösung)])

def bestellverlauf(rng):
    namen = rng.sample(ARTIKEL, 9)
    a_, b_, c_, d_, e_, f_, _, _, neu = namen
    preis = {a: Decimal(rng.randint(250, 14900)) / 100 for a in namen}
    m1 = {a: rng.randint(6, 40) for a in namen[:8]}
    a2, b2, n2 = m1[a_] + rng.randint(1, 9), m1[b_] + rng.randint(1, 9), 2 * rng.randint(2, 9)
    weniger, dazu = rng.randint(2, 4), rng.randint(2, 5)
    c_neu = preis[c_] - Decimal(rng.randint(20, 200)) / 100

    def stand(mail2=False, doppelt=True, f_wie_e=True, halb=True):
        """Bestellung nach allen Mails, mit wählbaren Lesefehlern."""
        m = dict(m1)
        if mail2:
            m.update({a_: a2, b_: b2})
        if doppelt:
            m[a_], m[c_] = 2 * m[a_], 2 * m[c_]
        del m[d_]
        m[b_] -= weniger
        m[e_] += dazu
        m[f_] = m[e_] if f_wie_e else m1[f_]
        m[neu] = n2 // 2 if halb else n2
        return m
    kunde, firma, sach = _person(rng), rng.choice(FIRMEN), _person(rng)
    t = _tag(rng)
    zeiten = [t + datetime.timedelta(days=i) for i in (0, 1, 3, 4, 6, 7)]

    def mische(x):
        rng.shuffle(x)
        return x
    zeilen = mische([f"  {q} × {a}" for a, q in m1.items()])
    preise = mische([f"  {a}: {euro(p)}" for a, p in preis.items()])
    zwei, drei = mische([a_, c_]), mische([d_, e_, f_])
    texte = [
        f"Hallo {sach},\n\nwir bestellen bitte:\n" + "\n".join(zeilen) + "\n\nEs gelten die Stückpreise aus Ihrer Liste:\n" + "\n".join(preise),
        "Guten Morgen,\n\nkleine Änderung zur Bestellung. " + " ".join(mische([f"Vom Artikel {a_} brauchen wir {a2} statt {m1[a_]} Stück.", f"Vom Artikel {b_} brauchen wir {b2} statt {m1[b_]} Stück.",
                                               f"Bitte zusätzlich {n2} × {neu}."])),
        f"Hallo {sach},\n\nvon {zwei[0]} und {zwei[1]} bitte doppelt so viele wie bisher. {drei[0]}, {drei[1]} und {drei[2]} streichen Sie bitte ganz.",
        f"Hallo,\n\nvon {b_} bitte {weniger} Stück weniger als zuletzt. {e_} nehmen wir doch, und zwar {dazu} Stück mehr als vor der Streichung.",
        f"Guten Tag,\n\nmeine Mail vom {de_datum(zeiten[1])} ist hinfällig. Behandeln Sie die Bestellung so, als hätte ich sie nie geschickt. Meine anderen Mails gelten "
        "weiter und beziehen sich auf den Stand ohne sie.",
        f"Hallo noch einmal,\n\n{neu} brauchen wir nun doch, aber nur halb so viele wie in der hinfälligen Mail. {f_} kommt auch wieder dazu, genauso viele Stück, wie jetzt "
        f"von {e_} bestellt sind. Wie telefonisch vereinbart, kostet {c_} jetzt {euro(c_neu)} je Stück, und das gilt für alle bestellten."]
    teile = [f"Von: {kunde}\nAn: {sach}, {firma}\nDatum: {de_datum(z)}\n\n{x}\n\nViele Grüße\n{kunde}" for z, x in zip(zeiten, texte)]
    doc = "\n\n-----Ursprüngliche Nachricht-----\n".join(reversed(teile))
    auftrag = ("Unten steht ein Mailverlauf zu einer Bestellung, die neueste Nachricht steht oben. Ermittle, was nach der letzten "
               "Nachricht bestellt ist. Felder:\n"
               '{"positionen": [{"artikel": "Name wie im Dokument", "menge": ganze Zahl}], "summe": Gesamtpreis in Euro als Zahl}')

    def loesung(m, c_preis=c_neu):
        p = {**preis, c_: c_preis}
        return {"positionen": [{"artikel": a, "menge": q} for a, q in m.items()], "summe": float(sum(p[a] * q for a, q in m.items()))}
    richtig = stand()
    soll = loesung(richtig)

    def pruefen(d):
        f = []
        pos = _liste(d.get("positionen"))
        got = sorted((norm_text(p.get("artikel")), str(p.get("menge"))) for p in pos)
        exp = sorted((norm_text(a), str(q)) for a, q in richtig.items())
        fremd = [g for g in got if not any(g[0] == e[0] and same_number(g[1], e[1]) for e in exp)]
        if len(got) != len(exp) or fremd or len({g[0] for g in got}) != len(got):
            f.append(f"positionen: erwartet {exp}, erhalten {got}")
        if not same_number(d.get("summe"), soll["summe"]):
            f.append(f"summe: erwartet {soll['summe']}, erhalten {d.get('summe')!r}")
        return f
    return auftrag, doc, soll, pruefen, [
        ("hinfällige Mail mitgezählt", loesung(stand(mail2=True))), ("Verdopplung übersehen", loesung(stand(doppelt=False))),
        ("alte Menge statt so viele wie", loesung(stand(f_wie_e=False)) if m1[f_] != richtig[f_] else loesung(stand(mail2=True))),
        ("ganze statt halbe Menge", loesung(stand(halb=False))), ("alter Preis", loesung(richtig, preis[c_]))]


def feststand(rng):
    t = _tag(rng)
    personen = rng.sample([f"{v} {n}" for v in VORNAMEN for n in NACHNAMEN], 6)
    lief = rng.sample(FIRMEN, 6)

    def drei(lo, hi, stufe):
        return [stufe * x for x in rng.sample(range(lo, hi), 3)]
    tage = [t + datetime.timedelta(days=x) for x in rng.sample(range(20, 60), 3)]
    schluss = [t + datetime.timedelta(days=x) for x in rng.sample(range(5, 19), 3)]
    zeigen = {d.isoformat(): de_datum(d) for d in tage + schluss}
    felder = {  # Feld: (Bezeichnung, Artikel, drei Werte, Art)
        "termin": ("Starttermin", "der", [d.isoformat() for d in tage], "text"),
        "beginn": ("Beginn", "der", rng.sample(["08:30", "09:00", "09:30", "10:00", "10:30", "13:00"], 3), "text"),
        "anmeldeschluss": ("Anmeldeschluss", "der", [d.isoformat() for d in schluss], "text"),
        "ort": ("Veranstaltungsort", "der", rng.sample(["Kiel", "Lübeck", "Husum", "Plön", "Itzehoe", "Rendsburg"], 3), "text"),
        "budget": ("Budget", "das", drei(8, 40, 500), "zahl"),
        "leitung": ("Projektleitung", "die", personen[:3], "text"),
        "moderation": ("Moderation", "die", personen[3:], "text"),
        "teilnehmer": ("Teilnehmerzahl", "die", drei(12, 80, 1), "zahl"),
        "lieferant": ("Lieferant", "der", lief[:3], "text"),
        "caterer": ("Caterer", "der", lief[3:], "text")}
    arten = ["einfach", "berichtigt", "zweimal", "zurueck", "ungeklaert", "wieder_offen", "neu_fest", "fehlt", "widerspruch", "entschieden"]
    rng.shuffle(arten)
    soll, erste, letzte, saetze = {}, {}, {}, []
    offen, streit = {"stand": "offen", "wert": None}, {"stand": "widerspruch", "wert": None}

    def z(feld, w):
        return f"{w:,}".replace(",", ".") + " €" if feld == "budget" else zeigen.get(w, str(w)) + (" Uhr" if feld == "beginn" else "")

    def berichtigung(name, w):
        return f"Berichtigung zu Punkt „{name}“: Richtig ist {w}, die frühere Angabe war falsch."
    for (feld, (name, der, w, _)), art in zip(felder.items(), arten):
        a, b, c = (z(feld, x) for x in w)
        Der = der.capitalize()
        vorjahr = re.sub(r"\b20\d\d$", lambda x: str(int(x.group()) - 1), a) if w[0] in zeigen else a

        def fest(i, w=w):
            return {"stand": "fest", "wert": w[i]}
        genannt = rng.choice([f"{name}: {a}.", f"Als {name} ist {a} eingetragen."])
        wieder = f"{Der} {name} ist wieder offen, die bisherige Angabe gilt nicht mehr."
        zwei = [f"Im Kurzprotokoll steht als {name}: {a}.", f"In der Einladung steht als {name}: {b}."]
        folge, s = {
            "einfach": ([genannt], fest(0)), "berichtigt": ([genannt, berichtigung(name, b)], fest(1)),
            "zweimal": ([genannt, berichtigung(name, b), f"Noch einmal zu Punkt „{name}“: Auch die Berichtigung stimmte nicht, richtig ist {c}."], fest(2)),
            "zurueck": ([genannt, berichtigung(name, b), f"Die Berichtigung zu Punkt „{name}“ war ein Irrtum, es gilt wieder die ursprüngliche Angabe."], fest(0)),
            "ungeklaert": ([f"{Der} {name} ist noch nicht geklärt, im Gespräch sind {a} und {b}."], offen), "wieder_offen": ([genannt, wieder], offen),
            "neu_fest": ([genannt, wieder, f"{Der} {name} steht jetzt endgültig fest: {c}."], fest(2)),
            "fehlt": ([f"Im Vorjahr war {der} {name} übrigens {vorjahr}."], offen), "widerspruch": (zwei, streit),
            "entschieden": ([*zwei, f"Zu Punkt „{name}“ gibt es zwei Angaben; die aus dem Kurzprotokoll ist die richtige."], fest(0))}[art]
        pos = sorted(rng.random() for _ in folge)
        saetze += list(zip(pos, folge))
        soll[feld], erste[feld] = s, fest(0)
        letzte[feld] = {"widerspruch": fest(1), "entschieden": fest(1), "zurueck": fest(1)}.get(art, s)
    fuell = ["Die Unterlagen liegen im Projektordner.", "Die Parkplätze werden vom Hausmeister reserviert.",
             "Für Rückfragen reicht eine kurze Nachricht.", "Die Technik wird am Vortag geprüft.",
             "Das nächste Treffen findet wie gewohnt online statt."]
    saetze += [(rng.random(), s) for s in rng.sample(fuell, 4)]
    text = [s for _, s in sorted(saetze)]
    doc = (f"Betreff: Stand Projekt {rng.choice(['Fachtag', 'Hausmesse', 'Sommerfest', 'Kundenforum'])}\n\nHallo zusammen,\n\n"
           + "\n".join(text) + f"\n\nGruß\n{_person(rng)}")
    auftrag = (
        "Lies die Projektmail und gib für jede der zehn Angaben den Stand und den Wert am Ende der Mail an.\n"
        '- "fest": Es steht fest, welcher Wert gilt. Ausdrückliche Berichtigungen und Klarstellungen zählen.\n'
        '- "offen": Die Angabe ist zuletzt als ungeklärt oder offen bezeichnet, oder es gibt für dieses Projekt keine. Angaben zum Vorjahr zählen nicht.\n'
        '- "widerspruch": Es stehen zwei verschiedene Werte da, und nirgends steht, welcher richtig ist.\n'
        "Nur bei \"fest\" steht ein Wert, sonst null. Felder:\n"
        '{"angaben": {"termin": {"stand": "…", "wert": "JJJJ-MM-TT"}, "beginn": {"stand": "…", "wert": "HH:MM"}, "anmeldeschluss": {"stand": "…", "wert": "JJJJ-MM-TT"}, '
        '"ort": {"stand": "…", "wert": "Text"}, "budget": {"stand": "…", "wert": Zahl in Euro}, "leitung": {"stand": "…", "wert": "Vorname Nachname"}, '
        '"moderation": {"stand": "…", "wert": "Vorname Nachname"}, "teilnehmer": {"stand": "…", "wert": Zahl}, "lieferant": {"stand": "…", "wert": "Firma"}, '
        '"caterer": {"stand": "…", "wert": "Firma"}}}\n'
        "Gemeint sind " + ", ".join(v[0] for v in list(felder.values())[:-1]) + " und Caterer.")

    def pruefen(d):
        ang = d.get("angaben") if isinstance(d.get("angaben"), dict) else d
        f = []
        for k, s in soll.items():
            g = ang.get(k) if isinstance(ang.get(k), dict) else {}
            w = g.get("wert")
            ok = norm_text(g.get("stand")) == s["stand"]
            if s["wert"] is None:
                ok = ok and (w is None or norm_text(w) in ("", "null"))
            else:
                ok = ok and (same_number(w, s["wert"]) if felder[k][3] == "zahl" else norm_text(w).removesuffix(" uhr") == norm_text(s["wert"]))
            if not ok:
                f.append(f"{k}: erwartet {s}, erhalten {ang.get(k)!r}")
        return f
    return auftrag, doc, {"angaben": soll}, pruefen, [
        ("immer der erste Wert", {"angaben": erste}), ("immer die letzte Zahl", {"angaben": letzte})]


def sammelrechnung(rng, seed):
    datum = _tag(rng)
    pos = []
    for i, a in enumerate(rng.sample(ARTIKEL, 14)):
        pos.append((a, rng.randint(3, 48), Decimal(rng.randint(199, 18990)) / 100, 7 if i < 5 else 19, rng.choice([0, 0, 5, 10, 12, 15])))
    rng.shuffle(pos)
    gs, gb = rng.choice([7, 19]), Decimal(rng.randint(1000, 9000)) / 100
    netz, sk, skt = rng.choice([30, 45]), rng.choice([2, 3]), rng.choice([10, 14])

    def zeile(p, rabatt=True):
        return runden(p[1] * p[2] * (100 - (p[4] if rabatt else 0)) / 100)
    gedruckt = [zeile(p) for p in pos]
    falsch = sorted(rng.sample(range(14), 3))
    for i, um in zip(falsch, rng.sample([Decimal("0.10"), Decimal("-0.90"), Decimal(9), Decimal(-10), Decimal("0.09")], 3)):
        gedruckt[i] += um

    def rechnen(gutschrift=True, rabatt=True, zeilen=None):
        netto = {7: Decimal(0), 19: Decimal(0)}
        for p, z in zip(pos, zeilen or [zeile(p, rabatt) for p in pos]):
            netto[p[3]] += z
        if gutschrift:
            netto[gs] -= gb
        st = {s: runden(netto[s] * s / 100) for s in netto}
        return netto, st, sum(netto.values()) + sum(st.values())

    def loesung(stimmt, zeilen_falsch=falsch, **kw):
        netto, st, brutto = rechnen(**kw)
        return {"falsche_zeilen": [i + 1 for i in zeilen_falsch], "netto_7": float(netto[7]), "netto_19": float(netto[19]), "steuer_7": float(st[7]),
                "steuer_19": float(st[19]), "brutto": float(brutto), "skontobetrag": float(runden(brutto * sk / 100)),
                "faellig": (datum + datetime.timedelta(days=netz)).isoformat(), "endsumme_stimmt": stimmt}
    stimmt = seed % 2 == 0
    endsumme = rechnen()[2] if stimmt else rechnen(zeilen=gedruckt)[2]
    seiten = []
    for i in range(0, 14, 5):
        z = [f"  {i + k + 1}. {a}: {m} Stück zu {euro(p)}, {s} % MwSt." + (f", {r} % Rabatt" if r else "") + f" = {euro(gedruckt[i + k])}"
             for k, (a, m, p, s, r) in enumerate(pos[i:i + 5])]
        seiten.append(f"Seite {i // 5 + 1} von 3\n" + "\n".join(z))
    doc = (f"{rng.choice(FIRMEN)}\nRechnung RE-{rng.randint(10000, 99999)} vom {de_datum(datum)}\n\n" + "\n\n".join(seiten)
           + f"\n\nGutschrift aus Reklamation: {euro(gb)} netto, {gs} % MwSt.\n\nEndsumme brutto: {euro(endsumme)}\n\n"
           f"Zahlbar innerhalb von {netz} Tagen ab Rechnungsdatum ohne Abzug. Bei Zahlung innerhalb von {skt} Tagen {sk} % Skonto auf "
           "die Bruttosumme.")
    auftrag = (
        "Rechne die Rechnung nach. Einzelpreise und Zeilensummen sind netto. Runde jede Zeile nach Abzug des Rabatts auf Cent, ziehe die Gutschrift vom "
        "Netto ihres Steuersatzes ab und runde die Steuer je Steuersatz einmal auf Cent (halbe Cent immer nach oben). Einige gedruckte Zeilensummen sind falsch; "
        "rechne mit den richtigen weiter. Felder:\n"
        '{"falsche_zeilen": [Nummern der Positionen mit falscher Zeilensumme], "netto_7": Zahl, "netto_19": Zahl, "steuer_7": Zahl, "steuer_19": Zahl, '
        '"brutto": selbst berechnete Bruttosumme, "skontobetrag": Skonto in Euro auf Cent gerundet, "faellig": "JJJJ-MM-TT" (letzter Tag ohne Abzug), '
        '"endsumme_stimmt": true, wenn die gedruckte Endsumme gleich der berechneten ist, sonst false}')
    soll = loesung(stimmt)

    def pruefen(d):
        f = []
        for k, v in soll.items():
            g = d.get(k)
            if isinstance(v, list):
                ok = isinstance(g, list) and sorted(str(x).rstrip(".") for x in g) == sorted(map(str, v))
            else:
                ok = (g is v) if isinstance(v, bool) else norm_text(g) == v if isinstance(v, str) else same_number(g, v, 0.006)
            if not ok:
                f.append(f"{k}: erwartet {v!r}, erhalten {g!r}")
        return f
    return auftrag, doc, soll, pruefen, [
        ("Endsumme falsch beurteilt", {**soll, "endsumme_stimmt": not stimmt}), ("gedruckte Zeilen übernommen", loesung(not stimmt, zeilen=gedruckt)),
        ("eine falsche Zeile übersehen", loesung(stimmt, zeilen_falsch=falsch[:2])),
        ("Gutschrift vergessen", loesung(stimmt, gutschrift=False)), ("Rabatt vergessen", loesung(stimmt, rabatt=False))]


def abgleich(rng):
    namen = rng.sample(ARTIKEL, 15)
    nr = [f"A-{n}" for n in rng.sample(range(1000, 9999), 15)]
    name = dict(zip(nr, namen))
    fremd = nr[14]
    best = {n: [12 * rng.randint(2, 9), Decimal(rng.randint(450, 9900)) / 100] for n in nr[:14]}
    lief = {n: v[0] for n, v in best.items()}
    rech = {n: list(v) for n, v in best.items()}
    fehlt, zuwenig, teurer, beides, falsch_berechnet, knapp, zuviel, karton = nr[:8]
    abw = [(fehlt, "fehlt"), (zuwenig, "menge"), (teurer, "preis"), (beides, "menge"), (beides, "preis"), (falsch_berechnet, "menge"), (zuviel, "menge"),
           (fremd, "nicht_bestellt")]
    del lief[fehlt]
    if rng.random() < 0.5:
        del rech[fehlt]
    lief[zuwenig] -= rng.randint(1, 5)
    rech[zuwenig][0] = rng.choice([lief[zuwenig], best[zuwenig][0]])
    rech[teurer][1] += Decimal(rng.randint(13, 90)) / 100
    lief[beides] += rng.randint(1, 5)
    rech[beides] = [lief[beides], rech[beides][1] - Decimal(rng.randint(13, 40)) / 100]
    rech[falsch_berechnet][0] += rng.choice([1, 2, 12])
    rech[knapp][1] += Decimal(rng.randint(3, 10)) / 100 * rng.choice([1, -1])  # innerhalb der Toleranz
    lief[zuviel] += rng.choice([1, 2, 12])
    lief[fremd] = rng.randint(3, 9)
    rech[fremd] = [lief[fremd], Decimal(rng.randint(450, 9900)) / 100]
    scheine = [{}, {}]
    for n, q in lief.items():  # die Hälfte kommt in zwei Lieferungen
        if n in (karton, zuviel, zuwenig) or rng.random() < 0.4:
            eins = rng.randint(1, q - 1)
            scheine[0][n], scheine[1][n] = eins, q - eins
        else:
            scheine[rng.random() < 0.4][n] = q

    def zeilen(d, fmt):
        z = [fmt(n, v) for n, v in d.items()]
        rng.shuffle(z)
        return "\n".join(z)

    def geliefert(n, q):
        k, rest = divmod(q, 12)
        if k and (n == karton or rng.random() < 0.5):
            return f"  {k} Karton à 12 Stück" + (f" und {rest} Stück" if rest else "") + f"  {name[n]} ({n})"
        return f"  {q} Stück  {name[n]} ({n})"
    doc = ("BESTELLUNG\n" + zeilen(best, lambda n, v: f"  {n}  {name[n]}: {v[0]} Stück zu {euro(v[1])}")
           + "\n\nLIEFERSCHEIN 1\n" + zeilen(scheine[0], geliefert) + "\n\nLIEFERSCHEIN 2\n" + zeilen(scheine[1], geliefert)
           + "\n\nRECHNUNG\n" + zeilen(rech, lambda n, v: f"  {n}: {v[0]} × {euro(v[1])} = {euro(v[0] * v[1])}"))
    auftrag = (
        "Vergleiche Bestellung, Lieferscheine und Rechnung und liste alle Abweichungen auf. Die Ware kam in zwei Lieferungen; es zählt, was beide zusammen "
        "ergeben. Arten:\n"
        '- "fehlt": bestellt, aber gar nicht geliefert (dann keine weitere Abweichung für diesen Artikel nennen)\n'
        '- "nicht_bestellt": geliefert, aber nicht bestellt (dann keine weitere nennen)\n'
        '- "menge": die gelieferte oder die berechnete Stückzahl weicht von der bestellten ab\n'
        '- "preis": der berechnete Stückpreis weicht um mehr als 0,10 € vom bestellten ab, nach oben oder unten\n'
        "Ein Artikel kann zugleich \"menge\" und \"preis\" haben, dann stehen dort zwei Einträge. Artikel ohne Abweichung nicht nennen. Felder:\n"
        '{"abweichungen": [{"artikel": "Artikelnummer", "art": "fehlt|nicht_bestellt|menge|preis"}]}')

    def loesung(paare):
        return {"abweichungen": [{"artikel": n, "art": a} for n, a in paare]}

    def pruefen(d):
        got = sorted((norm_text(x.get("artikel")), norm_text(x.get("art"))) for x in _liste(d.get("abweichungen")))
        exp = sorted((norm_text(n), a) for n, a in abw)
        return [] if got == exp else [f"zu viel: {[g for g in got if g not in exp]}, fehlt: {[e for e in exp if e not in got]}"
                                      + (", doppelte Einträge" if len(set(got)) != len(got) else "")]
    return auftrag, doc, loesung(abw), pruefen, [
        ("nur ein Lieferschein gelesen", loesung(abw + [(karton, "menge")])), ("Toleranz übersehen", loesung(abw + [(knapp, "preis")])),
        ("Rechnungsmenge nicht verglichen", loesung([x for x in abw if x[0] != falsch_berechnet])),
        ("nur eine Abweichung je Artikel", loesung([x for x in abw if x != (beides, "preis")]))]


ARTEN = {"bestellverlauf": bestellverlauf, "feststand": feststand, "sammelrechnung": sammelrechnung, "abgleich": abgleich}


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for name in profile["extraktion"]:
        rng = random.Random(f"extraktion5-{seed}-{name}")
        auftrag, doc, soll, pruefen, falsche = (ARTEN[name](rng, seed) if name == "sammelrechnung" else ARTEN[name](rng))
        prompt = (f"{auftrag}\n\nAntworte nur mit einem JSON-Objekt in einem ```json-Block, genau mit diesen Feldern.\n\n"
                  f"Dokument:\n\"\"\"\n{doc}\n\"\"\"")

        def check(answer, env, pruefen=pruefen):
            d = extract_json(answer)
            if d is None:
                return 0.0, "kein JSON-Objekt in der Antwort"
            f = pruefen(d)
            return (0.0, "; ".join(f)[:900]) if f else (1.0, "alles richtig")
        tasks.append(Task(id=f"extraktion/{name}", bereich="extraktion", prompt=prompt, check=check, reference=_block(soll),
                          seed=seed, falsche=[(n, _block(d)) for n, d in falsche]))
    return tasks
