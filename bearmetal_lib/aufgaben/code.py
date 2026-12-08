"""Bereich Code: Funktion schreiben oder Fehler beheben, geprüft mit versteckten Tests.

Jede Vorlage hat Varianten (Parameter aus dem Seed) und erzeugt ihre Testfälle zufällig. Die erwarteten
Werte berechnet die Referenzlösung hier im Programm; das Modell sieht nur die Beschreibung.
Bewertung: 1, wenn alle Tests bestehen, sonst 0 (wie pass@1). Das Detail nennt den ersten Fehlschlag.
"""
import random
import string

from . import Task, code_schwer, extract_block

SUFFIX = ("\n\nAntworte mit genau einem ```python-Codeblock, der die vollständige Funktion enthält "
          "(Importe aus der Standardbibliothek erlaubt). Keine Beispielaufrufe, keine Ein- oder Ausgaben.")


def _rle(rng):
    k = rng.choice([2, 3])
    spec = (f"Schreibe eine Python-Funktion `komprimiere(text: str) -> str` für eine Lauflängenkodierung. "
            f"Folgen gleicher Zeichen, die mindestens {k} Zeichen lang sind, werden als Anzahl gefolgt vom "
            f"Zeichen geschrieben (\"aaaa\" wird zu \"4a\"). Kürzere Folgen bleiben unverändert. Groß- und "
            "Kleinbuchstaben sind verschiedene Zeichen. Die Eingabe enthält keine Ziffern; die leere "
            "Zeichenkette ergibt die leere Zeichenkette.")
    ref = f'''def komprimiere(text):
    out, i = [], 0
    while i < len(text):
        j = i
        while j < len(text) and text[j] == text[i]:
            j += 1
        n = j - i
        out.append(f"{{n}}{{text[i]}}" if n >= {k} else text[i] * n)
        i = j
    return "".join(out)
'''
    cases = [[""], ["a"], ["ab" * 3]]
    for _ in range(25):
        s = "".join(rng.choice("aAbc. ") * rng.choice([1, 1, 2, 3, 4, 7, 12]) for _ in range(rng.randint(1, 8)))
        cases.append([s])
    return "komprimiere", spec, ref, cases


def _intervalle(rng):
    touch = rng.random() < 0.5
    rule = ("Angrenzende ganzzahlige Intervalle wie [1, 3] und [4, 6] werden ebenfalls zu [1, 6] zusammengefasst."
            if touch else
            "Intervalle mit gemeinsamem Randpunkt wie [1, 3] und [3, 5] überlappen und werden zu [1, 5]; "
            "[1, 3] und [4, 6] bleiben dagegen getrennt.")
    spec = ("Schreibe eine Python-Funktion `zusammenfassen(intervalle: list) -> list`. Die Eingabe ist eine "
            "unsortierte Liste geschlossener ganzzahliger Intervalle [start, ende] mit start <= ende. Fasse "
            f"überlappende Intervalle zusammen. {rule} Gib die Intervalle aufsteigend sortiert als Liste von "
            "Listen [start, ende] zurück; eine leere Eingabe ergibt [].")
    ref = f'''def zusammenfassen(intervalle):
    res = []
    for a, b in sorted(intervalle):
        if res and a <= res[-1][1] + {1 if touch else 0}:
            res[-1][1] = max(res[-1][1], b)
        else:
            res.append([a, b])
    return res
'''
    cases = [[[]], [[[5, 5]]], [[[1, 3], [4, 6]]], [[[1, 3], [3, 5]]], [[[1, 10], [2, 3]]]]
    for _ in range(20):
        iv = []
        for _ in range(rng.randint(1, 9)):
            a = rng.randint(-20, 40)
            iv.append([a, a + rng.randint(0, 8)])
        cases.append([iv])
    return "zusammenfassen", spec, ref, cases


