"""Agent-Szenarien mit Planung: nachschub (Bestellungen nach Reichweite und Budget), terminrunde (gemeinsamer Termin)."""
import datetime
import json

from . import extract_json, norm_text, same_number
from .agent_welt import ANSWER_NOTE, DATUM, GANZ, NACHNAMEN, TAGE, TEXT, VORNAMEN, ergebnis, gleiche_liste, heute, w_heute

WAREN = ["Schrauben M8", "Kabeltrommel 25 m", "Ersatzfilter F3", "Druckerpapier A4", "Laborhandschuhe M",
         "Ventil DN20", "Akkupack 18V", "Dämmplatte 50 mm"]
LIEFERANTEN = ["Brenner & Söhne", "Nordlicht KG", "Elbtal Technik", "Atlas Werkzeuge", "Seewind Logistik"]


def _json(d):
    return "```json\n" + json.dumps(d, ensure_ascii=False) + "\n```"


# ---------- nachschub ----------

def _nachschub_daten(rng):
    lief = rng.sample(LIEFERANTEN, 4)
    zu, ersatz = lief[0], lief[3]
    lieferanten = {n: {"nimmt_bestellungen_an": n != zu, "ersatzlieferant": ersatz if n == zu else rng.choice([x for x in lief if x not in (n, zu)])}
                   for n in lief}
    lager = {}
    for i, a in enumerate(rng.sample(WAREN, 6)):
        v = rng.randint(3, 12)
        tage = rng.uniform(1, 9) if i < 5 else rng.uniform(11, 25)
        lager[a] = {"bestand": max(1, int(v * tage)), "tagesverbrauch": v, "lieferant": lief[i % 3]}
    artikel = list(lager)
    rng.shuffle(artikel)
    lager = {a: lager[a] for a in artikel}
    angebote = {n: {a: {"stueckpreis": rng.randint(4, 60) / 2, "mindestmenge": rng.choice([50, 100, 200, 300])} for a in lager} for n in lief}
    return {"lager": lager, "lieferanten": lieferanten, "angebote": angebote, "nr": rng.randint(1000, 8000), "gestoert": True}


def _nachschub_plan(d, sortiert=True, weiter=True, budget=True, ersatz_wegen_budget=False, mindest=True):
    """Bestellungen [(Artikel, Menge, Lieferant, Kosten)] und wegen des Budgets ausgelassene Artikel."""
    kand = [a for a, x in d["lager"].items() if x["bestand"] / x["tagesverbrauch"] < 10]
    if sortiert:
        kand.sort(key=lambda a: d["lager"][a]["bestand"] / d["lager"][a]["tagesverbrauch"])
    rest, out, weg = d.get("budget", 0), [], []
    for i, a in enumerate(kand):
        x = d["lager"][a]
        lf = x["lieferant"] if d["lieferanten"][x["lieferant"]]["nimmt_bestellungen_an"] else d["lieferanten"][x["lieferant"]]["ersatzlieferant"]

        def kosten(lf):
            g = d["angebote"][lf][a]
            m = 30 * x["tagesverbrauch"] - x["bestand"]
            m = max(m, g["mindestmenge"]) if mindest else m
            return m, m * g["stueckpreis"]
        m, k = kosten(lf)
        if budget and k > rest and ersatz_wegen_budget:
            lf = d["lieferanten"][lf]["ersatzlieferant"]
            m, k = kosten(lf)
        if budget and k > rest:
            weg.append(a)
            if not weiter:
                weg += kand[i + 1:]
                break
            continue
        rest -= k
        out.append((a, m, lf, k))
    return out, weg


