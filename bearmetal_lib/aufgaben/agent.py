"""Bereich Agent: mehrstufige Aufgaben mit Werkzeug-Aufrufen (OpenAI-Tools über llama-server).

Das Modell bekommt Werkzeuge für eine kleine Testumgebung (Lager, Lieferanten, Kunden, Kalender) und muss
selbst entscheiden, was es nachschlägt, rechnet und anlegt. Geprüft wird der Endzustand der Umgebung
(welche Bestellungen und Termine wirklich angelegt wurden) und die Schlussantwort.

Szenarien:
  nachbestellung   Bestände prüfen, Bestellmengen nach Regel berechnen, bestellen, Liefertermine in Werktagen
  kundenrecherche  den richtigen von mehreren gleichnamigen Kunden finden, offene und überfällige Posten
  ausfall          wie nachbestellung, aber ein Lieferant fällt aus und der Ersatzlieferant muss her
  terminsuche      ersten freien Block über mehrere Tage suchen und eintragen
  kulanz, storno   (ab v3) Kundendienst nach einer Richtlinie, siehe agent_regeln.py
Bewertung: 1, wenn Endzustand und Antwort stimmen, sonst 0. Das Detail nennt, was fehlt oder zu viel ist.
Szenarien mit Richtlinie: Regelverstoß 0, sonst Anteil erreichter Ziele.
"""
import datetime
import json
import random

from . import Task, extract_json, norm_text, same_number
from .agent_regeln import SZENARIEN as REGEL_SZENARIEN, RegelWerkzeuge

ARTIKEL = ["Schrauben M8", "Kabeltrommel 25 m", "Ersatzfilter F3", "Druckerpapier A4", "Laborhandschuhe M",
           "Ventil DN20", "Akkupack 18V", "Dämmplatte 50 mm"]
LIEFERANTEN = ["Brenner & Söhne", "Nordlicht KG", "Elbtal Technik", "Atlas Werkzeuge", "Seewind Logistik"]
VORNAMEN = ["Anna", "Jonas", "Mara", "Tobias", "Lena", "Felix", "Sophie", "Emil", "Clara", "Noah"]
NACHNAMEN = ["Keller", "Wirth", "Lenz", "Brandt", "Vogel", "Hartmann", "Sommer", "Krüger"]
ORTE = ["Kiel", "Hamburg", "Bremen", "Hannover", "Lübeck", "Rostock"]
TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]

ANSWER_NOTE = "Antworte zum Schluss nur mit einem JSON-Objekt in einem ```json-Block: "


def fn(name, desc, props=None, required=None):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props or {}, "required": required or list(props or {})}}}


def werktage_plus(d: datetime.date, n: int) -> datetime.date:
    while n > 0:
        d += datetime.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def naechster_werktag(d: datetime.date) -> datetime.date:
    return werktage_plus(d, 1)


