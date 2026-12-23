"""Code-Aufgabe ausdruck: Rechenausdruck mit eigenem Parser auswerten. Schema der Vorlagen siehe code.py."""


def ausdruck(rng, gerade):
    floor = rng.random() < 0.5
    power = gerade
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
    falsch = [("Division falsch gerundet", f"elif {floor}:", f"elif {not floor}:"),
              ("mehrfaches Vorzeichen nicht erkannt", "return -unary()", "return -potenz()")]
    return "berechne", spec, ref, cases, falsch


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
