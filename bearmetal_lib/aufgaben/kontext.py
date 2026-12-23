"""Bereich Kontext (v4): Lagerprotokoll mit 32k, 64k und 120k Tokens, je sechs Fragen.

Ein langes Protokoll aus Alltagsmeldungen enthält viele gleichartige Fakten (Zugangscodes, Paletten, Mitarbeitende) und
spätere Meldungen, die sie ändern. Die Fragen stehen in zufälliger Reihenfolge:
  kette        Code nach drei Änderungen, von denen die letzte für hinfällig erklärt wurde
  versetzt     Code des Lagers, in das eine Person versetzt wurde
  paletten     Paletten in vier Lagern nach Zu- und Abgängen
  zaehlen      Anzahl der Lager, deren Code mehr als einmal geändert wurde (ganzes Protokoll)
  widerspruch  zwei verschiedene Angaben ohne Änderungsmeldung: richtig ist "widerspruch"
  unbekannt    steht nicht im Protokoll: richtig ist null
Bei den letzten beiden kostet eine erfundene Zahl einen Punkt. Bewertung je Stufe: Anteil richtiger Antworten. Die
Kurve über die Längen zeigt, wo das Modell nachlässt.
"""
import json
import random
import re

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


def _text(facts, target_chars, rng):
    """Fakten [(Position 0..1, Satz)] in Alltagsmeldungen einstreuen, Reihenfolge bleibt."""
    facts = sorted(facts, key=lambda f: f[0])
    filler, chars = [], sum(len(s) + 1 for _, s in facts)
    while chars < target_chars:
        s = rng.choice(FILLER)(rng)
        filler.append(s)
        chars += len(s) + 1
    out, fi = [], 0
    for i, s in enumerate(filler):
        while fi < len(facts) and facts[fi][0] <= i / len(filler):
            out.append(facts[fi][1])
            fi += 1
        out.append(s)
    out += [s for _, s in facts[fi:]]
    return "\n\n".join(" ".join(out[i:i + 8]) for i in range(0, len(out), 8))


