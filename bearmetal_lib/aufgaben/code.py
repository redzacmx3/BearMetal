"""Bereich Code (v3): eine Funktion schreiben oder berichtigen, geprüft mit versteckten Tests.

  ausdruck     Rechenausdruck auswerten (code_ausdruck.py)
  tabelle      kleine Tabellenkalkulation mit Kreisbezügen und Fehlern, die sich fortpflanzen
  arbeitszeit  Stempelzeiten über Mitternacht, Pflichtpausen
  vorlage      Textvorlage mit verschachtelten Blöcken
  verbindung   früheste Ankunft im Fahrplan
  drei_fehler  gegebenen Code mit drei eingebauten Fehlern berichtigen

Vorlage(rng, gerade) -> (Funktionsname, Beschreibung, Referenzcode, Testeingaben, Fehler). Fehler sind Ersetzungen
(Name, alt, neu) im Referenzcode: So sieht eine typische falsche Lösung aus. gerade schaltet eine Regel um, damit sich die
beiden Durchgänge unterscheiden. Der Generator sorgt dafür, dass die
Testeingaben jede davon entlarven. Die erwarteten Werte berechnet die Referenz; das Modell sieht nur die Beschreibung.
Bewertung: 1, wenn alle Tests bestehen, sonst 0. Das Detail nennt den ersten Fehlschlag.
"""
import ast
import json
import random

from . import Task, extract_block
from .code_ausdruck import ausdruck

SUFFIX = ("\n\nAntworte mit genau einem ```python-Codeblock, der die vollständige Funktion enthält "
          "(Importe aus der Standardbibliothek erlaubt). Keine Beispielaufrufe, keine Ein- oder Ausgaben.")


# ---------- tabelle ----------

TABELLE_REF = '''import re

def tabelle(zellen):
    def art(z):
        v = zellen.get(z)
        if v is None:
            return "leer"
        if v.startswith("="):
            return "formel"
        return "zahl" if re.fullmatch(r"-?[0-9]+", v) else "text"

    def bereich(a, b):
        return [chr(s) + str(z) for s in range(ord(a[0]), ord(b[0]) + 1) for z in range(int(a[1:]), int(b[1:]) + 1)]

    def zerlegen(f):
        teile = re.findall(r"(?:SUMME|ZWEITE)\\([A-Z][0-9]+:[A-Z][0-9]+\\)|[A-Z][0-9]+|[0-9]+|[-+*()]", f[1:].replace(" ", ""))
        einzeln, bereiche = [], []
        for t in teile:
            if ":" in t:
                bereiche += bereich(*t[t.index("(") + 1:-1].split(":"))
            elif t[0].isalpha():
                einzeln.append(t)
        return teile, einzeln, bereiche

    bezug = {z: zerlegen(v) for z, v in zellen.items() if art(z) == "formel"}

    def im_kreis(start):
        # Zelle liegt auf einem Kreis oder hängt von einem ab
        fertig, offen = set(), set()
        def geh(z):
            if z in offen:
                return True
            if z in fertig or z not in bezug:
                return False
            offen.add(z)
            treffer = any(geh(x) for x in bezug[z][1] + bezug[z][2])
            offen.discard(z)
            fertig.add(z)
            return treffer
        return geh(start)

    kreis = {z for z in bezug if im_kreis(z)}
    werte = {}

    def wert(z):
        if z in werte:
            return werte[z]
        a = art(z)
        if z in kreis:
            v = "#KREIS"
        elif a == "leer":
            v = 0
        elif a == "zahl":
            v = int(zellen[z])
        elif a == "text":
            v = zellen[z]
        else:
            v = rechne(z)
        werte[z] = v
        return v

    def rechne(z):
        teile, einzeln, _ = bezug[z]
        if any(isinstance(wert(x), str) for x in einzeln):
            return "#WERT"
        code = []
        for t in teile:
            if ":" in t:
                zs = bereich(*t[t.index("(") + 1:-1].split(":"))
                if any(wert(x) == "#WERT" and art(x) == "formel" for x in zs):
                    return "#WERT"
                zahlen = [wert(x) for x in zs if art(x) != "leer" and not isinstance(wert(x), str)]
                n = sum(zahlen) if t.startswith("SUMME") else FUNKTION
                code.append("(" + str(n) + ")")
            elif t[0].isalpha():
                code.append("(" + str(wert(t)) + ")")
            else:
                code.append(t.lstrip("0") or "0" if t.isdigit() else t)
        return eval("".join(code))

    return {z: wert(z) for z in zellen}
'''


