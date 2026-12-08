"""Bereich Anweisungen: Alltagstexte mit prüfbaren Formvorgaben (ähnlich IFEval, aber deutsche Büro-Texte).

Jede Aufgabe ist ein Schreibauftrag (Kundenmail, interne Ankündigung, Protokoll, Produkttext, Terminbestätigung)
mit Fakten und 3 bis 5 Vorgaben aus verschiedenen Gruppen:
  Struktur  genau N Aufzählungspunkte | genau N Absätze | Tabelle mit 3 Spalten und N Zeilen
  Länge     höchstens W Wörter | kein Satz länger als 15 Wörter
  Inhalt    bestimmte Begriffe müssen vorkommen (immer), dazu manchmal ein verbotenes Wort
  Rahmen    feste Anrede und Grußformel | Betreffzeile | keine Ausrufezeichen | kein Markdown
  Datum     alle Daten als TT.MM.JJJJ
Punkte: Anteil eingehaltener Vorgaben. Fehlt der Inhalt (Pflichtbegriffe), gibt es 0, damit eine leere oder
ausweichende Antwort nicht über die Formvorgaben Punkte sammelt.
"""
import datetime
import random
import re

from . import Task

MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember"]
VORNAMEN = ["Anna", "Jonas", "Mara", "Tobias", "Lena", "Felix", "Sophie", "Emil", "Clara", "Paul", "Greta", "Lukas"]
NACHNAMEN = ["Keller", "Wirth", "Lenz", "Brandt", "Vogel", "Hartmann", "Sommer", "Krüger", "Albers", "Petersen"]
ARTIKEL = ["Bürostuhl Comfort", "Monitorarm doppelt", "Schreibtischlampe LED", "Whiteboard 120x90",
           "Aktenschrank Stahl", "Headset Pro", "Dockingstation USB-C"]
SYSTEME = ["Warenwirtschaft", "Mailserver", "VPN-Zugang", "Zeiterfassung", "Druckserver"]
PROJEKTE = ["Lagerumbau", "Kundenportal", "Umzug Nord", "Inventur 2027", "Webshop-Relaunch"]
AUFGABEN = ["Angebote einholen", "Zeitplan abstimmen", "Budget prüfen", "Testlauf vorbereiten",
            "Schulung organisieren", "Daten bereinigen"]
VERBOTE = ["leider", "Entschuldigung", "Problem", "dringend", "sofort"]
LANG_DATUM = re.compile(r"\b\d{1,2}\.\s*(" + "|".join(MONATE) + r")\b", re.I)
ISO_DATUM = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
KURZ_DATUM = re.compile(r"\b\d{2}\.\d{2}\.\d{4}\b")


def lang(d):
    return f"{d.day}. {MONATE[d.month - 1]} {d.year}"


def kurz(d):
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


def _datum(rng):
    return datetime.date(2027, 1, 1) + datetime.timedelta(days=rng.randint(0, 330))


def _person(rng):
    return rng.choice(VORNAMEN), rng.choice(NACHNAMEN)


# ---------- Themen ----------
# Jedes Thema liefert: Auftrag, Faktenzeilen für den Prompt, Sätze für die Referenz (mit {d0}, {d1} … für Daten),
# Daten, Pflichtbegriffe, Anrede/Gruß (oder None), Tabelle (Kopf, Zeilen) oder None.