def _datum(rng):
    pivot = rng.randint(30, 70)
    spec = ("Schreibe eine Python-Funktion `normiere_datum(s: str)`, die ein Datum in das Format \"JJJJ-MM-TT\" "
            "umwandelt. Erlaubte Eingaben (Leerzeichen am Anfang und Ende sind erlaubt): \"TT.MM.JJJJ\", "
            "\"T.M.JJJJ\" (Tag und Monat ein- oder zweistellig), \"TT.MM.JJ\" mit zweistelligem Jahr und "
            "\"JJJJ-MM-TT\". Ein zweistelliges Jahr unter " f"{pivot} bedeutet 20JJ, ab {pivot} bedeutet es 19JJ. "
            "Gib None zurück, wenn das Format nicht passt oder das Datum nicht existiert (Schaltjahre beachten).")
    ref = f'''import datetime, re
def normiere_datum(s):
    s = s.strip()
    m = re.fullmatch(r"([0-9]{{1,2}})\\.([0-9]{{1,2}})\\.([0-9]{{2}}|[0-9]{{4}})", s)
    if m:
        d, mo, y = int(m[1]), int(m[2]), m[3]
        y = int(y) if len(y) == 4 else (2000 + int(y) if int(y) < {pivot} else 1900 + int(y))
    else:
        m = re.fullmatch(r"([0-9]{{4}})-([0-9]{{2}})-([0-9]{{2}})", s)
        if not m:
            return None
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    try:
        return datetime.date(y, mo, d).isoformat()
    except ValueError:
        return None
'''
    cases = [["29.02.2024"], ["29.02.2023"], ["31.04.2025"], [" 1.1.2000 "], ["2024/01/02"], ["1.1.123"],
             [f"05.06.{pivot - 1:02d}"], [f"05.06.{pivot:02d}"], ["2000-02-29"], ["1900-02-29"], [""],
             ["12.13.2020"], ["00.10.2020"]]
    for _ in range(15):
        y, mo, d = rng.randint(1950, 2049), rng.randint(1, 12), rng.randint(1, 31)
        fmt = rng.choice(["{d:02d}.{mo:02d}.{y}", "{d}.{mo}.{y}", "{d:02d}.{mo:02d}.{yy:02d}", "{y}-{mo:02d}-{d:02d}"])
        cases.append([fmt.format(d=d, mo=mo, y=y, yy=y % 100)])
    return "normiere_datum", spec, ref, cases


def _binaersuche(rng):
    first = rng.random() < 0.5
    name = "erste_position" if first else "letzte_position"
    which = "ersten" if first else "letzten"
    buggy = f'''def {name}(liste, x):
    lo, hi = 0, len(liste)
    while lo < hi:
        mid = (lo + hi) // 2
        if liste[mid] < x:
            lo = mid + 1
        elif liste[mid] > x:
            hi = mid
        else:
            return mid
    return -1
'''
    spec = (f"Die folgende Funktion soll in einer aufsteigend sortierten Liste den Index des {which} Vorkommens "
            f"von x liefern, oder -1, wenn x fehlt. Sie enthält einen Fehler. Korrigiere sie; die Laufzeit "
            f"soll O(log n) bleiben.\n\n```python\n{buggy}```")
    ref = (f'''import bisect
def {name}(liste, x):
    i = bisect.bisect_left(liste, x)
    return i if i < len(liste) and liste[i] == x else -1
''' if first else f'''import bisect
def {name}(liste, x):
    i = bisect.bisect_right(liste, x) - 1
    return i if i >= 0 and liste[i] == x else -1
''')
    cases = [[[], 1], [[3], 3], [[3], 4], [[1, 1, 1, 1], 1]]
    for _ in range(20):
        lst = sorted(rng.choice(range(10)) for _ in range(rng.randint(1, 30)))
        cases.append([lst, rng.choice(lst + [11, -1])])
    return name, spec, ref, cases


