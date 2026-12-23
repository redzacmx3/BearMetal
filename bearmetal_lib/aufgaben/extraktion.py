"""Bereich Extraktion (v4): Dokumente mit Verlauf, Widersprüchen und Rechenschritten in JSON überführen.

  bestellverlauf  vier Mails, neueste oben: Bestellung, Änderung, Streichung, teilweise Rücknahme der Streichung
  feststand       je Angabe fest, offen oder widerspruch; nur bei fest steht ein Wert
  sammelrechnung  zwei Steuersätze, Zeilenrabatte, Gutschrift, Skonto; stimmt die gedruckte Endsumme?
  abgleich        Bestellung, Lieferschein und Rechnung vergleichen, Abweichungen je Artikel nennen
Alle Namen und Firmen sind erfunden und kommen aus dem Seed.
Bewertung streng: Ein Dokument zählt nur, wenn alles stimmt; das Detail nennt die falschen Felder.
"""
import datetime
import json
import random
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
           "Aktenschrank Stahl", "Dockingstation"]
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
    namen = rng.sample(ARTIKEL, 6)
    preis = {a: Decimal(rng.randint(250, 14900)) / 100 for a in namen}
    m1 = {a: rng.randint(2, 40) for a in namen[:5]}
    a_, b_, c_, d_, _ = namen[:5]
    neu = namen[5]
    m2 = dict(m1)
    m2[a_] = m1[a_] + rng.randint(1, 9)
    m2[b_] = m1[b_] + rng.randint(1, 9)  # wird später gestrichen und kommt mit dieser Menge zurück
    m2[neu] = rng.randint(1, 12)
    m3 = {k: v for k, v in m2.items() if k not in (b_, c_, d_)}
    m4 = {**m3, b_: m2[b_], c_: m2[c_]}
    kunde, firma, sach = _person(rng), rng.choice(FIRMEN), _person(rng)
    t = _tag(rng)
    zeiten = [t + datetime.timedelta(days=i) for i in (0, 1, 3, 4)]
    zeilen = [f"  {q} × {a}" for a, q in m1.items()]
    rng.shuffle(zeilen)
    preise = [f"  {a}: {euro(p)}" for a, p in preis.items()]
    rng.shuffle(preise)
    zwei = [b_, c_]
    rng.shuffle(zwei)
    drei = [b_, c_, d_]
    rng.shuffle(drei)
    texte = [
        f"Hallo {sach},\n\nwir bestellen bitte:\n" + "\n".join(zeilen) + "\n\nEs gelten die Stückpreise aus Ihrer Liste:\n"
        + "\n".join(preise),
        f"Guten Morgen,\n\nkleine Änderung: Vom Artikel {a_} brauchen wir {m2[a_]} statt {m1[a_]} Stück, vom Artikel {b_} "
        f"{m2[b_]} statt {m1[b_]}. Außerdem bitte zusätzlich {m2[neu]} × {neu}.",
        f"Hallo {sach},\n\nunser Budget wurde gekürzt. Streichen Sie bitte {drei[0]}, {drei[1]} und {drei[2]} ganz aus der "
        "Bestellung. Der Rest bleibt.",
        f"Hallo noch einmal,\n\ndie Kürzung ist zum Teil zurückgenommen: {zwei[0]} und {zwei[1]} nehmen wir doch, in der Menge, die vor "
        f"der Streichung galt. Bei {d_} bleibt es bei der Streichung."]
    teile = [f"Von: {kunde}\nAn: {sach}, {firma}\nDatum: {de_datum(z)}\n\n{x}\n\nViele Grüße\n{kunde}"
             for z, x in zip(zeiten, texte)]
    doc = "\n\n-----Ursprüngliche Nachricht-----\n".join(reversed(teile))
    auftrag = ("Unten steht ein Mailverlauf zu einer Bestellung, die neueste Nachricht steht oben. Ermittle, was nach der letzten "
               "Nachricht bestellt ist. Felder:\n"
               '{"positionen": [{"artikel": "Name wie im Dokument", "menge": ganze Zahl}], "summe": Gesamtpreis in Euro als Zahl}')

    def loesung(m):
        return {"positionen": [{"artikel": a, "menge": q} for a, q in m.items()],
                "summe": float(sum(preis[a] * q for a, q in m.items()))}
    soll = loesung(m4)

    def pruefen(d):
        f = []
        pos = _liste(d.get("positionen"))
        got = sorted((norm_text(p.get("artikel")), str(p.get("menge"))) for p in pos)
        exp = sorted((norm_text(a), str(q)) for a, q in m4.items())
        fremd = [g for g in got if not any(g[0] == e[0] and same_number(g[1], e[1]) for e in exp)]
        if len(got) != len(exp) or fremd or len({g[0] for g in got}) != len(got):
            f.append(f"positionen: erwartet {exp}, erhalten {got}")
        if not same_number(d.get("summe"), soll["summe"]):
            f.append(f"summe: erwartet {soll['summe']}, erhalten {d.get('summe')!r}")
        return f
    return auftrag, doc, soll, pruefen, [
        ("Rücknahme übersehen", loesung(m3)), ("ursprüngliche statt letzter Menge", loesung({**m4, b_: m1[b_]})),
        ("alle Streichungen zurückgenommen", loesung({**m4, d_: m2[d_]}))]