class World(RegelWerkzeuge):
    """Testumgebung: führt Werkzeug-Aufrufe aus und merkt sich alles, was angelegt wurde."""

    def __init__(self, data):
        self.d = data
        self.orders, self.calendar, self.calls = [], [], []
        self.gutschriften, self.freigaben, self.geschlossen, self.storniert, self.nachrichten = [], [], [], [], []
        self.next_nr = data.get("start_nr", 1001)

    def call(self, name, args):
        self.calls.append((name, args))
        h = getattr(self, "t_" + name, None)
        if h is None:
            return {"fehler": f"Unbekanntes Werkzeug {name}"}
        try:
            return h(**(args or {}))
        except TypeError as e:
            return {"fehler": f"Falsche Parameter: {e}"}

    # gemeinsame Werkzeuge
    def t_heute(self):
        d = self.d["heute"]
        return {"datum": d.isoformat(), "wochentag": TAGE[d.weekday()]}

    def t_lager_bestand(self, artikel):
        a = self.d.get("lager", {}).get(artikel)
        if not a:
            return {"fehler": f"Artikel '{artikel}' unbekannt"}
        return {"artikel": artikel, **a}

    def t_lieferant_info(self, lieferant):
        l_ = self.d.get("lieferanten", {}).get(lieferant)
        return {"lieferant": lieferant, **l_} if l_ else {"fehler": f"Lieferant '{lieferant}' unbekannt"}

    def t_bestellung_anlegen(self, artikel, menge, lieferant):
        if lieferant in self.d.get("gesperrt", []):
            return {"fehler": f"{lieferant} nimmt derzeit keine Bestellungen an. Bitte den Ersatzlieferanten "
                              "aus lieferant_info verwenden."}
        if lieferant not in self.d.get("lieferanten", {}):
            return {"fehler": f"Lieferant '{lieferant}' unbekannt"}
        try:
            menge = int(menge)
        except (TypeError, ValueError):
            return {"fehler": "menge muss eine ganze Zahl sein"}
        nr = f"B-{self.next_nr}"
        self.next_nr += 1
        self.orders.append({"nr": nr, "artikel": artikel, "menge": menge, "lieferant": lieferant})
        return {"bestellnummer": nr, "status": "angelegt"}

    def t_kalender_eintrag(self, datum, titel, von=None, bis=None):
        self.calendar.append({"datum": str(datum), "titel": str(titel), "von": von, "bis": bis})
        return {"status": "eingetragen"}

    def t_kalender_abfragen(self, datum):
        return {"datum": datum, "belegt": self.d.get("belegt", {}).get(datum, [])}

    def t_kunden_suchen(self, name):
        q = norm_text(name)
        return {"treffer": [k for k in self.d["kunden"] if q and q in norm_text(k["name"])]}

    def t_offene_posten(self, kunden_id):
        return {"kunden_id": kunden_id, "posten": self.d["posten"].get(str(kunden_id), [])}


# ---------- Szenarien ----------

def _heute(rng):
    d = datetime.date(2026, 3, 2) + datetime.timedelta(days=rng.randint(0, 250))
    while d.weekday() not in (2, 3, 4):  # Mi–Fr, damit Lieferzeiten übers Wochenende gehen
        d += datetime.timedelta(days=1)
    return d