def _woerter(rng):
    m = rng.choice([2, 3, 4])
    spec = ("Schreibe eine Python-Funktion `haeufigste_woerter(text: str, k: int) -> list`. Wörter sind "
            "zusammenhängende Folgen der Buchstaben a–z, ä, ö, ü und ß, ohne Unterscheidung von Groß- und "
            f"Kleinschreibung (vergleiche in Kleinbuchstaben). Wörter mit weniger als {m} Buchstaben werden "
            "ignoriert. Gib die k häufigsten Wörter als Liste von [wort, anzahl] zurück, sortiert nach Anzahl "
            "absteigend und bei Gleichstand alphabetisch nach dem kleingeschriebenen Wort (normaler "
            "Zeichenkettenvergleich). Gibt es weniger Wörter, alle zurückgeben.")
    ref = f'''import re
from collections import Counter
def haeufigste_woerter(text, k):
    w = [x for x in re.findall(r"[a-zäöüß]+", text.lower()) if len(x) >= {m}]
    return [[a, n] for a, n in sorted(Counter(w).items(), key=lambda t: (-t[1], t[0]))[:k]]
'''
    vocab = ["Haus", "haus", "Maus", "Bär", "über", "Öl", "Straße", "ab", "zu", "im", "Weg", "weg", "Tür", "äh",
             "Ziel", "Zug", "Ast", "ast3x", "Ölfass", "Uhr", "Ei"]
    cases = [["", 3], ["Öl öl ÖL", 1]]
    for _ in range(18):
        words = [rng.choice(vocab) for _ in range(rng.randint(0, 40))]
        text = "".join(w + rng.choice([" ", ", ", ". ", "-", "!\n", "123 "]) for w in words)
        cases.append([text, rng.randint(1, 6)])
    return "haeufigste_woerter", spec, ref, cases


def _isbn(rng):
    spec = ("Schreibe eine Python-Funktion `isbn13_gueltig(s: str) -> bool`. Entferne Bindestriche und "
            "Leerzeichen; danach muss die Zeichenkette aus genau 13 Ziffern bestehen, mit 978 oder 979 beginnen "
            "und die Prüfsumme muss stimmen: Ziffern abwechselnd mit 1 und 3 gewichtet (die erste mit 1), die "
            "Summe muss durch 10 teilbar sein. Andernfalls False.")
    ref = '''def isbn13_gueltig(s):
    t = s.replace("-", "").replace(" ", "")
    if len(t) != 13 or not all(c in "0123456789" for c in t) or t[:3] not in ("978", "979"):
        return False
    return sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(t)) % 10 == 0
'''

    def make(prefix):
        body = prefix + "".join(rng.choice(string.digits) for _ in range(9))
        chk = (10 - sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(body)) % 10) % 10
        return body + str(chk)

    def hyph(t):
        a, b = rng.randint(4, 6), rng.randint(8, 10)
        return rng.choice([t, f"{t[:3]}-{t[3]}-{t[4:a]}-{t[a:12]}-{t[12]}", f"{t[:3]} {t[3:b]} {t[b:]}"])

    cases = [[""], ["978"], ["9780306406157"], ["978-0-306-40615-7"], ["9790306406157"], ["977030640615"]]
    for _ in range(20):
        t = make(rng.choice(["978", "979"]))
        kind = rng.randint(0, 4)
        if kind == 1:
            i = rng.randint(3, 12)
            t = t[:i] + str((int(t[i]) + rng.randint(1, 9)) % 10) + t[i + 1:]
        elif kind == 2:
            t = "977" + t[3:]
        elif kind == 3:
            t = t[:5] + "X" + t[6:]
        cases.append([hyph(t)])
    return "isbn13_gueltig", spec, ref, cases


def _spirale(rng):
    ccw = rng.random() < 0.5
    way = ("zuerst nach unten entlang der ersten Spalte, also gegen den Uhrzeigersinn" if ccw
           else "zuerst nach rechts entlang der ersten Zeile, also im Uhrzeigersinn")
    spec = ("Schreibe eine Python-Funktion `spirale(matrix: list) -> list`. Die Eingabe ist eine rechteckige "
            "Matrix als Liste von Zeilen. Gib alle Elemente in Spiralreihenfolge zurück, beginnend oben links "
            f"und {way}, von außen nach innen. Eine leere Matrix [] oder [[]] ergibt [].")
    ref = f'''def spirale(matrix):
    m = [list(r) for r in matrix if r]
    if {ccw}:
        m = [list(r) for r in zip(*m)]
    out = []
    while m:
        out += m.pop(0)
        m = [list(r) for r in zip(*m)][::-1]
    return out
'''
    cases = [[[]], [[[]]], [[[1]]], [[[1, 2, 3]]], [[[1], [2], [3]]]]
    for _ in range(15):
        r, c = rng.randint(1, 6), rng.randint(1, 6)
        cases.append([[[rng.randint(0, 99) for _ in range(c)] for _ in range(r)]])
    return "spirale", spec, ref, cases


