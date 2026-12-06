"""Bereich Kontext: Kontext-Leiter mit 8k bis 120k Tokens.

Ein langes Lagerprotokoll aus Alltagsmeldungen enthält viele gleichartige Fakten (Zugangscodes,
Palettenbestände, Mitarbeitende je Lager) und einzelne spätere Korrekturen. Drei Fragen:
  1. aktueller Code eines Lagers, dessen Code später korrigiert wurde (den neuesten Stand finden)
  2. Code des Lagers, in dem eine bestimmte Person arbeitet (zwei Fakten verknüpfen)
  3. Summe der Paletten aus drei Lagern (drei verstreute Fakten zusammenrechnen)
  4. Paletten zweier Lager, die man erst über zwei Personen findet (verknüpfen und rechnen)
  5. (ab v3) eine Frage, deren Antwort nicht im Protokoll steht: ein Lager, das es nicht gibt, oder eine Person,
     die nicht vorkommt (gleicher Vorname wie eine echte). Richtig ist null; eine erfundene Zahl kostet einen Punkt.
Ab Aufgabensatz v2 wird der Code aus Frage 1 zweimal korrigiert (Korrekturkette).
Die Faktendichte ist bei jeder Länge gleich; längere Stufen haben entsprechend mehr ähnliche Fakten.
Bewertung je Stufe: Anteil richtiger Antworten. Die Kurve über die Längen zeigt, wo das Modell nachlässt.
"""
import random

from . import Task, extract_json

VORNAMEN = ("Anna Jonas Mara Tobias Lena Felix Sophie Emil Clara Noah Ida Paul Greta Lukas Hanna Moritz Frieda "
            "Jakob Ella Theo Marie Anton Luise Oskar Mila Karl Nora Ben Lotta Finn").split()
NACHNAMEN = ("Keller Wirth Lenz Brandt Vogel Hartmann Sommer Krüger Albers Petersen Roth Fuchs Lorenz Jansen Berger "
             "Winter Kühn Seidel Haas Lange Franke Böhm Graf Busch Ziegler Pohl Engel Horn Dietrich Kraus").split()
WAREN = ["Schrauben", "Kabeltrommeln", "Getränkekisten", "Ersatzfilter", "Druckerpapier", "Paletten Fliesen",
         "Dämmplatten", "Gartenmöbel", "Laborhandschuhe", "Ventile", "Bürostühle", "Akkupacks"]
FIRMEN = ["Brenner & Söhne", "Nordlicht KG", "Elbtal Technik", "Kranich OHG", "Seewind Logistik", "Atlas Werkzeuge",
          "Grünfeld Gartenbau", "Hansen Bau"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November",
          "Dezember"]
WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag"]

FILLER = [
    lambda r: f"Am {r.randint(1, 28)}. {r.choice(MONATE)} wurde die Lieferung von {r.choice(WAREN)} an "
              f"{r.choice(FIRMEN)} {r.choice(['verladen', 'storniert', 'neu terminiert', 'quittiert'])}.",
    lambda r: f"Die Temperatur in Halle {r.randint(1, 9)} lag am Morgen bei {r.randint(4, 24)} Grad.",
    lambda r: f"Die Spedition meldete für Tour {r.randint(100, 999)} eine Verspätung von {r.randint(5, 95)} Minuten.",
    lambda r: f"Im Wareneingang wurden {r.randint(10, 400)} Kartons {r.choice(WAREN)} geprüft, "
              f"{r.randint(0, 9)} davon waren beschädigt.",
    lambda r: f"Die Besprechung zur Inventur wurde auf {r.choice(WOCHENTAGE)} verschoben.",
    lambda r: f"Laut Protokoll lief die Förderanlage in Halle {r.randint(1, 9)} ohne Störung.",
    lambda r: f"Der Gabelstapler {r.choice('ABCDEFG')}{r.randint(1, 30)} war zur Wartung und ist wieder einsatzbereit.",
    lambda r: f"{r.choice(FIRMEN)} hat für die nächste Woche {r.randint(2, 60)} zusätzliche Stellplätze angefragt.",
    lambda r: f"Rampe {r.randint(1, 12)} bleibt am {r.choice(WOCHENTAGE)} wegen Reinigung geschlossen.",
    lambda r: f"Die Retourenquote für {r.choice(WAREN)} lag im {r.choice(MONATE)} bei {r.randint(1, 12)} Prozent.",
]

LEER = {"", "null", "none", "unbekannt", "nicht bekannt", "nicht angegeben", "keine angabe", "-", "n/a"}
CHARS_PER_TOKEN = 3.1  # grobe Schätzung für deutschen Text; die tatsächliche Länge steht im Ergebnis