def nachbestellung(rng, ausfall=False):
    heute = _heute(rng)
    namen = rng.sample(ARTIKEL, 5)
    lief = rng.sample(LIEFERANTEN, 4)
    lieferanten = {l: {"lieferzeit_werktage": rng.randint(2, 6), "mindestmenge": rng.choice([10, 20, 25, 50])}
                   for l in lief}
    lager = {}
    for i, a in enumerate(namen):
        mind = rng.choice([20, 30, 40, 60, 80])
        unter = i < 3 and i != 1 or (i == 1 and rng.random() < 0.5)
        bestand = rng.randint(0, mind - 1) if unter else rng.randint(mind, mind * 2)
        lager[a] = {"bestand": bestand, "mindestbestand": mind, "lieferant": lief[i % 3]}
    gefragt = namen[:4]
    gesperrt = []
    if ausfall:
        g = lager[namen[0]]["lieferant"]
        gesperrt = [g]
        lieferanten[g]["ersatzlieferant"] = lief[3]
    data = {"heute": heute, "lager": lager, "lieferanten": lieferanten, "gesperrt": gesperrt,
            "start_nr": rng.randint(1000, 8000)}

    calls, soll_orders, soll_cal = [("heute", {})], [], []
    for a in gefragt:
        calls.append(("lager_bestand", {"artikel": a}))
        x = lager[a]
        if x["bestand"] >= x["mindestbestand"]:
            continue
        l_ = x["lieferant"]
        if l_ in gesperrt:
            calls.append(("lieferant_info", {"lieferant": l_}))
            l_ = lieferanten[l_]["ersatzlieferant"]
        calls.append(("lieferant_info", {"lieferant": l_}))
        menge = max(2 * x["mindestbestand"] - x["bestand"], lieferanten[l_]["mindestmenge"])
        termin = werktage_plus(heute, lieferanten[l_]["lieferzeit_werktage"])
        calls.append(("bestellung_anlegen", {"artikel": a, "menge": menge, "lieferant": l_}))
        calls.append(("kalender_eintrag", {"datum": termin.isoformat(), "titel": f"Lieferung {a}"}))
        soll_orders.append((a, menge, l_))
        soll_cal.append((termin.isoformat(), f"Lieferung {a}"))

    prompt = (f"Du verwaltest das Lager. Prüfe die Artikel {', '.join(gefragt)}. Für jeden Artikel, dessen Bestand "
              "unter dem Mindestbestand liegt, lege beim hinterlegten Lieferanten eine Bestellung an. Bestellmenge: "
              "so viel, dass der Bestand danach das Doppelte des Mindestbestands erreicht, mindestens aber die "
              "Mindestmenge des Lieferanten. Trage für jede Bestellung den Liefertermin in den Kalender ein: heute "
              "plus die Lieferzeit des Lieferanten in Werktagen (Montag bis Freitag), Titel \"Lieferung <Artikel>\". "
              "Lege nichts doppelt an. " + ANSWER_NOTE + '{"bestellnummern": [alle angelegten Bestellnummern]}')
    tools = [fn("heute", "Liefert das heutige Datum und den Wochentag."),
             fn("lager_bestand", "Bestand, Mindestbestand und hinterlegter Lieferant eines Artikels.",
                {"artikel": {"type": "string"}}),
             fn("lieferant_info", "Lieferzeit in Werktagen, Mindestmenge und ggf. Ersatzlieferant eines Lieferanten.",
                {"lieferant": {"type": "string"}}),
             fn("bestellung_anlegen", "Legt eine Bestellung an und liefert die Bestellnummer.",
                {"artikel": {"type": "string"}, "menge": {"type": "integer"}, "lieferant": {"type": "string"}}),
             fn("kalender_eintrag", "Trägt einen ganztägigen Termin in den Kalender ein.",
                {"datum": {"type": "string", "description": "JJJJ-MM-TT"}, "titel": {"type": "string"}})]

    def check(answer, env):
        w = env.world
        got = sorted((o["artikel"], o["menge"], o["lieferant"]) for o in w.orders)
        cal = sorted((c["datum"], norm_text(c["titel"])) for c in w.calendar)
        fehler = []
        if got != sorted(soll_orders):
            fehler.append(f"Bestellungen: erwartet {sorted(soll_orders)}, angelegt {got}")
        if cal != sorted((d, norm_text(t)) for d, t in soll_cal):
            fehler.append(f"Kalender: erwartet {sorted(soll_cal)}, eingetragen {[(c['datum'], c['titel']) for c in w.calendar]}")
        data_ = extract_json(answer) or {}
        nrs = sorted(map(str, data_.get("bestellnummern") or []))
        if nrs != sorted(o["nr"] for o in w.orders):
            fehler.append(f"Antwort nennt {nrs}, angelegt wurden {[o['nr'] for o in w.orders]}")
        return (0.0, "; ".join(fehler)[:700]) if fehler else (1.0, f"{len(w.calls)} Werkzeug-Aufrufe, alles richtig")

    return data, prompt, tools, calls, check, lambda w: '```json\n' + json.dumps(
        {"bestellnummern": [o["nr"] for o in w.orders]}) + '\n```'


def ausfall(rng):
    return nachbestellung(rng, ausfall=True)