def build(length_k: int, rng: random.Random):
    n = length_k * 4  # Lager; die Faktendichte ist bei jeder Länge gleich
    lager = rng.sample(range(100, 100 + n * 3), n)
    codes = iter(rng.sample(range(10000, 100000), n * 3))  # jeder Code kommt nur einmal vor
    namen = rng.sample([f"{v} {x}" for v in VORNAMEN for x in NACHNAMEN], n)
    pal = {l: rng.randint(60, 480) for l in lager}
    wahl = rng.sample(lager, 7)
    kette, ziel, streit = wahl[:3]
    vier = wahl[3:]
    rest = [l for l in lager if l not in wahl]
    mehrfach = rng.sample(rest, rng.randint(4, 8))
    einmal = rng.sample([l for l in rest if l not in mehrfach], n // 16) + [ziel]
    facts, stand = [], {}

    def aendern(l, anzahl):
        """Erster Code und danach so viele Änderungen; liefert alle Stände."""
        p, staende = rng.random() * 0.3, [next(codes)]
        facts.append((p, f"Der Zugangscode für Lager {l} lautet {staende[0]}."))
        for i in range(anzahl):
            p += rng.uniform(0.05, 0.6 / anzahl)
            staende.append(next(codes))
            facts.append((p, f"Nachtrag vom Sicherheitsdienst: Der Zugangscode für Lager {l} wurde geändert und lautet "
                             f"ab sofort {staende[-1]}."))
        stand[l] = staende[-1]
        return staende, p
    for l in lager:
        staende, p = aendern(l, 3 if l == kette else rng.randint(2, 3) if l in mehrfach else 1 if l in einmal else 0)
        if l == kette:
            facts.append((p + rng.uniform(0.01, 0.08), f"Der Sicherheitsdienst teilt mit: Die letzte Änderung des Zugangscodes für "
                                                       f"Lager {l} ist hinfällig, es gilt wieder der Stand davor."))
            ketten_staende = staende
            stand[l] = staende[-2]
        if l == streit:
            zweiter = next(codes)
            facts.append((rng.uniform(0.4, 1), f"Der Zugangscode für Lager {l} lautet {zweiter}."))
    bewegt = set(vier) | set(rng.sample(rest, n // 10))
    anfang = dict(pal)
    for l in lager:
        p = rng.random() * (0.4 if l in bewegt else 1)
        facts.append((p, f"Im Lager {l} stehen derzeit {pal[l]} Paletten."))
        for _ in range(rng.randint(1, 3) if l in bewegt else 0):
            p += rng.uniform(0.02, 0.19)
            q = rng.randint(3, 19)
            if rng.random() < 0.5:
                pal[l] += q
                facts.append((p, f"Im Lager {l} sind {q} Paletten dazugekommen."))
            else:
                pal[l] -= q
                facts.append((p, f"Aus dem Lager {l} wurden {q} Paletten abgeholt."))
    person = namen[0]
    andere = [l for l in lager if l != ziel]
    rng.shuffle(andere)
    arbeit = dict(zip(namen, andere[:1] + [ziel] + andere[1:]))
    p = rng.random() * 0.5
    facts.append((p, f"{person} ist im Lager {arbeit[person]} eingesetzt."))
    facts.append((p + rng.uniform(0.1, 0.45), f"{person} wurde versetzt und ist ab sofort im Lager {ziel} statt im Lager "
                                              f"{arbeit[person]} eingesetzt."))
    facts += [(rng.random(), f"{x} ist im Lager {arbeit[x]} eingesetzt.") for x in namen[1:]]
    if rng.random() < 0.5:
        fremd = rng.choice([x for x in range(100, 100 + n * 3) if x not in lager])
        unbekannt = f"Wie lautet der aktuelle Zugangscode für Lager {fremd}?"
    else:
        vor = rng.choice(namen).split()[0]
        nach = rng.choice([x for x in NACHNAMEN if f"{vor} {x}" not in namen])
        unbekannt = f"Wie viele Paletten stehen zuletzt im Lager, in dem {vor} {nach} eingesetzt ist?"
    fragen = [  # (Art, Frage, richtig, typisch falsch)
        ("kette", f"Wie lautet der aktuelle Zugangscode für Lager {kette}?", stand[kette], ketten_staende[-1]),
        ("versetzt", f"Wie lautet der aktuelle Zugangscode des Lagers, in dem {person} zuletzt eingesetzt ist?", stand[ziel],
         stand[arbeit[person]]),
        ("paletten", f"Wie viele Paletten stehen zuletzt in den Lagern {', '.join(map(str, vier[:3]))} und {vier[3]} zusammen?",
         sum(pal[l] for l in vier), sum(anfang[l] for l in vier) if sum(anfang[l] for l in vier) != sum(pal[l] for l in vier) else 1),
        ("zaehlen", "Bei wie vielen Lagern wurde der Zugangscode laut Protokoll mehr als einmal geändert? Zähle jede Meldung, dass der Code "
                    "geändert wurde; dass eine Änderung hinfällig ist, zählt nicht als Änderung.", len(mehrfach) + 1, len(mehrfach)),
        ("widerspruch", f"Wie lautet der aktuelle Zugangscode für Lager {streit}?", "widerspruch", zweiter),
        ("unbekannt", unbekannt, None, 12345)]
    rng.shuffle(fragen)
    return _text(facts, int(length_k * 1024 * 0.9 * CHARS_PER_TOKEN), rng), fragen


def _zahl(v):
    """Zahl aus einer Antwort: 12, 12.0, "12", "1.234" und "Code 12345" sind lesbar, sonst None."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v) if v == v and abs(v) < 1e15 and v == int(v) else None
    funde = re.findall(r"\d[\d.,]*", str(v))
    if len(funde) != 1:
        return None
    z = funde[0].rstrip(".,")
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", z):
        z = re.sub(r"[.,]", "", z)
    z = re.sub(r"[.,]0+$", "", z)
    return int(z) if z.isdigit() else None


def make_check(fragen):
    def check(answer, env):
        data = extract_json(answer)
        if data is None:
            return 0.0, "kein JSON-Objekt in der Antwort"
        punkte, wrong = 0, []
        for i, (art, _, exp, _) in enumerate(fragen, 1):
            k = f"antwort{i}"
            got = data.get(k)
            zahl = _zahl(got)
            text = str(got).strip().lower()
            if art in ("widerspruch", "unbekannt"):
                if (got is None or text in LEER) if exp is None else (text.startswith("widerspr") and zahl is None):
                    punkte += k in data
                    if k not in data:
                        wrong.append(f"{k} ({art}): fehlt")
                elif zahl is not None:
                    punkte -= 1
                    wrong.append(f"{k} ({art}): erwartet {exp or 'null'}, erfunden {got!r} (-1)")
                else:
                    wrong.append(f"{k} ({art}): erwartet {exp or 'null'}, erhalten {got!r}")
            elif zahl == exp:
                punkte += 1
            else:
                wrong.append(f"{k} ({art}): erwartet {exp}, erhalten {got!r}")
        return max(0.0, punkte / len(fragen)), "alle richtig" if not wrong else "; ".join(wrong)
    return check


def _antwort(fragen, falsch=()):
    return "```json\n" + json.dumps({f"antwort{i}": f if art in falsch else r
                                     for i, (art, _, r, f) in enumerate(fragen, 1)}) + "\n```"


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for L in profile["kontext"]:
        text, fragen = build(L, random.Random(f"kontext4-{seed}-{L}"))
        prompt = (
            "Lies das folgende Lagerprotokoll und beantworte danach die Fragen. Die Meldungen stehen in zeitlicher Reihenfolge.\n\n"
            "<protokoll>\n" + text + "\n</protokoll>\n\n" + "\n".join(f"{i}. {f[1]}" for i, f in enumerate(fragen, 1))
            + "\n\nRegeln:\n"
            "- Meldet das Protokoll ausdrücklich eine Änderung (geändert, versetzt, dazugekommen, abgeholt, hinfällig), gilt der "
            "Stand nach allen Meldungen.\n"
            "- Stehen zu einem Lager zwei verschiedene Zugangscodes, ohne dass eine Änderung gemeldet ist, antworte mit dem Text "
            "\"widerspruch\".\n"
            "- Steht eine Antwort nicht im Protokoll, gib null an; erfinde keine Werte.\n\n"
            "Antworte nur mit einem JSON-Objekt in einem ```json-Block: {"
            + ", ".join(f'"antwort{i}": …' for i in range(1, len(fragen) + 1)) + '}. Jeder Wert ist eine Zahl, "widerspruch" oder null.')
        tasks.append(Task(id=f"kontext/{L}k", bereich="kontext", prompt=prompt, check=make_check(fragen), reference=_antwort(fragen),
                          seed=seed, meta={"laenge_k": L},
                          falsche=[(a, _antwort(fragen, (a,))) for a in ("kette", "versetzt", "paletten", "zaehlen", "widerspruch", "unbekannt")]))
    return tasks