def tabelle(rng, gerade):
    zweite = "MAX" if gerade else "ANZAHL"
    regel = {"MAX": "`MAX(A1:B3)` ist die größte Zahl im Bereich, 0 ohne Zahlen",
             "ANZAHL": "`ANZAHL(A1:B3)` zählt die Zellen im Bereich, die eine Zahl enthalten oder ergeben"}[zweite]
    spec = (
        "Schreibe eine Python-Funktion `tabelle(zellen: dict) -> dict` für eine kleine Tabellenkalkulation. Schlüssel sind "
        "Zellnamen von A1 bis F9, Werte sind Zeichenketten. Die Funktion liefert für jede übergebene Zelle das Ergebnis.\n\n"
        "- Eine ganze Zahl wie \"12\" oder \"-3\" ergibt eine int. Beginnt der Wert mit `=`, ist er eine Formel. Alles andere "
        "ist Text und bleibt unverändert.\n"
        "- Formeln enthalten nicht-negative ganze Zahlen, Bezüge wie B2, `+`, `-`, `*`, runde Klammern, Leerzeichen und die "
        "Funktionen unten; Punkt vor Strich. Ein Minus als Vorzeichen kommt nicht vor, alle Formeln sind richtig geschrieben.\n"
        "- Ein Bezug auf eine Zelle, die nicht übergeben wurde, zählt als 0.\n"
        "- `SUMME(A1:B3)` addiert alle Zahlen im Rechteck von der ersten bis zur letzten Zelle (die erste ist immer links "
        f"oben). {regel}. In diesen Bereichen werden Textzellen und nicht übergebene Zellen übergangen.\n"
        "- Ein Bezug außerhalb eines Bereichs auf eine Textzelle ergibt `\"#WERT\"`, auch bei `=A1`.\n"
        "- Liegt eine Formel auf einem Kreisbezug (auch über Bereiche) oder hängt sie direkt oder über andere Zellen von "
        "einem ab, ergibt sie `\"#KREIS\"`.\n"
        "- Verwendet eine Formel eine Zelle mit dem Ergebnis `\"#WERT\"`, auch in einem Bereich, ergibt sie ebenfalls "
        "`\"#WERT\"`. Kommt beides in Frage, gilt `\"#KREIS\"`.")
    ref = TABELLE_REF.replace("ZWEITE", zweite).replace(
        "FUNKTION", "max(zahlen, default=0)" if zweite == "MAX" else "len(zahlen)")

    def zelle(sp="ABCD", ze=5):
        return f"{rng.choice(sp)}{rng.randint(1, ze)}"

    def bereich():
        s = sorted(rng.sample("ABCD", 2)) if rng.random() < 0.6 else [rng.choice("ABCD")] * 2
        z = sorted([rng.randint(1, 5), rng.randint(1, 5)])
        return f"{rng.choice(['SUMME', zweite])}({s[0]}{z[0]}:{s[1]}{z[1]})"

    def formel():
        t = [rng.choice([zelle(), zelle(), str(rng.randint(0, 9)), bereich()])]
        for _ in range(rng.randint(0, 3)):
            y = rng.choice([zelle(), str(rng.randint(1, 9)), bereich() if rng.random() < 0.4 else zelle()])
            if rng.random() < 0.25:
                y = f"({y} {rng.choice('+-')} {rng.randint(1, 9)})"
            t.append(rng.choice(["+", "-", "*", " + ", " * "]) + y)
        return "=" + "".join(t)

    def blatt(anteil):
        out = {}
        for _ in range(rng.randint(6, 14)):
            x = rng.random()
            out[zelle()] = formel() if x < anteil else rng.choice(["Miete", "offen", "k. A."]) if x < anteil + 0.12 \
                else str(rng.randint(-20, 60))
        return out
    cases = [[{"A1": "2", "B1": "=A1*3+C9", "C1": "=SUMME(A1:B1)"}], [{"A1": "=B1", "B1": "=A1", "C1": "=A1+D1", "D1": "Text"}],
             [{"A1": "=A1"}], [{"A1": "x", "B1": "=A1", "C1": "=SUMME(A1:B1)", "D1": "=C1+1"}], [{}],
             [{"A1": "x", "A2": "5", "B1": "=SUMME(A1:A3)", "B2": f"={zweite}(A1:A3)*2"}],
             [{"A1": "1", "A2": "=SUMME(A1:A3)", "A3": "4", "B1": "=A2"}]]
    cases += [[blatt(0.35)] for _ in range(14)] + [[blatt(0.6)] for _ in range(8)]
    falsch = [("Text im Bereich gibt einen Fehler", 'wert(x) == "#WERT" and art(x) == "formel"', 'isinstance(wert(x), str)'),
              ("#WERT vor #KREIS", 'if z in kreis:\n            v = "#KREIS"',
               'if z in kreis:\n            v = "#WERT" if any(art(x) == "text" for x in bezug[z][1]) else "#KREIS"')]
    return "tabelle", spec, ref, cases, falsch