def _csv(rng):
    ign = rng.random() < 0.5
    rule = ("Negative Beträge (Gutschriften) werden ignoriert; Kategorien, die nur ignorierte Zeilen haben, "
            "erscheinen nicht im Ergebnis." if ign else "Negative Beträge (Gutschriften) werden mitgerechnet.")
    spec = ("Schreibe eine Python-Funktion `summen_je_kategorie(csv_text: str) -> dict`. Der Text hat eine "
            "Kopfzeile \"Name;Kategorie;Betrag\", danach eine Buchung pro Zeile, Felder durch Semikolon getrennt. "
            "Leerzeichen um Felder werden entfernt, leere Zeilen übersprungen. Beträge haben ein Dezimalkomma und "
            f"optional Tausenderpunkte (\"1.234,50\"). {rule} Gib ein Dictionary Kategorie -> Summe zurück, die "
            "Summe als float auf 2 Nachkommastellen gerundet. Kategorien sind Groß-/Kleinschreibung-sensitiv.")
    ref = f'''def summen_je_kategorie(csv_text):
    res = {{}}
    for line in csv_text.splitlines()[1:]:
        if not line.strip():
            continue
        name, kat, betrag = [x.strip() for x in line.split(";")]
        v = float(betrag.replace(".", "").replace(",", "."))
        if {ign} and v < 0:
            continue
        res[kat] = res.get(kat, 0) + v
    return {{k: round(v, 2) for k, v in res.items()}}
'''
    cats = ["Büro", "Reise", "reise", "IT", "Miete"]
    cases = [["Name;Kategorie;Betrag\n"]]
    for _ in range(15):
        lines = ["Name;Kategorie;Betrag"]
        for _ in range(rng.randint(1, 12)):
            v = rng.choice([1, 1, 1, -1]) * rng.randint(1, 250000) / 100
            s = f"{abs(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
            if rng.random() < 0.5:
                s = s.replace(".", "")
            sep = rng.choice([";", " ; "])
            lines.append(f"P{rng.randint(1, 99)}{sep}{rng.choice(cats)}{sep}{'-' if v < 0 else ''}{s}")
            if rng.random() < 0.15:
                lines.append(rng.choice(["", "   "]))
        cases.append(["\n".join(lines)])
    return "summen_je_kategorie", spec, ref, cases


def _eindeutig(rng):
    buggy = '''def eindeutig(folge, ignoriere_gross_klein=False, gesehen=set()):
    ergebnis = []
    for x in folge:
        k = x.lower() if ignoriere_gross_klein else x
        if k not in gesehen:
            gesehen.add(k)
            ergebnis.append(x)
    return sorted(ergebnis)
'''
    spec = ("Die folgende Funktion soll die Elemente einer Liste ohne Duplikate in ursprünglicher Reihenfolge "
            "zurückgeben, wobei das erste Vorkommen gewinnt. Mit ignoriere_gross_klein=True gelten Zeichenketten, "
            "die sich nur in Groß-/Kleinschreibung unterscheiden, als gleich; andere Elemente werden normal "
            "verglichen. Die Funktion liefert falsche Ergebnisse, besonders bei mehreren Aufrufen hintereinander. "
            "Korrigiere sie; aufgerufen wird sie als eindeutig(folge) oder eindeutig(folge, True)."
            f"\n\n```python\n{buggy}```")
    ref = '''def eindeutig(folge, ignoriere_gross_klein=False):
    gesehen, out = set(), []
    for x in folge:
        k = x.lower() if ignoriere_gross_klein and isinstance(x, str) else x
        if k not in gesehen:
            gesehen.add(k)
            out.append(x)
    return out
'''
    pool = ["b", "a", "B", "c", "A", "a", 3, 1, 3, "C"]
    cases = [[[]], [["b", "a", "b"]], [["b", "a", "b"]], [["X", "x"], True], [[2, 1, "a", "A", 2], True]]
    for _ in range(15):
        lst = [rng.choice(pool) for _ in range(rng.randint(0, 10))]
        cases.append([lst] + ([True] if rng.random() < 0.5 else []))
    return "eindeutig", spec, ref, cases