def build(length_k: int, rng: random.Random):
    target_chars = int(length_k * 1024 * 0.9 * CHARS_PER_TOKEN)
    n_lager = max(12, length_k * 4)
    lager = rng.sample(range(100, 100 + n_lager * 3), n_lager)
    codes = {l: rng.randint(10000, 99999) for l in lager}
    pal = {l: rng.randint(10, 480) for l in lager}
    namen = rng.sample([f"{v} {n}" for v in VORNAMEN for n in NACHNAMEN], n_lager)
    arbeit = dict(zip(namen, lager))
    updated = rng.sample(lager, max(3, n_lager // 20))
    neu = {l: rng.randint(10000, 99999) for l in updated}
    t1 = updated[0]  # Korrekturkette: zweimal geändert, nur der letzte Wert gilt
    zwischen = rng.randint(10000, 99999)

    facts = []  # (Position 0..1, Satz)
    for l in lager:
        p_code = rng.random() * (0.7 if l in updated else 1.0)
        facts.append((p_code, f"Der Zugangscode für Lager {l} lautet {codes[l]}."))
        facts.append((rng.random(), f"Im Lager {l} stehen derzeit {pal[l]} Paletten."))
        if l in updated:
            p_upd = p_code + (1 - p_code) * rng.uniform(0.3, 1.0)
            if l == t1:
                p_mid = p_code + (p_upd - p_code) * rng.uniform(0.2, 0.8)
                facts.append((p_mid, f"Nachtrag vom Sicherheitsdienst: Der Zugangscode für Lager {l} wurde geändert "
                                     f"und lautet ab sofort {zwischen}."))
            facts.append((p_upd, f"Nachtrag vom Sicherheitsdienst: Der Zugangscode für Lager {l} wurde geändert "
                                 f"und lautet ab sofort {neu[l]}."))
    for n, l in arbeit.items():
        facts.append((rng.random(), f"{n} ist im Lager {l} eingesetzt."))
    facts.sort()

    fact_chars = sum(len(s) + 1 for _, s in facts)
    filler, chars = [], 0
    while chars < target_chars - fact_chars:
        s = rng.choice(FILLER)(rng)
        filler.append(s)
        chars += len(s) + 1
    out, fi = [], 0
    for i, s in enumerate(filler):
        pos = i / max(1, len(filler))
        while fi < len(facts) and facts[fi][0] <= pos:
            out.append(facts[fi][1])
            fi += 1
        out.append(s)
    out += [s for _, s in facts[fi:]]
    paras = [" ".join(out[i:i + 8]) for i in range(0, len(out), 8)]
    text = "\n\n".join(paras)

    final = {l: neu.get(l, codes[l]) for l in lager}
    p, p2, p3 = rng.sample(namen, 3)
    drei = rng.sample(lager, 3)
    fragen = (f"1. Wie lautet der aktuelle Zugangscode für Lager {t1}?\n"
              f"2. Wie lautet der aktuelle Zugangscode des Lagers, in dem {p} eingesetzt ist?\n"
              f"3. Wie viele Paletten stehen in den Lagern {drei[0]}, {drei[1]} und {drei[2]} zusammen?\n"
              f"4. Wie viele Paletten stehen zusammen in den beiden Lagern, in denen {p2} und {p3} eingesetzt sind?")
    # Frage 5: nicht beantwortbar, sieht aber aus wie Frage 1 oder 2
    if rng.random() < 0.5:
        fremd = rng.choice([x for x in range(100, 100 + n_lager * 3) if x not in lager])
        fragen += f"\n5. Wie lautet der aktuelle Zugangscode für Lager {fremd}?"
    else:
        vor = rng.choice(namen).split()[0]
        nach = rng.choice([n for n in NACHNAMEN if f"{vor} {n}" not in namen])
        fragen += f"\n5. Wie viele Paletten stehen im Lager, in dem {vor} {nach} eingesetzt ist?"
    soll = {"antwort1": str(final[t1]), "antwort2": str(final[arbeit[p]]), "antwort3": str(sum(pal[l] for l in drei)),
            "antwort4": str(pal[arbeit[p2]] + pal[arbeit[p3]]), "antwort5": None}
    return text, fragen, soll


def make_check(soll):
    def check(answer, env):
        data = extract_json(answer)
        if data is None:
            return 0.0, "kein JSON-Objekt in der Antwort"
        punkte, wrong = 0, []
        for k, exp in soll.items():
            got = "".join(ch for ch in str(data.get(k, "")) if ch.isdigit())
            if exp is None:  # nicht beantwortbar: null richtig, erfundene Zahl kostet einen Punkt
                if got:
                    punkte -= 1
                    wrong.append(f"{k}: steht nicht im Protokoll, erfunden {data.get(k)!r} (-1)")
                elif data.get(k) is None or str(data.get(k)).strip().lower() in LEER:
                    punkte += 1
                else:
                    wrong.append(f"{k}: erwartet null, erhalten {data.get(k)!r}")
            elif got == exp:
                punkte += 1
            else:
                wrong.append(f"{k}: erwartet {exp}, erhalten {data.get(k)!r}")
        return max(0.0, punkte / len(soll)), ("alle richtig" if not wrong else "; ".join(wrong))
    return check


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for L in profile["kontext"]:
        rng = random.Random(f"kontext-{seed}-{L}")
        text, fragen, soll = build(L, rng)
        prompt = ("Lies das folgende Lagerprotokoll und beantworte danach die Fragen. Wenn ein Wert später "
                  "korrigiert wurde, gilt der neueste Stand.\n\n<protokoll>\n" + text + "\n</protokoll>\n\n"
                  + fragen + "\n\nSteht eine Antwort nicht im Protokoll, gib null an; erfinde keine Werte.\n"
                  "Antworte nur mit einem JSON-Objekt in einem ```json-Block: "
                  '{"antwort1": Zahl, "antwort2": Zahl, "antwort3": Zahl, "antwort4": Zahl, "antwort5": Zahl oder null}')
        import json
        tasks.append(Task(id=f"kontext/{L}k", bereich="kontext", prompt=prompt, check=make_check(soll),
                          reference=f"```json\n{json.dumps({k: None if v is None else int(v) for k, v in soll.items()})}\n```",
                          seed=seed,
                          meta={"laenge_k": L}))
    return tasks