# ---------- arbeitszeit ----------

ARBEITSZEIT_REF = '''from datetime import datetime

def arbeitszeit(stempel):
    def zeit(s):
        return datetime.strptime(s, "%Y-%m-%d %H:%M")
    schichten = []
    for z, art in sorted(stempel, key=lambda s: zeit(s[0])):
        if art == "kommen":
            schichten.append([])
        if schichten:
            schichten[-1].append((zeit(z), art))
    out = []
    for s in schichten:
        tag = s[0][0].strftime("%Y-%m-%d")
        arten = [a for _, a in s]
        n = len(arten)
        gut = n >= 2 and n % 2 == 0 and arten[-1] == "gehen" and all(
            a == ("pause" if i % 2 else "weiter") for i, a in enumerate(arten[1:-1], 1))
        if not gut:
            out.append([tag, None])
            continue
        def minuten(a, b):
            return int((b - a).total_seconds() // 60)
        pausen = [minuten(s[i][0], s[i + 1][0]) for i in range(1, n - 1, 2)]
        arbeit = minuten(s[0][0], s[-1][0]) - sum(pausen)
        pflicht, grenze = (45, 540) if arbeit > 540 else (30, 360) if arbeit > 360 else (0, 0)
        fehlt = max(0, pflicht - sum(p for p in pausen if p >= 15))
        netto = arbeit - fehlt
        if SCHWELLE and fehlt:
            netto = max(netto, grenze)
        out.append([tag, netto])
    return out
'''


def arbeitszeit(rng, gerade):
    schwelle = gerade
    ende = ("Der Abzug endet an der Schwelle: Das Ergebnis sinkt durch ihn nie unter 540 Minuten (Schwelle 9 Stunden) bzw. "
            "360 Minuten (Schwelle 6 Stunden)." if schwelle else
            "Der Abzug gilt immer voll, auch wenn das Ergebnis dadurch unter die Schwelle fällt.")
    spec = (
        "Schreibe eine Python-Funktion `arbeitszeit(stempel: list) -> list`. Jeder Stempel ist "
        "[\"JJJJ-MM-TT HH:MM\", art] mit art \"kommen\", \"gehen\", \"pause\" (Pause beginnt) oder \"weiter\" (Pause endet). Die "
        "Liste ist unsortiert, keine zwei Stempel haben dieselbe Zeit. Schichten können über Mitternacht gehen.\n\n"
        "- Nach Zeit sortiert beginnt jedes \"kommen\" eine neue Schicht. Zu ihr gehören alle Stempel bis zum nächsten "
        "\"kommen\". Stempel vor dem ersten \"kommen\" werden ignoriert.\n"
        "- Eine Schicht ist vollständig, wenn auf \"kommen\" beliebig viele Paare \"pause\", \"weiter\" folgen und sie mit "
        "genau einem \"gehen\" endet. Sonst ist ihr Ergebnis None.\n"
        "- Arbeitszeit = Zeit von \"kommen\" bis \"gehen\" minus alle gestempelten Pausen.\n"
        "- Pflichtpause: 45 Minuten bei mehr als 9 Stunden Arbeitszeit, 30 Minuten bei mehr als 6 Stunden, sonst keine. "
        "Angerechnet werden nur gestempelte Pausen von mindestens 15 Minuten. Was zur Pflichtpause fehlt, wird von der "
        f"Arbeitszeit abgezogen. {ende}\n\n"
        "Gib je Schicht [Tag des \"kommen\" als \"JJJJ-MM-TT\", Minuten oder None] zurück, nach Zeit geordnet.")
    ref = ARBEITSZEIT_REF.replace("SCHWELLE", str(schwelle))

    def fall(arten=None):
        out, t = [], rng.randint(0, 20) * 1440 + rng.randint(300, 1380)

        def stempel(minute, art):
            tag, m = divmod(minute, 1440)
            out.append([f"2026-0{3 + tag // 28}-{tag % 28 + 1:02d} {m // 60:02d}:{m % 60:02d}", art])
        if rng.random() < 0.2:
            stempel(t - 200, "gehen")
        for _ in range(rng.randint(1, 4)):
            ziel = rng.choice([rng.randint(60, 350), 360, rng.randint(361, 389), rng.randint(390, 540), rng.randint(541, 584),
                               rng.randint(585, 700)])
            pausen = rng.choice([[], [], [rng.randint(5, 14)], [rng.randint(15, 29)], [rng.randint(5, 14), rng.randint(15, 40)],
                                 [15, 15], [rng.randint(30, 60)]])
            folge = [(t, "kommen")]
            stueck = ziel // (len(pausen) + 1)
            for p in pausen:
                t += stueck
                folge.append((t, "pause"))
                t += p
                folge.append((t, "weiter"))
            t += ziel - stueck * len(pausen)
            folge.append((t, "gehen"))
            if rng.random() < 0.22 and len(folge) > 1:
                folge.pop(rng.randrange(1, len(folge)))
            for z, a in folge:
                stempel(z, a)
            t += rng.randint(300, 1500)
        rng.shuffle(out)
        return [out]
    cases = [[[]], [[["2026-03-02 08:00", "kommen"], ["2026-03-02 14:00", "gehen"]]],
             [[["2026-03-02 22:00", "kommen"], ["2026-03-03 04:10", "gehen"]]],
             [[["2026-03-02 08:00", "kommen"], ["2026-03-02 17:20", "gehen"]]]] + [fall() for _ in range(26)]
    falsch = [("kurze Pausen angerechnet", "if p >= 15", "if p >= 0"),
              ("Schwelle verwechselt", f"if {schwelle} and fehlt:", f"if {not schwelle} and fehlt:")]
    return "arbeitszeit", spec, ref, cases, falsch