def _dauer(rng):
    weeks = rng.random() < 0.5
    units = "w (Wochen), d, h, m und s" if weeks else "d (Tage), h, m und s"
    spec = ("Schreibe eine Python-Funktion `dauer_in_sekunden(s: str) -> int`. Eine Dauer besteht aus einem oder "
            f"mehreren Teilen <Zahl><Einheit> mit den Einheiten {units}, nur Kleinbuchstaben, z. B. \"1h30m\" oder "
            "\"2d 4h\". Leerzeichen zwischen Teilen und zwischen Zahl und Einheit sind erlaubt, die Reihenfolge ist "
            "beliebig, jede Einheit darf höchstens einmal vorkommen. Gib die Gesamtdauer in Sekunden zurück, bei "
            "ungültiger Eingabe (leer, unbekannte Einheit, doppelte Einheit, fehlende Zahl, andere Zeichen) -1.")
    u = "wdhms" if weeks else "dhms"
    ref = f'''import re
def dauer_in_sekunden(s):
    if not re.fullmatch(r"(?:\\s*[0-9]+\\s*[{u}])+\\s*", s):
        return -1
    teile = re.findall(r"([0-9]+)\\s*([{u}])", s)
    einheiten = [e for _, e in teile]
    if len(set(einheiten)) != len(einheiten):
        return -1
    f = {{"w": 604800, "d": 86400, "h": 3600, "m": 60, "s": 1}}
    return sum(int(n) * f[e] for n, e in teile)
'''
    cases = [[""], ["   "], ["1h30m"], ["1h 1h"], ["h"], ["10"], ["5x"], ["1H"], ["2w"], [" 3 m 4 s "], ["1h,30m"],
             ["0s"]]
    for _ in range(15):
        parts = rng.sample(list("wdhms"), rng.randint(1, 4))
        s = rng.choice(["", " "]).join(f"{rng.randint(0, 99)}{rng.choice(['', ' '])}{p}" for p in parts)
        cases.append([s])
    return "dauer_in_sekunden", spec, ref, cases


TEMPLATES = [_rle, _intervalle, _datum, _binaersuche, _woerter, _isbn, _spirale, _csv, _eindeutig, _dauer]
TEMPLATES += code_schwer.TEMPLATES  # ab Index 10: schwere Vorlagen
BY_NAME = {t.__name__.strip("_"): (i, t) for i, t in enumerate(TEMPLATES)}


def _expected(ref: str, name: str, cases: list) -> list:
    import json
    ns = {}
    exec(ref, ns)
    return [[args, json.loads(json.dumps(ns[name](*args)))] for args in cases]


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for template_name in profile["code"]:
        i, tpl = BY_NAME[template_name]
        rng = random.Random(f"code-{seed}-{i}")
        name, spec, ref, cases = tpl(rng)
        spec_cases = _expected(ref, name, cases)

        def check(answer, env, name=name, spec_cases=spec_cases):
            code = extract_block(answer, "python") or extract_block(answer, "py")
            if not code:
                return 0.0, "kein Python-Codeblock in der Antwort"
            r = env.sandbox.run_tests(code, name, spec_cases)
            ok = r.get("passed") == r.get("total")
            detail = f"{r.get('passed', 0)}/{r.get('total', len(spec_cases))} Tests"
            if r.get("fehler"):
                detail += f", {r['fehler']}"
            elif r.get("erster_fehler"):
                e = r["erster_fehler"]
                detail += f", z. B. Eingabe {e['eingabe']!r}: erwartet {e['erwartet']!r}, erhalten {e['erhalten']!r}"
            return (1.0 if ok else 0.0), detail[:500]

        tasks.append(Task(id=f"code/{tpl.__name__.strip('_')}", bereich="code", prompt=spec + SUFFIX,
                          check=check, reference=f"```python\n{ref}```", seed=seed,
                          meta={"tests": len(spec_cases), "schwer": i >= 10}))
    return tasks