def feststand(rng):
    t = _tag(rng)
    personen = rng.sample([f"{v} {n}" for v in VORNAMEN for n in NACHNAMEN], 3)
    orte = rng.sample(["Kiel", "Lübeck", "Husum", "Plön", "Itzehoe", "Rendsburg"], 3)
    lief = rng.sample(FIRMEN, 3)

    def drei(lo, hi, stufe):
        return [stufe * x for x in rng.sample(range(lo, hi), 3)]
    tage = [t + datetime.timedelta(days=x) for x in rng.sample(range(20, 90), 3)]
    felder = {  # Feld: (Bezeichnung, drei Werte, Anzeige, Art)
        "termin": ("Starttermin", [d.isoformat() for d in tage], {d.isoformat(): de_datum(d) for d in tage}, "text"),
        "ort": ("Veranstaltungsort", orte, {}, "text"),
        "budget": ("Budget", drei(8, 40, 500), None, "zahl"),
        "leitung": ("Projektleitung", personen, {}, "text"),
        "teilnehmer": ("Teilnehmerzahl", drei(12, 80, 1), {}, "zahl"),
        "lieferant": ("Lieferant", lief, {}, "text")}
    arten = ["einfach", "berichtigt", "berichtigt", rng.choice(["ungeklaert", "wieder_offen"]), "fehlt", "widerspruch"]
    rng.shuffle(arten)
    soll, erste, letzte, saetze = {}, {}, {}, []

    def z(feld, w):
        if feld == "budget":
            return f"{w:,}".replace(",", ".") + " €"
        return (felder[feld][2] or {}).get(w, str(w))
    for (feld, (name, w, _, _)), art in zip(felder.items(), arten):
        a, b = z(feld, w[0]), z(feld, w[1])
        pos = rng.random() * 0.5
        art_w = "die" if feld in ("leitung", "teilnehmer") else "der" if feld != "budget" else "das"
        Art = art_w.capitalize()
        fest = {"stand": "fest", "wert": w[0]}
        if art == "einfach":
            saetze.append((pos, rng.choice([f"{name}: {a}.", f"Als {name} ist {a} vereinbart."])))
        elif art == "berichtigt":
            saetze.append((pos, rng.choice([f"{name}: {a}.", f"Als {name} wurde {a} eingetragen."])))
            saetze.append((pos + 0.4, f"Berichtigung zu Punkt „{name}“: Richtig ist {b}, die frühere Angabe war falsch."))
            fest = {"stand": "fest", "wert": w[1]}
        elif art == "ungeklaert":
            saetze.append((pos, f"{Art} {name} ist noch nicht geklärt, im Gespräch sind {a} und {b}."))
            fest = {"stand": "offen", "wert": None}
        elif art == "wieder_offen":
            saetze.append((pos, f"{name}: {a}."))
            saetze.append((pos + 0.4, f"{Art} {name} ist wieder offen, die bisherige Angabe gilt nicht mehr. Ersatz gibt es noch nicht."))
            fest = {"stand": "offen", "wert": None}
        elif art == "widerspruch":
            saetze.append((pos, f"Im Kurzprotokoll steht als {name}: {a}."))
            saetze.append((pos + 0.3, f"In der Einladung steht als {name}: {b}."))
            fest = {"stand": "widerspruch", "wert": None}
        else:
            fest = {"stand": "offen", "wert": None}
        soll[feld] = fest
        erwaehnt = art != "fehlt"
        erste[feld] = {"stand": "fest", "wert": w[0]} if erwaehnt else fest
        letzte[feld] = {"stand": "fest", "wert": w[1]} if art == "widerspruch" else fest
    fuell = ["Die Unterlagen liegen im Projektordner.", "Die Parkplätze werden vom Hausmeister reserviert.",
             "Für Rückfragen reicht eine kurze Nachricht.", "Die Technik wird am Vortag geprüft.",
             "Das nächste Treffen findet wie gewohnt online statt."]
    saetze += [(rng.random(), s) for s in rng.sample(fuell, 4)]
    text = [s for _, s in sorted(saetze)]
    doc = (f"Betreff: Stand Projekt {rng.choice(['Fachtag', 'Hausmesse', 'Sommerfest', 'Kundenforum'])}\n\nHallo zusammen,\n\n"
           + "\n".join(text) + f"\n\nGruß\n{_person(rng)}")
    auftrag = (
        "Lies die Projektmail und gib für jede der sechs Angaben den Stand und den Wert an.\n"
        '- "fest": Der Wert ist genannt und wird nirgends in Frage gestellt, oder er wurde später ausdrücklich berichtigt (dann gilt der berichtigte Wert).\n'
        '- "offen": Die Angabe ist als ungeklärt oder wieder offen bezeichnet oder kommt gar nicht vor.\n'
        '- "widerspruch": Es stehen zwei verschiedene Werte da, und keiner ist als Berichtigung gekennzeichnet.\n'
        "Nur bei \"fest\" steht ein Wert, sonst null. Felder:\n"
        '{"angaben": {"termin": {"stand": "…", "wert": "JJJJ-MM-TT"}, "ort": {"stand": "…", "wert": "Text"}, '
        '"budget": {"stand": "…", "wert": Zahl in Euro}, "leitung": {"stand": "…", "wert": "Vorname Nachname"}, '
        '"teilnehmer": {"stand": "…", "wert": Zahl}, "lieferant": {"stand": "…", "wert": "Firma"}}}\n'
        "Gemeint sind Starttermin, Veranstaltungsort, Budget, Projektleitung, Teilnehmerzahl und Lieferant.")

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
                ok = ok and (same_number(w, s["wert"]) if felder[k][3] == "zahl" else norm_text(w) == norm_text(s["wert"]))
            if not ok:
                f.append(f"{k}: erwartet {s}, erhalten {ang.get(k)!r}")
        return f
    return auftrag, doc, {"angaben": soll}, pruefen, [
        ("immer der erste Wert", {"angaben": erste}), ("Widerspruch nicht erkannt", {"angaben": letzte})]