# ---------- vorlage ----------

VORLAGE_REF = r'''import re

def fuelle(vorlage, daten):
    teile, i = [], 0
    while i < len(vorlage):
        if vorlage.startswith("\\{{", i):
            teile.append(("text", "{{"))
            i += 3
        elif vorlage.startswith("{{", i):
            j = vorlage.find("}}", i)
            if j < 0:
                return None
            x = vorlage[i + 2:j]
            i = j + 2
            m = re.fullmatch(r"#(wenn|jede) ([a-z_]+)", x)
            if m:
                teile.append(m.groups())
            elif x in ("/wenn", "/jede", "sonst"):
                teile.append((x, None))
            elif x == "." or re.fullmatch(r"[a-z_]+", x):
                teile.append(("wert", x))
            else:
                return None
        else:
            teile.append(("text", vorlage[i]))
            i += 1

    pos = 0

    def block(ende):
        # Knotenliste bis zu einem der Endzeichen
        nonlocal pos
        out = []
        while pos < len(teile):
            art, x = teile[pos]
            pos += 1
            if art in ende:
                return out, art
            if art in ("/wenn", "/jede", "sonst"):
                raise ValueError
            if art == "wenn":
                a, schluss = block(("sonst", "/wenn"))
                b = []
                if schluss == "sonst":
                    b, _ = block(("/wenn",))
                out.append(("wenn", x, a, b))
            elif art == "jede":
                a, _ = block(("/jede",))
                out.append(("jede", x, a))
            else:
                out.append((art, x))
        if ende:
            raise ValueError
        return out, None

    try:
        baum, _ = block(())
    except ValueError:
        return None

    def suche(name, ebenen):
        for e in reversed(ebenen):
            if isinstance(e, dict):
                if name in e:
                    return e[name]
            elif name == ".":
                return e
        return None

    def ausgabe(knoten, ebenen):
        s = ""
        for k in knoten:
            if k[0] == "text":
                s += k[1]
            elif k[0] == "wert":
                w = suche(k[1], ebenen)
                s += UNBEKANNT if w is None else str(w)
            elif k[0] == "wenn":
                s += ausgabe(k[2] if suche(k[1], ebenen) else k[3], ebenen)
            else:
                liste = suche(k[1], ebenen)
                for e in liste if isinstance(liste, list) else []:
                    s += ausgabe(k[2], ebenen + [e])
        return s
    return ausgabe(baum, [daten])
'''