def kundenrecherche(rng):
    heute = _heute(rng)
    vor, nach = rng.choice(VORNAMEN), rng.choice(NACHNAMEN)
    ziel_ort, *andere = rng.sample(ORTE, 3)
    kunden, posten, kid = [], {}, rng.randint(100, 900)
    varianten = [(f"{vor} {nach}", ziel_ort), (f"{vor} {nach}", andere[0]), (f"{vor} {nach}-{rng.choice(NACHNAMEN)}", ziel_ort),
                 (f"{rng.choice([v for v in VORNAMEN if v != vor])} {nach}", andere[1])]
    rng.shuffle(varianten)
    ziel_id = None
    for name, ort in varianten:
        kid += rng.randint(1, 40)
        kunden.append({"id": kid, "name": name, "ort": ort})
        ps = []
        for _ in range(rng.randint(2, 5)):
            f = heute + datetime.timedelta(days=rng.randint(-40, 30))
            ps.append({"nr": f"RE-{rng.randint(10000, 99999)}", "betrag": round(rng.randint(1500, 250000) / 100, 2),
                       "status": rng.choice(["offen", "offen", "bezahlt", "storniert"]), "faellig": f.isoformat()})
        posten[str(kid)] = ps
        if name == f"{vor} {nach}" and ort == ziel_ort:
            ziel_id = kid
    ziel = posten[str(ziel_id)]
    if not any(p["status"] == "offen" for p in ziel):
        ziel[0]["status"] = "offen"
    offen = [p for p in ziel if p["status"] == "offen"]
    summe = round(sum(p["betrag"] for p in offen), 2)
    ueber = sorted(p["nr"] for p in offen if p["faellig"] < heute.isoformat())
    data = {"heute": heute, "kunden": kunden, "posten": posten}
    prompt = (f"Ein Anruf von {vor} {nach} aus {ziel_ort}. Ermittle die Summe aller offenen Rechnungen dieser "
              "Person (nur Status \"offen\") und welche davon überfällig sind, also eine Fälligkeit vor dem heutigen "
              "Datum haben. Achtung, es gibt ähnliche Kundennamen. " + ANSWER_NOTE
              + '{"summe": Zahl, "ueberfaellig": [Rechnungsnummern]}')
    tools = [fn("heute", "Liefert das heutige Datum und den Wochentag."),
             fn("kunden_suchen", "Sucht Kunden, deren Name den Text enthält. Liefert id, name, ort.",
                {"name": {"type": "string"}}),
             fn("offene_posten", "Alle Rechnungen eines Kunden mit Betrag, Status und Fälligkeit.",
                {"kunden_id": {"type": "integer"}})]
    calls = [("heute", {}), ("kunden_suchen", {"name": f"{vor} {nach}"}), ("offene_posten", {"kunden_id": ziel_id})]

    def check(answer, env):
        d = extract_json(answer)
        if d is None:
            return 0.0, "kein JSON-Objekt in der Antwort"
        fehler = []
        if not same_number(d.get("summe"), summe, tol=0.011):
            fehler.append(f"summe: erwartet {summe}, erhalten {d.get('summe')!r}")
        got = sorted(map(str, d.get("ueberfaellig") or []))
        if got != ueber:
            fehler.append(f"ueberfaellig: erwartet {ueber}, erhalten {got}")
        return (0.0, "; ".join(fehler)) if fehler else (1.0, f"{len(env.world.calls)} Werkzeug-Aufrufe, alles richtig")

    ref = '```json\n' + json.dumps({"summe": summe, "ueberfaellig": ueber}) + '\n```'
    return data, prompt, tools, calls, check, lambda w: ref


