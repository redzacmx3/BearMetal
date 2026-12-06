"""Schwere Code-Vorlagen (ab Aufgabensatz v2): mehr Regeln, mehr Randfälle, eigener Parser bzw. Algorithmus.

Gleiches Schema wie in code.py: Vorlage(rng) -> (Funktionsname, Beschreibung, Referenzcode, Testeingaben).
"""
import datetime as dt


def _ausdruck(rng):
    floor = rng.random() < 0.5
    power = rng.random() < 0.5
    div = ("`/` ist ganzzahlige Division, die zur nächstkleineren ganzen Zahl abrundet (wie // in Python, -7/2 = -4)"
           if floor else "`/` ist ganzzahlige Division, die Richtung null abschneidet (-7/2 = -3)")
    pw = ("`^` ist Potenz, bindet stärker als das Vorzeichen-Minus und ist rechtsassoziativ (-2^2 = -4, "
          "2^3^2 = 512). Direkt nach `^` darf kein Minus stehen; ein negativer Exponent wie 2^(0-1) ist ungültig. "
          if power else "")
    spec = ("Schreibe eine Python-Funktion `berechne(ausdruck: str)`, die einen Rechenausdruck mit ganzen Zahlen "
            "auswertet und eine int zurückgibt. Erlaubt sind nicht-negative ganze Zahlen, `+`, `-`, `*`, `/`"
            f"{', `^`' if power else ''}, runde Klammern und Leerzeichen. Es gilt Punkt vor Strich, gleiche Stufen "
            f"werden von links nach rechts ausgewertet. {div}. {pw}Ein Minus kann auch als Vorzeichen stehen, auch "
            "mehrfach (`--3` = 3, `2*-3` = -6). Gib None zurück bei ungültigem Ausdruck (unbekannte Zeichen, "
            "fehlende Operanden oder Klammern, zwei Zahlen ohne Operator, leere Eingabe) und bei Division durch null. "
            "eval und ähnliche Funktionen sind nicht erlaubt.")
    ref = AUSDRUCK_REF.replace("POWER", str(power)).replace("FLOOR", str(floor))

    def gen(d):
        if d == 0 or rng.random() < 0.25:
            n = str(rng.randint(0, 12))
            return ("-" + n) if rng.random() < 0.12 else n
        op = rng.choice(["+", "-", "*", "/"] + (["^"] if power else []))
        if op == "^":
            left, right = str(rng.randint(0, 4)), str(rng.randint(0, 3))
        else:
            left, right = gen(d - 1), gen(d - 1)
            if right.startswith("-") and rng.random() < 0.5:
                right = f"({right})"
        e = f"{left}{rng.choice(['', ' '])}{op}{rng.choice(['', ' '])}{right}"
        return f"({e})" if rng.random() < 0.35 else e

    cases = [[""], ["7"], ["2+3*4"], ["(2+3)*4"], ["-7/2"], ["7/0"], ["2+"], ["(3"], ["4 5"], ["3(4)"], ["--3"],
             ["2*-3"], ["1.5+1"], ["10-3-2"], ["100/10/5"]]
    cases += [["-2^2"], ["2^3^2"], ["2^-1"], ["2^(0-1)"], ["(-2)^2"]] if power else [["2^3"]]
    cases += [[gen(3)] for _ in range(25)]
    return "berechne", spec, ref, cases


AUSDRUCK_REF = '''def berechne(ausdruck):
    toks, i, s = [], 0, ausdruck
    while i < len(s):
        c = s[i]
        if c == " ":
            i += 1
            continue
        if c in "0123456789":
            j = i
            while j < len(s) and s[j] in "0123456789":
                j += 1
            toks.append(int(s[i:j]))
            i = j
            continue
        if c in "+-*/()" + ("^" if POWER else ""):
            toks.append(c)
            i += 1
            continue
        return None
    pos = 0

    class Fehler(Exception):
        pass

    def peek():
        return toks[pos] if pos < len(toks) else None

    def take():
        nonlocal pos
        pos += 1
        return toks[pos - 1]

    def expr():
        v = term()
        while peek() in ("+", "-"):
            op, w = take(), term()
            v = v + w if op == "+" else v - w
        return v

    def term():
        v = unary()
        while peek() in ("*", "/"):
            op, w = take(), unary()
            if op == "*":
                v = v * w
            elif w == 0:
                raise Fehler
            elif FLOOR:
                v = v // w
            else:
                q = abs(v) // abs(w)
                v = -q if (v < 0) != (w < 0) else q
        return v

    def unary():
        if peek() == "-":
            take()
            return -unary()
        return potenz()

    def potenz():
        b = atom()
        if POWER and peek() == "^":
            take()
            e = potenz()
            if e < 0:
                raise Fehler
            return b ** e
        return b

    def atom():
        t = peek()
        if isinstance(t, int):
            return take()
        if t == "(":
            take()
            v = expr()
            if peek() != ")":
                raise Fehler
            take()
            return v
        raise Fehler

    try:
        v = expr()
    except Fehler:
        return None
    return v if pos == len(toks) else None
'''