def t_lieferung(rng):
    g, nn = rng.choice(["Frau", "Herr"]), rng.choice(NACHNAMEN)
    nr = f"B-{rng.randint(10000, 99999)}"
    pos = rng.sample(ARTIKEL, rng.randint(2, 3))
    d = sorted(_datum(rng) for _ in pos)
    tel = f"0431 {rng.randint(100000, 999999)}"
    absender = " ".join(_person(rng))
    return {
        "auftrag": f"eine E-Mail an {g} {nn}, dass sich ihre Bestellung verzögert",
        "fakten": [f"Bestellnummer {nr}", "Grund: Unser Zulieferer hat Material zu spät geliefert"]
                  + [f"{a}: neuer Liefertermin {lang(x)}" for a, x in zip(pos, d)]
                  + [f"Rückfragen unter {tel}", f"Absender: {absender}"],
        "saetze": [f"Ihre Bestellung {nr} verschiebt sich.", "Unser Zulieferer hat Material zu spät geliefert."]
                  + [f"Neuer Liefertermin für {a} ist der {{d{i}}}." for i, a in enumerate(pos)]
                  + [f"Rückfragen beantworten wir gern unter {tel}."],
        "daten": d, "begriffe": [nr, "Liefertermin"], "betreff": f"Neuer Liefertermin für Bestellung {nr}",
        "anrede": f"Sehr geehrte{'r' if g == 'Herr' else ''} {g} {nn},", "gruss": ["Mit freundlichen Grüßen", absender],
        "tabelle": (["Artikel", "Bestellnummer", "Liefertermin"], [[a, nr, f"{{d{i}}}"] for i, a in enumerate(pos)]),
    }


def t_wartung(rng):
    syst = rng.sample(SYSTEME, rng.randint(2, 3))
    d = _datum(rng)
    zeiten = [(h, h + rng.randint(1, 3)) for h in sorted(rng.sample(range(6, 20), len(syst)))]
    v, n = _person(rng)
    return {
        "auftrag": "eine kurze interne Ankündigung an alle Mitarbeitenden über geplante Wartungsarbeiten",
        "fakten": [f"Datum: {lang(d)}"] + [f"{s}: nicht erreichbar von {a} bis {b} Uhr" for s, (a, b) in zip(syst, zeiten)]
                  + [f"Ansprechpartner: {v} {n}, IT", "Bitte vorher Arbeit speichern"],
        "saetze": ["Am {d0} finden Wartungsarbeiten statt."]
                  + [f"{s} ist von {a} bis {b} Uhr nicht erreichbar." for s, (a, b) in zip(syst, zeiten)]
                  + ["Bitte speichert eure Arbeit vorher.", f"Ansprechpartner ist {v} {n} aus der IT."],
        "daten": [d], "begriffe": [syst[0], "Ansprechpartner"], "betreff": "Wartungsarbeiten am {d0}",
        "anrede": "Hallo zusammen,", "gruss": ["Viele Grüße", f"{v} {n}"],
        "tabelle": (["System", "Datum", "Zeitraum"], [[s, "{d0}", f"{a} bis {b} Uhr"] for s, (a, b) in zip(syst, zeiten)]),
    }


def t_protokoll(rng):
    p = rng.choice(PROJEKTE)
    auf = rng.sample(AUFGABEN, 3)
    wer = [" ".join(_person(rng)) for _ in auf]
    d = sorted(_datum(rng) for _ in auf)
    return {
        "auftrag": f"ein kurzes Ergebnisprotokoll der Besprechung zum Projekt {p}",
        "fakten": [f"Projekt: {p}"] + [f"Aufgabe: {a}, verantwortlich {w}, Frist {lang(x)}" for a, w, x in zip(auf, wer, d)],
        "saetze": [f"Im Projekt {p} wurden drei Aufgaben vergeben."]
                  + [f"{a} übernimmt {w}, Frist ist der {{d{i}}}." for i, (a, w) in enumerate(zip(auf, wer))],
        "daten": d, "begriffe": [p, "Frist"], "betreff": f"Protokoll {p}", "anrede": None, "gruss": None,
        "tabelle": (["Aufgabe", "Verantwortlich", "Frist"], [[a, w, f"{{d{i}}}"] for i, (a, w) in enumerate(zip(auf, wer))]),
    }