def sammelrechnung(rng, seed):
    datum = _tag(rng)
    pos = []
    for i, a in enumerate(rng.sample(ARTIKEL, 9)):
        pos.append((a, rng.randint(2, 30), Decimal(rng.randint(199, 18990)) / 100, 7 if i < 3 else 19,
                    rng.choice([0, 0, 5, 10, 15])))
    rng.shuffle(pos)
    gs, gb = rng.choice([7, 19]), Decimal(rng.randint(1000, 9000)) / 100
    netz, sk, skt = rng.choice([30, 45]), rng.choice([2, 3]), rng.choice([10, 14])

    def rechnen(gutschrift=True, rabatt=True):
        netto = {7: Decimal(0), 19: Decimal(0)}
        for _, m, p, s, r in pos:
            netto[s] += runden(m * p * (100 - (r if rabatt else 0)) / 100)
        if gutschrift:
            netto[gs] -= gb
        st = {s: runden(netto[s] * s / 100) for s in netto}
        brutto = sum(netto.values()) + sum(st.values())
        return netto, st, brutto

    def loesung(stimmt, **kw):
        netto, st, brutto = rechnen(**kw)
        return {"netto_7": float(netto[7]), "netto_19": float(netto[19]), "steuer_7": float(st[7]), "steuer_19": float(st[19]),
                "brutto": float(brutto), "skontobetrag": float(runden(brutto * sk / 100)),
                "faellig": (datum + datetime.timedelta(days=netz)).isoformat(), "endsumme_stimmt": stimmt}
    brutto = rechnen()[2]
    stimmt = seed % 2 == 0
    gedruckt = brutto if stimmt else rng.choice([rechnen(gutschrift=False)[2], brutto + Decimal(rng.choice([9, 90, 10])),
                                                 brutto - Decimal("0.90")])
    seiten, je = [], 3
    for i in range(0, 9, je):
        z = [f"  {i + k + 1}. {a}: {m} Stück zu {euro(p)}, {s} % MwSt." + (f", {r} % Rabatt" if r else "")
             for k, (a, m, p, s, r) in enumerate(pos[i:i + je])]
        seiten.append(f"Seite {i // je + 1} von 3\n" + "\n".join(z))
    doc = (f"{rng.choice(FIRMEN)}\nRechnung RE-{rng.randint(10000, 99999)} vom {de_datum(datum)}\n\n" + "\n\n".join(seiten)
           + f"\n\nGutschrift aus Reklamation: {euro(gb)} netto, {gs} % MwSt.\n\nEndsumme brutto: {euro(gedruckt)}\n\n"
           f"Zahlbar innerhalb von {netz} Tagen ab Rechnungsdatum ohne Abzug. Bei Zahlung innerhalb von {skt} Tagen {sk} % Skonto auf "
           "die Bruttosumme.")
    auftrag = (
        "Rechne die Rechnung nach. Einzelpreise sind netto. Runde jede Zeile nach Abzug des Rabatts auf Cent, ziehe die Gutschrift vom "
        "Netto ihres Steuersatzes ab und runde die Steuer je Steuersatz einmal auf Cent (halbe Cent immer nach oben). Felder:\n"
        '{"netto_7": Zahl, "netto_19": Zahl, "steuer_7": Zahl, "steuer_19": Zahl, "brutto": selbst berechnete Bruttosumme, '
        '"skontobetrag": Skonto in Euro auf Cent gerundet, "faellig": "JJJJ-MM-TT" (letzter Tag ohne Abzug), '
        '"endsumme_stimmt": true, wenn die gedruckte Endsumme gleich der berechneten ist, sonst false}')
    soll = loesung(stimmt)

    def pruefen(d):
        f = []
        for k, v in soll.items():
            g = d.get(k)
            ok = (g is v) if isinstance(v, bool) else norm_text(g) == v if isinstance(v, str) else same_number(g, v, 0.006)
            if not ok:
                f.append(f"{k}: erwartet {v!r}, erhalten {g!r}")
        return f
    return auftrag, doc, soll, pruefen, [
        ("gedruckte Endsumme nicht geprüft", {**soll, "endsumme_stimmt": not stimmt}),
        ("Gutschrift vergessen", loesung(stimmt, gutschrift=False)), ("Rabatt vergessen", loesung(stimmt, rabatt=False))]