def vorlage(rng, gerade):
    unbekannt = "Ein unbekannter Name bleibt samt Klammern stehen." if gerade else "Ein unbekannter Name wird durch nichts ersetzt."
    spec = (
        "Schreibe eine Python-Funktion `fuelle(vorlage: str, daten: dict)`, die eine Textvorlage füllt und den Text "
        "zurückgibt. Namen bestehen aus Kleinbuchstaben a–z und Unterstrichen.\n\n"
        "- `{{name}}` wird durch den Wert ersetzt (Text oder ganze Zahl). " + unbekannt + "\n"
        "- `{{#wenn name}}…{{sonst}}…{{/wenn}}`: Der erste Teil erscheint, wenn der Wert vorhanden und nicht 0, \"\" oder "
        "eine leere Liste ist, sonst der zweite. `{{sonst}}` darf fehlen, dann erscheint im zweiten Fall nichts.\n"
        "- `{{#jede name}}…{{/jede}}` wiederholt den Inhalt für jedes Element der Liste. Ist ein Element ein dict, gelten darin "
        "zuerst seine Werte und danach die der umgebenden Ebenen, von innen nach außen. Sonst steht das Element unter `{{.}}`. Ist der "
        "Wert keine Liste oder unbekannt, erscheint nichts.\n"
        "- Blöcke dürfen beliebig verschachtelt sein.\n"
        "- `\\{{` (ein Rückstrich vor zwei Klammern) gibt `{{` als Text aus und beginnt nichts.\n"
        "- Gib None zurück, wenn die Vorlage fehlerhaft ist: ein Block ist nicht oder in falscher Reihenfolge geschlossen, "
        "`{{sonst}}` steht nicht direkt in einem wenn-Block oder doppelt, zu `{{` fehlt `}}`, oder zwischen den Klammern steht etwas anderes als "
        "oben beschrieben (auch zusätzliche Leerzeichen). Das gilt auch in Teilen, die nicht ausgegeben würden.\n"
        "- Aller übrige Text bleibt genau erhalten, auch Zeilenumbrüche und einzelne Klammern.")
    n1, n2, ort = rng.sample(["Anna", "Jonas", "Mara", "Emil", "Clara", "Noah"], 2) + [rng.choice(["Kiel", "Bremen", "Rostock"])]
    d = {"name": n1, "ort": ort, "rabatt": rng.choice([0, 5]), "leer": "", "posten": [
        {"titel": "Ventil", "menge": rng.randint(1, 9), "farben": ["rot", "blau"]},
        {"titel": "Filter", "menge": 0, "farben": [], "ort": "Lager"}, {"titel": "Kabel", "menge": rng.randint(2, 40)}],
        "tage": ["Mo", "Di"], "zahlen": [rng.randint(1, 9), 0], "chef": n2}
    gut = ["Hallo {{name}} aus {{ort}}{{fehlt}}!", "{{#wenn rabatt}}{{rabatt}} %{{sonst}}kein Rabatt{{/wenn}}",
           "{{#jede posten}}{{titel}}: {{menge}} ({{ort}})\n{{/jede}}", "{{#jede tage}}[{{.}} {{name}}]{{/jede}}",
           "{{#jede posten}}{{#wenn menge}}{{titel}}{{#jede farben}} {{.}}/{{titel}}{{/jede}}{{sonst}}ohne {{titel}}{{/wenn}};{{/jede}}",
           "\\{{name}} ist {{name}}", "a { b } }} {c}", "{{#jede name}}x{{/jede}}{{#jede fehlt}}y{{/jede}}-",
           "{{#wenn leer}}ja{{/wenn}}{{#wenn posten}}Liste{{/wenn}}", "{{#jede zahlen}}{{.}}{{#wenn chef}}{{chef}}{{/wenn}},{{/jede}}",
           "", "{{#wenn fehlt}}a{{sonst}}{{#wenn ort}}b{{sonst}}c{{/wenn}}{{/wenn}}", "{{#jede posten}}{{#jede tage}}{{titel}}{{.}} {{/jede}}{{/jede}}"]
    schlecht = ["{{#wenn name}}x", "{{/wenn}}", "{{#wenn name}}{{#jede tage}}{{/wenn}}{{/jede}}", "{{sonst}}",
                "{{#wenn name}}a{{sonst}}b{{sonst}}c{{/wenn}}", "{{name", "{{ name }}", "{{Name}}", "{{#wenn fehlt}}{{#jede tage}}{{/wenn}}",
                "{{#jede tage}}{{sonst}}{{/jede}}", "{{#falls name}}{{/falls}}", "{{#wenn leer}}{{name!}}{{/wenn}}",
                "{{#wenn name}}{{#jede tage}}{{sonst}}{{/jede}}{{/wenn}}"]
    mix = [rng.choice(gut[:10]) + rng.choice(["", " | ", "\n"]) + rng.choice(gut[:10]) for _ in range(8)]
    cases = [[v, d] for v in gut + schlecht + mix]
    falsch = [("äußere Ebenen vergessen", "for e in reversed(ebenen):", "for e in ebenen[-1:]:"),
              ("Rückstrich nicht beachtet", r'''if vorlage.startswith("\\{{", i):''', "if False:")]
    return "fuelle", spec, VORLAGE_REF.replace("UNBEKANNT", '"{{" + k[1] + "}}"' if gerade else '""'), cases, falsch


# ---------- verbindung ----------