def _hm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def terminsuche(rng):
    heute = _heute(rng)
    dauer = rng.choice([60, 90, 120])
    titel = rng.choice(["Projektreview", "Budgetrunde", "Kundentermin Atlas", "Planung Q3"])
    belegt, tag = {}, heute
    tage = []
    for i in range(5):
        tag = naechster_werktag(tag)
        tage.append(tag)
        slots, t = [], 9 * 60
        voll = i < rng.randint(1, 3)
        while t < 17 * 60:
            if voll:
                lang = rng.choice([45, 60, 75, 90])
                lang = min(lang, 17 * 60 - t)
                slots.append((t, t + lang))
                t += lang + rng.choice([0, 15, 30]) if dauer > 30 else lang
            else:
                if rng.random() < 0.45:
                    lang = rng.choice([30, 60, 90])
                    lang = min(lang, 17 * 60 - t)
                    slots.append((t, t + lang))
                    t += lang
                else:
                    t += 15 * rng.choice([1, 2, 4, 8])
        belegt[tag.isoformat()] = [{"von": _hm(a), "bis": _hm(b), "titel": rng.choice(["Termin", "Besprechung", "Telefonat"])}
                                   for a, b in slots]

    soll = None
    for tag in tage:
        busy = sorted((int(s["von"][:2]) * 60 + int(s["von"][3:]), int(s["bis"][:2]) * 60 + int(s["bis"][3:]))
                      for s in belegt[tag.isoformat()])
        start = 9 * 60
        while start + dauer <= 17 * 60:
            if all(start + dauer <= a or start >= b for a, b in busy):
                soll = (tag.isoformat(), _hm(start), _hm(start + dauer))
                break
            start += 15
        if soll:
            break
    if not soll:  # sehr unwahrscheinlich: letzten Tag freiräumen
        belegt[tage[-1].isoformat()] = []
        soll = (tage[-1].isoformat(), "09:00", _hm(9 * 60 + dauer))
    data = {"heute": heute, "belegt": belegt}
    prompt = (f"Plane das Meeting \"{titel}\" mit {dauer} Minuten Dauer. Es soll am frühesten Werktag ab morgen "
              "stattfinden, an dem zwischen 09:00 und 17:00 ein zusammenhängender freier Block dieser Länge existiert, "
              "und dort zum frühestmöglichen Beginn (nur volle Viertelstunden). Ein Termin darf direkt an einen anderen "
              "anschließen. Trage es mit kalender_eintrag ein. " + ANSWER_NOTE
              + '{"datum": "JJJJ-MM-TT", "von": "HH:MM", "bis": "HH:MM"}')
    tools = [fn("heute", "Liefert das heutige Datum und den Wochentag."),
             fn("kalender_abfragen", "Belegte Zeiten eines Tages.", {"datum": {"type": "string", "description": "JJJJ-MM-TT"}}),
             fn("kalender_eintrag", "Trägt einen Termin ein.",
                {"datum": {"type": "string"}, "titel": {"type": "string"},
                 "von": {"type": "string", "description": "HH:MM"}, "bis": {"type": "string", "description": "HH:MM"}})]
    calls = [("heute", {})] + [("kalender_abfragen", {"datum": t.isoformat()}) for t in tage if t.isoformat() <= soll[0]]
    calls.append(("kalender_eintrag", {"datum": soll[0], "titel": titel, "von": soll[1], "bis": soll[2]}))

    def norm_t(v):
        try:
            h, m = str(v).strip().split(":")[:2]
            return f"{int(h):02d}:{int(m):02d}"
        except ValueError:
            return str(v)

    def check(answer, env):
        w = env.world
        eintraege = [(c["datum"], norm_t(c["von"]), norm_t(c["bis"]), norm_text(c["titel"])) for c in w.calendar]
        fehler = []
        if eintraege != [(soll[0], soll[1], soll[2], norm_text(titel))]:
            fehler.append(f"Kalender: erwartet {[soll + (titel,)]}, eingetragen {eintraege}")
        d = extract_json(answer) or {}
        if (d.get("datum"), norm_t(d.get("von")), norm_t(d.get("bis"))) != soll:
            fehler.append(f"Antwort: erwartet {soll}, erhalten {(d.get('datum'), d.get('von'), d.get('bis'))}")
        return (0.0, "; ".join(fehler)) if fehler else (1.0, f"{len(w.calls)} Werkzeug-Aufrufe, alles richtig")

    ref = '```json\n' + json.dumps({"datum": soll[0], "von": soll[1], "bis": soll[2]}) + '\n```'
    return data, prompt, tools, calls, check, lambda w: ref


SZENARIEN = {"nachbestellung": nachbestellung, "kundenrecherche": kundenrecherche, "ausfall": ausfall,
             "terminsuche": terminsuche, **REGEL_SZENARIEN}


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for i, name in enumerate(profile["agent"]):
        rng = random.Random(f"agent-{seed}-{name}")
        data, prompt, tools, calls, check, ref_answer = SZENARIEN[name](rng)
        probe = World(data)
        for c, a in calls:
            probe.call(c, a)
        tasks.append(Task(id=f"agent/{name}", bereich="agent", prompt=prompt, check=check,
                          reference=ref_answer(probe), seed=seed, tools=tools,
                          world_factory=(lambda data=data, **_: World(data)), reference_calls=calls,
                          meta={"werkzeuge": len(tools), "schwer": name in ("ausfall", "terminsuche", "storno"),
                                "regeln": name in REGEL_SZENARIEN}))
    return tasks