def _topo(rng):
    largest = rng.random() < 0.5
    pick = "die alphabetisch größte" if largest else "die alphabetisch kleinste"
    spec = ("Schreibe eine Python-Funktion `reihenfolge(abhaengigkeiten: dict)`. Die Schlüssel sind Aufgaben, die "
            "Werte Listen von Aufgaben, die vorher erledigt sein müssen. Aufgaben, die nur in den Listen vorkommen, "
            "gehören ebenfalls dazu. Gib eine Liste aller Aufgaben in einer gültigen Reihenfolge zurück. Sind "
            f"mehrere Aufgaben gleichzeitig möglich, kommt {pick} zuerst (normaler Zeichenkettenvergleich). "
            "Gibt es einen Zyklus, gib None zurück. Ein leeres Dictionary ergibt [].")
    ref = '''def reihenfolge(abhaengigkeiten):
    knoten = set(abhaengigkeiten)
    for vor in abhaengigkeiten.values():
        knoten.update(vor)
    rest = {k: set(abhaengigkeiten.get(k, [])) for k in knoten}
    out = []
    while len(out) < len(knoten):
        bereit = [k for k in knoten if k not in out and not rest[k]]
        if not bereit:
            return None
        k = MAXMIN(bereit)
        out.append(k)
        for n in knoten:
            rest[n].discard(k)
    return out
'''.replace("MAXMIN", "max" if largest else "min")
    names = ["a", "b", "c", "aa", "ab", "B", "x", "kaffee", "kochen", "Zug", "z"]
    cases = [[{}], [{"b": ["a"]}], [{"a": ["b"], "b": ["a"]}], [{"a": ["a"]}], [{"c": [], "a": [], "b": []}]]
    for _ in range(18):
        pool = rng.sample(names, rng.randint(2, 8))
        dep = {}
        for i, k in enumerate(pool):
            if rng.random() < 0.8:
                dep[k] = rng.sample(pool[:i], rng.randint(0, min(2, i))) if i else []
        if rng.random() < 0.2 and len(pool) > 2:
            dep.setdefault(pool[0], []).append(pool[-1])
        cases.append([dep])
    return "reihenfolge", spec, ref, cases


def _arbeitstage(rng):
    samstag = rng.random() < 0.5
    tage = "Montag bis Samstag" if samstag else "Montag bis Freitag"
    spec = ("Schreibe eine Python-Funktion `arbeitstage(start: str, ende: str, feiertage: list) -> int`. Datumswerte "
            "sind Zeichenketten im Format \"JJJJ-MM-TT\". Zähle die Arbeitstage von start bis ende, beide Tage "
            f"eingeschlossen. Arbeitstage sind {tage}, außer den Tagen in feiertage (die Liste kann Duplikate und "
            "Tage außerhalb des Zeitraums oder am Wochenende enthalten). Liegt start nach ende, zähle den Zeitraum "
            "von ende bis start und gib das Ergebnis negativ zurück.")
    ref = '''import datetime
def arbeitstage(start, ende, feiertage):
    a, b = datetime.date.fromisoformat(start), datetime.date.fromisoformat(ende)
    sign = 1
    if a > b:
        a, b, sign = b, a, -1
    frei = {datetime.date.fromisoformat(f) for f in feiertage}
    n, d = 0, a
    while d <= b:
        if d.weekday() < LIMIT and d not in frei:
            n += 1
        d += datetime.timedelta(days=1)
    return sign * n
'''.replace("LIMIT", "6" if samstag else "5")
    cases = [["2026-01-01", "2026-01-01", ["2026-01-01"]], ["2026-03-07", "2026-03-08", []],
             ["2026-05-01", "2026-04-27", ["2026-05-01", "2026-05-01"]]]
    for _ in range(18):
        a = dt.date(2026, 1, 1) + dt.timedelta(days=rng.randint(0, 360))
        b = a + dt.timedelta(days=rng.randint(-20, 60))
        fe = [(a + dt.timedelta(days=rng.randint(-5, 60))).isoformat() for _ in range(rng.randint(0, 5))]
        cases.append([a.isoformat(), b.isoformat(), fe + fe[:1]])
    return "arbeitstage", spec, ref, cases


def _lru(rng):
    spec = ("Schreibe eine Python-Funktion `lru_simulation(kapazitaet: int, zugriffe: list) -> list`, die einen "
            "LRU-Cache simuliert. Jeder Zugriff ist [\"get\", schluessel] oder [\"put\", schluessel, wert]. get liefert "
            "den Wert oder -1 und macht den Eintrag zum zuletzt benutzten. put legt an oder überschreibt und macht den "
            "Eintrag ebenfalls zum zuletzt benutzten; ist der Cache danach zu groß, fliegt der am längsten nicht "
            "benutzte Eintrag. Bei Kapazität 0 wird nichts gespeichert. Gib die Ergebnisse aller get-Zugriffe in "
            "Reihenfolge als Liste zurück.")
    ref = '''from collections import OrderedDict
def lru_simulation(kapazitaet, zugriffe):
    c, out = OrderedDict(), []
    for z in zugriffe:
        if z[0] == "get":
            if z[1] in c:
                c.move_to_end(z[1])
                out.append(c[z[1]])
            else:
                out.append(-1)
        else:
            if kapazitaet <= 0:
                continue
            c[z[1]] = z[2]
            c.move_to_end(z[1])
            if len(c) > kapazitaet:
                c.popitem(last=False)
    return out
'''
    cases = [[0, [["put", "a", 1], ["get", "a"]]], [1, [["put", "a", 1], ["put", "b", 2], ["get", "a"], ["get", "b"]]],
             [2, [["put", "a", 1], ["put", "b", 2], ["get", "a"], ["put", "c", 3], ["get", "b"], ["get", "a"]]],
             [2, [["put", "a", 1], ["put", "a", 5], ["put", "b", 2], ["put", "c", 3], ["get", "a"]]]]
    for _ in range(16):
        ops = []
        for _ in range(rng.randint(3, 25)):
            k = rng.choice("abcdef")
            ops.append(["get", k] if rng.random() < 0.45 else ["put", k, rng.randint(0, 99)])
        cases.append([rng.randint(1, 4), ops])
    return "lru_simulation", spec, ref, cases


TEMPLATES = [_ausdruck, _topo, _arbeitstage, _lru]