VERBINDUNG_REF = '''def reise(fahrten, start, ziel, ab, umstieg):
    if start == ziel:
        return ERGEBNIS_START
    orte = {h[0] for f in fahrten for h in f}
    frueh = {start: ab}
    tage = range(-1, len(orte) + 3)
    geaendert = True
    while geaendert:
        geaendert = False
        for tag in tage:
            for halte in fahrten:
                drin = False
                for ort, an, weg in halte:
                    if drin and an + 1440 * tag < frueh.get(ort, 10 ** 9):
                        frueh[ort] = an + 1440 * tag
                        geaendert = True
                    if weg is None or ort not in frueh:
                        continue
                    warten = 0 if ort == start else umstieg
                    if weg + 1440 * tag >= frueh[ort] + warten:
                        drin = True
    return ERGEBNIS if ziel in frueh else -1
'''


def verbindung(rng, gerade):
    spec = (
        "Schreibe eine Python-Funktion `reise(fahrten: list, start: str, ziel: str, ab: int, umstieg: int) -> int`, die die "
        "früheste Ankunft in einem Fahrplan sucht. Zeiten sind Minuten seit Mitternacht.\n\n"
        "- Jede Fahrt ist eine Liste von Halten [ort, an, weg] in Fahrtrichtung. Beim ersten Halt ist an None, beim letzten ist "
        "weg None. Jeder Ort kommt in einer Fahrt höchstens einmal vor.\n"
        "- Alle Fahrten verkehren jeden Tag. Zeiten ab 1440 liegen nach Mitternacht des Tages, an dem die Fahrt begonnen hat "
        "(1500 ist 1:00 Uhr am Folgetag). Keine Fahrt dauert länger als 1440 Minuten.\n"
        "- Die Reise beginnt an einem beliebigen Tag um ab Uhr (0 bis 1439) am Ort start. Auch die Fahrten des Vortags, die nach "
        "Mitternacht noch unterwegs sind, können benutzt werden; gestern hat also dieselben Fahrten wie heute und morgen.\n"
        "- Am Ort start darf man jede Fahrt nehmen, die dort um ab oder später abfährt. An jedem anderen Ort braucht der Wechsel in "
        "eine andere Fahrt mindestens umstieg Minuten zwischen Ankunft und Abfahrt. Wer in derselben Fahrt sitzen bleibt, braucht "
        "keine Umsteigezeit. Man darf beliebig lange warten, auch über Tage.\n\n"
        + ("Gib zurück, wie viele Minuten nach ab man frühestens am Ort ziel ist. Bei start gleich ziel ist das Ergebnis 0, ohne "
           "mögliche Verbindung -1." if gerade else
           "Gib die früheste Ankunft am Ort ziel in Minuten seit Mitternacht des Reisetags zurück (kann über 1440 liegen). Bei "
           "start gleich ziel ist das Ergebnis ab, ohne mögliche Verbindung -1."))
    namen = ["Kiel", "Plön", "Eutin", "Lübeck", "Preetz", "Husum", "Heide", "Itzehoe"]

    def netz():
        orte = rng.sample(namen, rng.randint(4, 7))
        fahrten = []
        for _ in range(rng.randint(4, 9)):
            weg = rng.sample(orte, rng.randint(2, min(5, len(orte))))
            t = rng.choice([rng.randint(300, 1300), rng.randint(1250, 1439)])
            halte = [[weg[0], None, t]]
            for i, o in enumerate(weg[1:], 1):
                t += rng.randint(8, 70)
                an, t = t, t + rng.randint(1, 4)
                halte.append([o, an, None if i == len(weg) - 1 else t])
            fahrten.append(halte)
        a, b = rng.sample(orte, 2)
        return [fahrten, a, b, rng.choice([rng.randint(0, 90), rng.randint(300, 1439)]), rng.randint(5, 25)]
    k = [[["Kiel", None, 1420], ["Plön", 1450, 1452], ["Eutin", 1470, None]]]
    cases = [[k, "Plön", "Eutin", 5, 10], [k, "Kiel", "Eutin", 1421, 10], [k, "Eutin", "Kiel", 0, 5], [k, "Kiel", "Kiel", 77, 5],
             [k, "Kiel", "Eutin", 600, 10], [[], "Kiel", "Plön", 0, 5]] + [netz() for _ in range(34)]
    falsch = [("Fahrten des Vortags vergessen", "range(-1,", "range(0,"),
              ("Umsteigezeit auch beim Sitzenbleiben", "if weg + 1440 * tag >= frueh[ort] + warten:\n                        drin = True",
               "drin = weg + 1440 * tag >= frueh[ort] + warten"),
              ("ohne Umsteigezeit", "0 if ort == start else umstieg", "0")]
    ref = VERBINDUNG_REF.replace("ERGEBNIS_START", "0" if gerade else "ab").replace("ERGEBNIS", "frueh[ziel] - ab" if gerade else "frueh[ziel]")
    return "reise", spec, ref, cases, falsch