def t_produkt(rng):
    a = rng.choice(ARTIKEL)
    preis = f"{rng.randint(39, 499)},{rng.choice(['00', '50', '90', '95'])} €"
    merk = rng.sample(["fünf Jahre Garantie", "Lieferung in drei Werktagen", "werkzeuglose Montage",
                       "geprüft nach Arbeitsschutznorm", "Rücknahme der Verpackung", "Ersatzteile zehn Jahre verfügbar"], 3)
    return {
        "auftrag": f"einen kurzen Produkttext für den Onlineshop zum Artikel „{a}“",
        "fakten": [f"Artikel: {a}", f"Preis: {preis} netto"] + [f"Merkmal: {m}" for m in merk],
        "saetze": [f"Der {a} kostet {preis} netto."] + [f"Sie erhalten {m}." for m in merk],
        "daten": [], "begriffe": [a.split()[0], "netto"], "betreff": f"Produkttext {a}", "anrede": None, "gruss": None, "tabelle": None,
    }


def t_termin(rng):
    g, nn = rng.choice(["Frau", "Herr"]), rng.choice(NACHNAMEN)
    d = _datum(rng)
    h = rng.randint(7, 15)
    tech = " ".join(_person(rng))
    dauer = rng.choice(["eine Stunde", "zwei Stunden", "einen halben Tag"])
    absender = " ".join(_person(rng))
    return {
        "auftrag": f"eine Terminbestätigung an {g} {nn} für den Besuch eines Technikers",
        "fakten": [f"Termin: {lang(d)}, {h}:00 Uhr", f"Techniker: {tech}", f"Dauer: etwa {dauer}",
                   "Zugang zum Heizungsraum muss frei sein", f"Absender: {absender}, Kundendienst"],
        "saetze": [f"Wir bestätigen Ihren Termin am {{d0}} um {h}:00 Uhr.", f"Es kommt unser Techniker {tech}.",
                   f"Der Einsatz dauert etwa {dauer}.", "Bitte halten Sie den Heizungsraum frei zugänglich."],
        "daten": [d], "begriffe": [tech.split()[-1], "Termin"], "betreff": "Bestätigung Ihres Technikertermins",
        "anrede": f"Sehr geehrte{'r' if g == 'Herr' else ''} {g} {nn},", "gruss": ["Mit freundlichen Grüßen", absender],
        "tabelle": None,
    }


THEMEN = [t_lieferung, t_wartung, t_protokoll, t_produkt, t_termin]


# ---------- Vorgaben: (Text für den Prompt, Prüffunktion(text) -> bool) ----------

def _zeilen(t):
    return [z.rstrip() for z in t.strip().splitlines()]


def _bullets(t):
    return [z for z in _zeilen(t) if re.match(r"^\s*[-*•]\s+\S", z)]


def _tabelle(t):
    rows = [z.strip() for z in _zeilen(t) if z.strip().startswith("|")]
    return [[c.strip() for c in r.strip("|").split("|")] for r in rows if not re.fullmatch(r"[\s|:-]+", r)]


def _woerter(t):
    return [w for w in re.findall(r"[\wÄÖÜäöüß€-]+", t) if re.search(r"\w", w)]


def v_bullets(n):
    return (f"Die Fakten stehen in genau {n} Aufzählungspunkten (Zeilen, die mit „- “ beginnen); "
            "sonst keine Aufzählung.", lambda t: len(_bullets(t)) == n)


def v_absaetze(n):
    def ok(t):
        bl = [b for b in re.split(r"\n\s*\n", t.strip()) if b.strip()]
        return len(bl) == n
    return (f"Der Text besteht aus genau {n} Absätzen, getrennt durch je eine Leerzeile, ohne Überschrift und "
            "ohne Aufzählung.", ok)


def v_tabelle(kopf, n):
    def ok(t):
        rows = _tabelle(t)
        return len(rows) == n + 1 and all(len(r) == 3 for r in rows)
    return (f"Enthalte eine Markdown-Tabelle mit genau 3 Spalten ({' | '.join(kopf)}), einer Kopfzeile und genau "
            f"{n} Datenzeilen.", ok)


def v_max_woerter(w):
    return f"Insgesamt höchstens {w} Wörter.", lambda t: len(_woerter(t)) <= w