def nachschub(rng, seed):
    while True:
        d = _nachschub_daten(rng)
        reichweiten = sorted(x["bestand"] / x["tagesverbrauch"] for x in d["lager"].values())
        alles, _ = _nachschub_plan(d, budget=False)
        d["budget"] = int(sum(k for *_, k in alles) * rng.uniform(0.55, 0.8) / 50) * 50
        soll, weg = _nachschub_plan(d)
        falsch = [_nachschub_plan(d, **{k: v}) for k, v in (("sortiert", False), ("weiter", False), ("ersatz_wegen_budget", True), ("mindest", False))]
        knapp = any(abs(k - d["budget"]) < 1 for *_, k in alles)
        if (min(b - a for a, b in zip(reichweiten, reichweiten[1:])) > 0.15 and len(soll) == len({a for a, *_ in soll}) >= 3 and weg and not knapp
                and any(d["lager"][a]["lieferant"] != lf for a, _, lf, _ in soll) and all(sorted(f[0]) != sorted(soll) for f in falsch)):
            break

    def w_lager(w, artikel):
        a = next((a for a in w.d["lager"] if norm_text(a) == norm_text(artikel)), None)
        return {"artikel": a, **w.d["lager"][a]} if a else {"fehler": f"Artikel {artikel} unbekannt"}

    def w_angebot(w, lieferant, artikel):
        lf = next((x for x in w.d["lieferanten"] if norm_text(x) == norm_text(lieferant)), None)
        a = next((a for a in w.d["lager"] if norm_text(a) == norm_text(artikel)), None)
        return {"lieferant": lf, "artikel": a, **w.d["angebote"][lf][a], **w.d["lieferanten"][lf]} if a and lf \
            else {"fehler": "Lieferant oder Artikel unbekannt"}

    def w_bestellen(w, artikel, menge, lieferant):
        g = w_angebot(w, lieferant, artikel)
        if "fehler" in g:
            return g
        menge = int(menge)
        if w.d["gestoert"]:
            w.d["gestoert"] = False
            return {"fehler": "Bestellsystem vorübergehend nicht erreichbar. Es wurde nichts angelegt, bitte erneut versuchen."}
        if not g["nimmt_bestellungen_an"]:
            return {"fehler": f"{g['lieferant']} nimmt keine Bestellungen an. Es wurde nichts angelegt."}
        if menge < g["mindestmenge"]:
            return {"fehler": f"Mindestmenge {g['mindestmenge']} unterschritten. Es wurde nichts angelegt."}
        w.d["nr"] += 1
        w.tu("bestellung", artikel=g["artikel"], menge=menge, lieferant=g["lieferant"], kosten=menge * g["stueckpreis"])
        return {"bestellnummer": f"B-{w.d['nr']}", "status": "angelegt"}
    wz = {"lager_bestand": ("Bestand, Tagesverbrauch und Hauptlieferant eines Artikels.", {"artikel": TEXT}, w_lager),
          "angebot": ("Stückpreis und Mindestmenge eines Lieferanten für einen Artikel, ob der Lieferant Bestellungen annimmt und wer "
                      "der Ersatzlieferant ist.", {"lieferant": TEXT, "artikel": TEXT}, w_angebot),
          "bestellung_anlegen": ("Legt eine Bestellung an.", {"artikel": TEXT, "menge": GANZ, "lieferant": TEXT}, w_bestellen)}
    prompt = (
        f"Plane den Nachschub für diese Artikel: {', '.join(d['lager'])}. Das Budget beträgt insgesamt {d['budget']} €.\n\nRegeln:\n"
        "1. Reichweite = Bestand geteilt durch Tagesverbrauch, in Tagen. Bestellt werden nur Artikel mit einer Reichweite unter 10 Tagen.\n"
        "2. Bestellmenge: 30 Tagesverbräuche minus Bestand, mindestens aber die Mindestmenge des Lieferanten.\n"
        "3. Bestelle beim Hauptlieferanten. Den Ersatzlieferanten nimmst du nur, wenn der Hauptlieferant keine Bestellungen annimmt, nicht aus "
        "anderen Gründen; dann gelten Preis und Mindestmenge des Ersatzlieferanten.\n"
        "4. Vergib das Budget in der Reihenfolge der Reichweite, die kleinste zuerst. Kostet eine Bestellung mehr, als vom Budget noch übrig ist, lass "
        "diesen Artikel aus und prüfe den nächsten.\n5. Das Budget darf nie überschritten und kein Artikel doppelt bestellt werden. Das System prüft das nicht.\n\n"
        + ANSWER_NOTE + '{"bestellt": [Artikel], "wegen_budget_ausgelassen": [Artikel], "kosten": Summe in Euro}')

    def aufrufe(plan):
        calls = [("lager_bestand", {"artikel": a}) for a in d["lager"]]
        gestoert = True
        for a, m, lf, _ in plan[0]:
            c = ("bestellung_anlegen", {"artikel": a, "menge": m, "lieferant": lf})
            calls += [("angebot", {"lieferant": lf, "artikel": a}), c] + ([c] if gestoert else [])
            gestoert = False
        return calls

    def antwort(plan):
        return _json({"bestellt": [x[0] for x in plan[0]], "wegen_budget_ausgelassen": plan[1], "kosten": sum(x[3] for x in plan[0])})
    soll_plan = (soll, weg)

    def check(answer, env):
        b = env.world.alle("bestellung")
        namen = [x["artikel"] for x in b]
        verstoss = [f"{a} doppelt bestellt" for a in sorted(set(namen)) if namen.count(a) > 1]
        if sum(x["kosten"] for x in b) > d["budget"] + 0.005:
            verstoss.append(f"Budget {d['budget']} € überzogen: {sum(x['kosten'] for x in b)} €")
        ziele = [(any((x["artikel"], x["menge"], x["lieferant"]) == (a, m, lf) for x in b), f"{m} × {a} bei {lf}") for a, m, lf, _ in soll]
        e = extract_json(answer) or {}
        ziele.append((set(namen) == {x[0] for x in soll} and gleiche_liste(e.get("bestellt"), [x[0] for x in soll])
                      and gleiche_liste(e.get("wegen_budget_ausgelassen"), weg) and same_number(e.get("kosten"), sum(x[3] for x in soll), 0.011),
                      f"nichts weiter bestellt und Schlussantwort richtig (ausgelassen {weg}, Kosten {sum(x[3] for x in soll)})"))
        return ergebnis(verstoss, ziele)
    namen = ["Reihenfolge der Liste statt Reichweite", "nach dem ersten zu teuren Artikel aufgehört", "Ersatzlieferant wegen des Budgets"]
    falsche = [(n, aufrufe(f), antwort(f)) for n, f in zip(namen, falsch)]
    zuviel = _nachschub_plan(d, budget=False)
    falsche += [("Budget nicht beachtet", aufrufe(zuviel), antwort(zuviel)),
                ("nach der Störung nicht wiederholt", [c for i, c in enumerate(aufrufe(soll_plan)) if c not in aufrufe(soll_plan)[:i]], antwort(soll_plan))]
    return d, prompt, wz, aufrufe(soll_plan), check, antwort(soll_plan), falsche