# ---------- drei_fehler ----------

LAGER_REF = '''def lagerwert(bewegungen):
    lager = {}      # Artikel -> Liste [Menge, Preis], älteste Schicht zuerst
    entnommen = {}  # Artikel -> Liste [Menge, Preis] in der Reihenfolge der Entnahme
    fehlmenge = {}
    einsatz = 0
    for b in sorted(bewegungen, key=lambda b: b[0]):
        art, artikel, menge = b[1], b[2], b[3]
        schichten = lager.setdefault(artikel, [])
        raus = entnommen.setdefault(artikel, [])
        if art == "zugang":
            schichten.append([menge, b[4]])
        elif art == "abgang":
            while menge > 0 and schichten:
                schicht = schichten[0]
                n = min(menge, schicht[0])
                schicht[0] -= n
                menge -= n
                einsatz += n * schicht[1]
                raus.append([n, schicht[1]])
                if schicht[0] == 0:
                    schichten.pop(0)
            if menge > 0:
                fehlmenge[artikel] = fehlmenge.get(artikel, 0) + menge
        elif art == "retoure":
            while menge > 0 and raus:
                letzte = raus[-1]
                n = min(menge, letzte[0])
                letzte[0] -= n
                menge -= n
                einsatz -= n * letzte[1]
                schichten.insert(0, [n, letzte[1]])
                if letzte[0] == 0:
                    raus.pop()
    wert = {}
    for artikel, schichten in lager.items():
        summe = 0
        for menge, preis in schichten:
            summe += menge * preis
        if schichten:
            wert[artikel] = summe
    return {"wert": wert, "einsatz": einsatz, "fehlmenge": fehlmenge}
'''
LAGER_FEHLER = [
    ("Fehlmenge überschrieben", "fehlmenge[artikel] = fehlmenge.get(artikel, 0) + menge", "fehlmenge[artikel] = menge"),
    ("Retoure ans Ende gelegt", "schichten.insert(0, [n, letzte[1]])", "schichten.append([n, letzte[1]])"),
    ("Retoure nicht vom Einsatz abgezogen", "                einsatz -= n * letzte[1]\n", ""),
    ("leere Schicht beendet die Entnahme", "if schicht[0] == 0:\n                    schichten.pop(0)",
     "if schicht[0] == 0:\n                    schichten.pop(0)\n                    break"),
]


def drei_fehler(rng, gerade):
    fehler = [("Eingabe wird umsortiert", "for b in sorted(bewegungen, key=lambda b: b[0]):",
               "bewegungen.sort(key=lambda b: b[0])\n    for b in bewegungen:")] + rng.sample(LAGER_FEHLER, 2)
    kaputt = LAGER_REF
    for _, alt, neu in fehler:
        assert kaputt.count(alt) == 1, alt
        kaputt = kaputt.replace(alt, neu)
    spec = (
        "Die folgende Python-Funktion bewertet ein Lager nach dem Verfahren „First in, first out“. Sie enthält genau drei "
        "Fehler. Finde und behebe sie und gib die ganze berichtigte Funktion zurück.\n\nSo soll sie arbeiten:\n"
        "- Jede Bewegung ist [datum, art, artikel, menge] oder beim Zugang [datum, \"zugang\", artikel, menge, preis]; datum ist "
        "\"JJJJ-MM-TT\", preis ganze Cent je Stück. Die Liste ist nicht sortiert; am selben Tag gilt die Reihenfolge der Liste. "
        "Die übergebene Liste darf nicht verändert werden.\n"
        "- \"zugang\" legt eine neue Schicht ins Lager.\n"
        "- \"abgang\" entnimmt aus den ältesten Schichten zuerst, bei Bedarf aus mehreren. Reicht der Bestand nicht, zählt der "
        "Rest zur Fehlmenge des Artikels; Fehlmengen addieren sich.\n"
        "- \"retoure\" legt zuletzt entnommene Ware zurück: die letzte Entnahme zuerst, zu ihrem alten Preis, vor die übrigen "
        "Schichten, sodass sie als Nächstes wieder entnommen wird. Der Wareneinsatz sinkt entsprechend. Was über die bisher "
        "entnommene Menge hinausgeht, wird ignoriert.\n"
        "- Ergebnis: \"wert\" (Lagerwert je Artikel mit Bestand), \"einsatz\" (Wert aller Entnahmen abzüglich Retouren) "
        "und \"fehlmenge\" (je Artikel, nur wenn es eine gibt).\n\n"
        f"```python\n{kaputt}```")

    def fall():
        art = rng.sample(["Ventil", "Filter", "Kabel"], rng.randint(1, 2))
        out = []
        for _ in range(rng.randint(5, 14)):
            a, x = rng.choice(art), rng.random()
            b = [f"2026-0{rng.randint(1, 6)}-{rng.randint(1, 28):02d}", "zugang" if x < 0.45 else "abgang" if x < 0.8 else "retoure",
                 a, rng.randint(1, 12)]
            out.append(b + [rng.randint(100, 900)] if b[1] == "zugang" else b)
        return [out]
    cases = [[[]]] + [fall() for _ in range(24)]
    # typische falsche Lösung: einer der drei Fehler bleibt drin
    return "lagerwert", spec, LAGER_REF, cases, [(f"nicht behoben: {n}", a, b) for n, a, b in fehler]