def v_satzlaenge():
    def ok(t):
        teile = re.split(r"[.!?]+(?:\s|$)|\n", t)
        return all(len(_woerter(s)) <= 15 for s in teile)
    return "Kein Satz und keine Zeile länger als 15 Wörter.", ok


def v_begriffe(bs):
    return (f"Nenne wörtlich: {', '.join('„' + b + '“' for b in bs)}.",
            lambda t: all(b.casefold() in t.casefold() for b in bs))


def v_verbot(w):
    return f"Verwende das Wort „{w}“ nicht.", lambda t: not re.search(rf"\b{re.escape(w)}\b", t, re.I)


def v_rahmen(anrede, gruss):
    def ok(t):
        z = [x.strip() for x in _zeilen(t) if x.strip()]
        return len(z) >= 3 and z[0] == anrede and z[-2:] == gruss
    return (f"Erste Zeile genau „{anrede}“, die letzten beiden Zeilen genau „{gruss[0]}“ und „{gruss[1]}“.", ok)


def v_betreff():
    def ok(t):
        z = [x.strip() for x in _zeilen(t) if x.strip()]
        return bool(z) and z[0].startswith("Betreff:") and 1 <= len(_woerter(z[0][8:])) <= 8
    return "Die erste Zeile ist eine Betreffzeile „Betreff: …“ mit höchstens 8 Wörtern.", ok


def v_keine_ausrufe():
    return "Keine Ausrufezeichen.", lambda t: "!" not in t


def v_kein_markdown():
    return ("Kein Fettdruck, keine Überschriften, kein Code (also kein **, __, # oder `).",
            lambda t: not re.search(r"\*\*|__|`|^\s*#", t, re.M))


def v_datum():
    return ("Schreibe alle Daten im Format TT.MM.JJJJ.",
            lambda t: bool(KURZ_DATUM.search(t)) and not LANG_DATUM.search(t) and not ISO_DATUM.search(t))


# ---------- Aufgabe zusammenstellen ----------

def _referenz(th, struktur, rahmen, datum_kurz):
    fmt = kurz if datum_kurz else lang
    dd = {f"d{i}": fmt(x) for i, x in enumerate(th["daten"])}
    saetze = [s.format(**dd) for s in th["saetze"]]
    teile = []
    if rahmen == "rahmen":
        teile.append(th["anrede"])
    elif rahmen == "betreff":
        teile.append("Betreff: " + th["betreff"].format(**dd))
    art, n = struktur
    if art == "bullets":
        teile.append("\n".join(f"- {s}" for s in saetze[:n]))
        if saetze[n:]:  # übrige Sätze als Absatz nach der Liste
            teile.append(" ".join(saetze[n:]))
    elif art == "absaetze":
        k = len(saetze)
        grenzen = [round(i * k / n) for i in range(n + 1)]
        teile += [" ".join(saetze[grenzen[i]:grenzen[i + 1]]) for i in range(n)]
    else:
        kopf, zeilen = th["tabelle"]
        teile.append(saetze[0])
        teile.append("\n".join(["| " + " | ".join(kopf) + " |", "|---|---|---|"]
                               + ["| " + " | ".join(c.format(**dd) for c in z) + " |" for z in zeilen]))
        rest = [s for s in saetze[1:] if not any(c.format(**dd) in s for z in zeilen for c in z[:1])]
        if rest:
            teile.append(" ".join(rest))
    if rahmen == "rahmen":
        teile.append("\n".join(th["gruss"]))
    return "\n\n".join(teile)