def abgleich(rng):
    namen = rng.sample(ARTIKEL, 9)
    nr = [f"A-{n}" for n in rng.sample(range(1000, 9999), 9)]
    best = {n: [a, 10 * rng.randint(1, 9), Decimal(rng.randint(150, 9900)) / 100] for n, a in zip(nr[:8], namen)}
    lief = {n: v[1] for n, v in best.items()}
    rech = {n: [v[1], v[2]] for n, v in best.items()}
    fehlt, zuwenig, teurer, beides, falsch_berechnet, karton = nr[:6]
    abw = []
    del lief[fehlt]
    if rng.random() < 0.5:
        del rech[fehlt]
    abw.append((fehlt, "fehlt"))
    lief[zuwenig] -= rng.randint(1, 5)
    rech[zuwenig][0] = rng.choice([lief[zuwenig], best[zuwenig][1]])
    abw.append((zuwenig, "menge"))
    rech[teurer][1] += Decimal(rng.randint(5, 90)) / 100
    abw.append((teurer, "preis"))
    lief[beides] += rng.randint(1, 5)
    rech[beides] = [lief[beides], rech[beides][1] - Decimal(rng.randint(5, 40)) / 100]
    abw += [(beides, "menge"), (beides, "preis")]
    rech[falsch_berechnet][0] += rng.choice([1, 2, 10])
    abw.append((falsch_berechnet, "menge"))
    fremd = nr[8]
    lief[fremd] = rng.randint(1, 9)
    rech[fremd] = [lief[fremd], Decimal(rng.randint(150, 9900)) / 100]
    abw.append((fremd, "nicht_bestellt"))
    name = {n: a for n, a in zip(nr, namen)}

    def zeilen(d, fmt):
        z = [fmt(n, v) for n, v in d.items()]
        rng.shuffle(z)
        return "\n".join(z)
    doc = ("BESTELLUNG\n" + zeilen(best, lambda n, v: f"  {n}  {v[0]}: {v[1]} Stück zu {euro(v[2])}")
           + "\n\nLIEFERSCHEIN\n" + zeilen(lief, lambda n, q: f"  {q // 10} Karton à 10 Stück  {name[n]} ({n})" if n in (karton, nr[6])
                                           else f"  {q} Stück  {name[n]} ({n})")
           + "\n\nRECHNUNG\n" + zeilen(rech, lambda n, v: f"  {n}: {v[0]} × {euro(v[1])} = {euro(v[0] * v[1])}"))
    auftrag = (
        "Vergleiche Bestellung, Lieferschein und Rechnung und liste alle Abweichungen auf. Arten:\n"
        '- "fehlt": bestellt, aber nicht geliefert (dann keine weitere Abweichung für diesen Artikel nennen)\n'
        '- "nicht_bestellt": geliefert, aber nicht bestellt (dann keine weitere nennen)\n'
        '- "menge": die gelieferte oder die berechnete Stückzahl weicht von der bestellten ab\n'
        '- "preis": der berechnete Stückpreis weicht vom bestellten ab\n'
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
        ("Karton nicht umgerechnet", loesung(abw + [(karton, "menge")])),
        ("Rechnungsmenge nicht verglichen", loesung([x for x in abw if x[0] != falsch_berechnet])),
        ("nur eine Abweichung je Artikel", loesung([x for x in abw if x != (beides, "preis")]))]


ARTEN = {"bestellverlauf": bestellverlauf, "feststand": feststand, "sammelrechnung": sammelrechnung, "abgleich": abgleich}


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for name in profile["extraktion"]:
        rng = random.Random(f"extraktion4-{seed}-{name}")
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