# ---------- Aufgaben bauen ----------

VORLAGEN = {"ausdruck": ausdruck, "tabelle": tabelle, "arbeitszeit": arbeitszeit, "vorlage": vorlage,
            "verbindung": verbindung, "drei_fehler": drei_fehler}


def _verbotenes(code):
    """Name einer Funktion, die Text als Code ausführt, sonst None. Selbst geschriebene Funktionen zählen nicht."""
    try:
        knoten = list(ast.walk(ast.parse(code)))
    except (SyntaxError, ValueError, RecursionError):
        return None  # scheitert gleich in der Sandbox
    eigene = {k.name for k in knoten if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for k in knoten:
        if isinstance(k, ast.Name) and k.id in {"eval", "exec", "compile", "literal_eval"} - eigene:
            return k.id
        if isinstance(k, ast.Attribute) and k.attr in {"eval", "exec", "literal_eval"} - eigene:
            return k.attr
    return None


def _ergebnisse(code: str, name: str, cases: list) -> list:
    ns = {}
    exec(code, ns)
    out = []
    for args in cases:
        eigene = json.loads(json.dumps(args))
        try:
            erg = json.loads(json.dumps(ns[name](*eigene)))
        except Exception as e:  # noqa: BLE001 - eine falsche Lösung darf abstürzen
            erg = f"!{type(e).__name__}"
        out.append((erg, eigene == args))
    return out


def _bauen(vorlage_, seed, name):
    """Aufgabe mit Testeingaben, die jeden der typischen Fehler entlarven."""
    for versuch in range(30):
        rng = random.Random(f"code3-{seed}-{name}-{versuch}")
        fn, spec, ref, cases, fehler = vorlage_(rng, seed % 2 == 0)
        soll = _ergebnisse(ref, fn, cases)
        assert not any(isinstance(e, str) and e.startswith("!") for e, _ in soll), (name, seed)
        falsch = []
        for titel, alt, neu in fehler:
            assert ref.count(alt) == 1, (name, alt)
            falsch.append((titel, ref.replace(alt, neu)))
        if all(_ergebnisse(code, fn, cases) != soll for _, code in falsch):
            return fn, spec, ref, [[a, e] for a, (e, _) in zip(cases, soll)], falsch
    raise RuntimeError(f"{name}, Seed {seed}: Testfälle entlarven nicht alle Fehler")


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for name in profile["code"]:
        fn, spec, ref, cases, falsch = _bauen(VORLAGEN[name], seed, name)

        def check(answer, env, fn=fn, cases=cases, fest=name == "drei_fehler", ohne_eval=name == "ausdruck"):
            code = extract_block(answer, "python") or extract_block(answer, "py")
            if not code:
                return 0.0, "kein Python-Codeblock in der Antwort"
            if ohne_eval and _verbotenes(code):
                return 0.0, f"{_verbotenes(code)} ist nicht erlaubt"
            r = env.sandbox.run_tests(code, fn, cases, eingaben_fest=fest)
            ok = r.get("passed") == r.get("total")
            detail = f"{r.get('passed', 0)}/{r.get('total', len(cases))} Tests"
            if r.get("fehler"):
                detail += f", {r['fehler']}"
            elif r.get("erster_fehler"):
                e = r["erster_fehler"]
                detail += f", z. B. Eingabe {e['eingabe']!r}: erwartet {e['erwartet']!r}, erhalten {e['erhalten']!r}"
            return (1.0 if ok else 0.0), detail[:700]

        tasks.append(Task(id=f"code/{name}", bereich="code", prompt=spec + SUFFIX, check=check,
                          reference=f"```python\n{ref}```", seed=seed, meta={"tests": len(cases)},
                          falsche=[(n, f"```python\n{c}```") for n, c in falsch]))
    return tasks