def build(rng, i):
    th = THEMEN[i % len(THEMEN)](rng)
    # Struktur
    moeglich = [("bullets", rng.choice([3, 4])), ("absaetze", rng.choice([2, 3]))]
    if th["tabelle"]:
        moeglich.append(("tabelle", len(th["tabelle"][1])))
    struktur = rng.choice(moeglich)
    if struktur[0] == "bullets":
        struktur = ("bullets", min(struktur[1], len(th["saetze"]) - 1))
    # Rahmen: Anrede/Gruß nicht mit reinen Absätzen (sonst zählen sie als Absatz)
    rahmen_opt = ["keine_ausrufe", "kein_markdown"]
    if th["anrede"] and struktur[0] != "absaetze":
        rahmen_opt += ["rahmen", "rahmen"]
    if struktur[0] != "absaetze":
        rahmen_opt.append("betreff")
    rahmen = rng.choice(rahmen_opt)
    datum_kurz = bool(th["daten"]) and rng.random() < 0.6
    verbot = rng.choice(VERBOTE) if rng.random() < 0.5 else None

    ref = _referenz(th, struktur, rahmen, datum_kurz)
    if verbot:
        assert not re.search(rf"\b{verbot}\b", ref, re.I)
    vorgaben = []
    if struktur[0] == "bullets":
        vorgaben.append(("struktur", *v_bullets(struktur[1])))
    elif struktur[0] == "absaetze":
        vorgaben.append(("struktur", *v_absaetze(struktur[1])))
    else:
        vorgaben.append(("struktur", *v_tabelle(th["tabelle"][0], struktur[1])))
    if rng.random() < 0.6:
        w = (len(_woerter(ref)) + rng.choice([10, 20, 30]) + 9) // 10 * 10
        vorgaben.append(("laenge", *v_max_woerter(w)))
    else:
        vorgaben.append(("laenge", *v_satzlaenge()))
    vorgaben.append(("inhalt", *v_begriffe(th["begriffe"])))
    if verbot:
        vorgaben.append(("verbot", *v_verbot(verbot)))
    vorgaben.append(("rahmen", *{"rahmen": lambda: v_rahmen(th["anrede"], th["gruss"]), "betreff": v_betreff,
                                 "keine_ausrufe": v_keine_ausrufe, "kein_markdown": v_kein_markdown}[rahmen]()))
    if datum_kurz:
        vorgaben.append(("datum", *v_datum()))

    prompt = (f"Schreibe {th['auftrag']}.\n\nFakten:\n" + "\n".join(f"- {f}" for f in th["fakten"])
              + "\n\nVorgaben (alle einhalten):\n" + "\n".join(f"{k + 1}. {t}" for k, (_, t, _) in enumerate(vorgaben))
              + "\n\nGib nur den fertigen Text aus, ohne Vorbemerkung.")
    return prompt, vorgaben, ref, THEMEN[i % len(THEMEN)].__name__[2:]


def _ohne_denken(text):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    m = re.fullmatch(r"```[a-z]*\n(.*?)\n?```", text, re.S)  # ganzer Text in einem Codeblock
    return m.group(1) if m else text


def make_check(vorgaben):
    def check(answer, env):
        t = _ohne_denken(answer)
        res = [(g, txt, fn(t)) for g, txt, fn in vorgaben]
        falsch = [f"{g}: {txt}" for g, txt, ok in res if not ok]
        if any(g == "inhalt" and not ok for g, _, ok in res):
            return 0.0, "Pflichtbegriffe fehlen; " + "; ".join(falsch)[:500]
        score = sum(ok for _, _, ok in res) / len(res)
        return score, (f"{len(res) - len(falsch)}/{len(res)} Vorgaben; " + "; ".join(falsch))[:600] if falsch \
            else f"alle {len(res)} Vorgaben eingehalten"
    return check


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for i in range(profile["anweisungen"]):
        rng = random.Random(f"anweisungen-{seed}-{i}")
        prompt, vorgaben, ref, name = build(rng, i)
        tasks.append(Task(id=f"anweisungen/{name}-{i // len(THEMEN) + 1}", bereich="anweisungen", prompt=prompt,
                          check=make_check(vorgaben), reference=ref, seed=seed,
                          meta={"vorgaben": len(vorgaben), "gruppen": [g for g, _, _ in vorgaben]}))
    return tasks