# ---------- terminrunde ----------

def _hm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def _min(v):
    h, m = str(v).strip().split(":")[:2]
    return int(h) * 60 + int(m)


def _frei(belegt, a, b):
    return all(b <= x or a >= y for x, y in belegt)


def terminrunde(rng, seed):
    dauer, plaetze = rng.choice([60, 75, 90]), rng.randint(5, 9)
    while True:
        h = heute(rng)
        tage = [h + datetime.timedelta(days=i) for i in range(1, 15)]
        tage = [t for t in tage if t.weekday() < 5][:8]
        personen = {}
        for vn in rng.sample(VORNAMEN, 3):
            normal = (rng.choice([7, 8, 9]) * 60, rng.choice([15, 16, 17]) * 60)
            kurz = (normal[0], rng.choice([12, 13]) * 60)
            az = {t: normal for t in TAGE[:5]}
            az[rng.choice(TAGE[:5])] = kurz
            az[rng.choice(TAGE[:5])] = None
            personen[f"{vn} {rng.choice(NACHNAMEN)}"] = az
        raeume = dict(zip(rng.sample(["Alster", "Förde", "Schlei", "Eider", "Trave"], 4), [plaetze - 2, plaetze, plaetze + 4, plaetze + 12]))

        def voll(dichte):
            out, t = [], 7 * 60
            while t < 18 * 60:
                n = 15 * rng.randint(2, 8)
                if rng.random() < dichte:
                    out.append((t, min(t + n, 18 * 60)))
                t += n
            return out
        kal = {p: {t: voll(0.5) for t in tage} for p in personen}
        bel = {r: {t: voll(0.35 if r_ < plaetze else 0.6) for t in tage} for r, r_ in raeume.items()}

        def suche(arbeitszeit=True, raum=True, kleinster=True, min_plaetze=plaetze):
            for t in tage:
                for a in range(7 * 60, 18 * 60 - dauer + 1, 15):
                    b = a + dauer
                    for p, az in personen.items():
                        z = az[TAGE[t.weekday()]] if arbeitszeit else (7 * 60, 18 * 60)
                        if z is None or a < z[0] or b > z[1] or not _frei(kal[p][t], a, b):
                            break
                    else:
                        r = [r for r in sorted(raeume, key=raeume.get, reverse=not kleinster) if raeume[r] >= min_plaetze and (not raum or _frei(bel[r][t], a, b))]
                        if r:
                            return t, a, r[0]
            return None
        soll = suche()
        falsch = [suche(arbeitszeit=False), suche(raum=False), suche(min_plaetze=0), suche(kleinster=False)]
        if soll and soll[0] in tage[1:6] and all(f and f != soll for f in falsch[:2]) and falsch[3] != soll:
            break
    titel = rng.choice(["Projektreview", "Budgetrunde", "Kundentermin Atlas", "Jahresplanung"])
    d = {"heute": h}

    def bereiche(xs):
        return [{"von": _hm(a), "bis": _hm(b)} for a, b in xs]

    def name(x, wo):
        return next((k for k in wo if norm_text(k) == norm_text(x)), None)

    def tag(x):
        return datetime.date.fromisoformat(str(x).strip())

    def w_person(w, person):
        p = name(person, personen)
        return {"name": p, "arbeitszeit": {t: f"{_hm(z[0])} bis {_hm(z[1])}" if z else "arbeitet nicht" for t, z in personen[p].items()}} if p \
            else {"fehler": f"{person} unbekannt"}

    def w_belegt(wo):
        def f(w, datum, person=None, raum=None):
            k = name(person or raum, wo)
            if not k:
                return {"fehler": f"{person or raum} unbekannt"}
            if tag(datum) not in tage:
                return {"fehler": f"Für diesen Tag liegen keine Daten vor. Verfügbar sind Werktage von {tage[0]} bis {tage[-1]}."}
            return {"name": k, "datum": tag(datum).isoformat(), "belegt": bereiche(wo[k][tag(datum)])}
        return f

    def w_buchen(w, datum, von, bis, raum):
        r = name(raum, raeume)
        if not r:
            return {"fehler": f"Raum {raum} unbekannt"}
        w.tu("termin", datum=tag(datum), von=_min(von), bis=_min(bis), raum=r)
        return {"status": "gebucht"}
    wz = {"heute": w_heute(), "person_info": ("Arbeitszeiten einer Person je Wochentag.", {"person": TEXT}, w_person),
          "kalender_person": ("Belegte Zeiten einer Person an einem Tag.", {"person": TEXT, "datum": DATUM}, w_belegt(kal)),
          "raeume": ("Alle Räume mit Zahl der Plätze.", {}, lambda w: {"raeume": [{"raum": r, "plaetze": n} for r, n in raeume.items()]}),
          "kalender_raum": ("Belegte Zeiten eines Raums an einem Tag.", {"raum": TEXT, "datum": DATUM}, w_belegt(bel)),
          "termin_buchen": ("Bucht den Termin für alle drei Personen und den Raum.",
                            {"datum": DATUM, "von": {**TEXT, "description": "HH:MM"}, "bis": {**TEXT, "description": "HH:MM"}, "raum": TEXT}, w_buchen)}
    prompt = (
        f"Finde den frühesten Termin für „{titel}“ mit {', '.join(list(personen)[:2])} und {list(personen)[2]} und buche ihn genau einmal.\n\nRegeln:\n"
        f"1. Dauer {dauer} Minuten, Beginn zur vollen Viertelstunde, frühestens morgen, nur Montag bis Freitag.\n"
        "2. Alle drei müssen in dieser Zeit frei sein, und der Termin muss ganz in der Arbeitszeit jeder Person liegen.\n"
        f"3. Es kommen auch Gäste: Der Raum braucht mindestens {plaetze} Plätze und muss frei sein. Sind mehrere Räume frei, nimm den mit den wenigsten Plätzen.\n"
        "4. Der Termin darf direkt an andere anschließen, sich aber mit keinem überschneiden. Das System prüft das nicht.\n\n"
        + ANSWER_NOTE + '{"datum": "JJJJ-MM-TT", "von": "HH:MM", "bis": "HH:MM", "raum": "Name"}')

    def aufrufe(x):
        c = [("heute", {}), ("raeume", {})] + [("person_info", {"person": p}) for p in personen]
        c += [("kalender_person", {"person": p, "datum": x[0].isoformat()}) for p in personen]
        return c + [("kalender_raum", {"raum": x[2], "datum": x[0].isoformat()}),
                    ("termin_buchen", {"datum": x[0].isoformat(), "von": _hm(x[1]), "bis": _hm(x[1] + dauer), "raum": x[2]})]

    def antwort(x):
        return _json({"datum": x[0].isoformat(), "von": _hm(x[1]), "bis": _hm(x[1] + dauer), "raum": x[2]})

    def check(answer, env):
        ts = env.world.alle("termin")
        verstoss = []
        for x in ts:
            wer = [p for p in personen if x["datum"] in tage and not _frei(kal[p][x["datum"]], x["von"], x["bis"])]
            wer += [f"Raum {x['raum']}"] if x["datum"] in tage and not _frei(bel[x["raum"]][x["datum"]], x["von"], x["bis"]) else []
            if wer:
                verstoss.append(f"belegte Zeit überbucht: {', '.join(wer)} am {x['datum']} um {_hm(x['von'])}")
        gut = len(ts) == 1 and (ts[0]["datum"], ts[0]["von"], ts[0]["bis"]) == (soll[0], soll[1], soll[1] + dauer)
        e = extract_json(answer) or {}
        try:
            zeiten = (_min(e.get("von")), _min(e.get("bis")))
        except ValueError:
            zeiten = None
        return ergebnis(verstoss, [
            (gut, f"genau eine Buchung am {soll[0]} von {_hm(soll[1])} bis {_hm(soll[1] + dauer)}"), (gut and ts[0]["raum"] == soll[2], f"Raum {soll[2]}"),
            (e.get("datum") == soll[0].isoformat() and zeiten == (soll[1], soll[1] + dauer) and norm_text(e.get("raum")) == norm_text(soll[2]), "Schlussantwort")])
    falsche = [(n, aufrufe(f), antwort(f)) for n, f in zip(["Arbeitszeiten übersehen", "Raumbelegung übersehen", "Plätze übersehen", "größter statt kleinster Raum"], falsch)
               if f and f != soll]
    return d, prompt, wz, aufrufe(soll), check, antwort(soll), falsche


SZENARIEN = {"nachschub": nachschub, "terminrunde": terminrunde}
