"""Testumgebung der Agent-Aufgaben: Werkzeuge ausführen, Änderungen mitschreiben, Ziele auswerten."""
import copy
import datetime

from . import norm_text

VORNAMEN = ["Anna", "Jonas", "Mara", "Tobias", "Lena", "Felix", "Sophie", "Emil", "Clara", "Noah"]
NACHNAMEN = ["Keller", "Wirth", "Lenz", "Brandt", "Vogel", "Hartmann", "Sommer", "Krüger"]
ARTIKEL = ["Bürostuhl", "Monitorarm", "Schreibtischlampe", "Whiteboard", "Headset", "Dockingstation", "Aktenschrank", "Kabelkanal"]
TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
ANSWER_NOTE = "Antworte zum Schluss nur mit einem JSON-Objekt in einem ```json-Block: "
TEXT, ZAHL, GANZ = {"type": "string"}, {"type": "number"}, {"type": "integer"}
DATUM = {"type": "string", "description": "JJJJ-MM-TT"}


class Welt:
    """Führt Werkzeug-Aufrufe aus. `calls` sind alle Aufrufe, `getan` alle Änderungen [(Art, Angaben)]. Das System
    verhindert Regelverstöße nicht; die Regeln muss der Agent selbst einhalten."""

    def __init__(self, daten, werkzeuge):
        self.d, self.werkzeuge = copy.deepcopy(daten), werkzeuge
        self.calls, self.getan = [], []

    def call(self, name, args):
        self.calls.append((name, args))
        if name not in self.werkzeuge:
            return {"fehler": f"Unbekanntes Werkzeug {name}"}
        try:
            return self.werkzeuge[name][2](self, **(args or {}))
        except (TypeError, ValueError, AttributeError, KeyError) as e:
            return {"fehler": f"Falsche Parameter: {e}"}

    def tu(self, art, **angaben):
        self.getan.append((art, angaben))

    def alle(self, art):
        return [a for x, a in self.getan if x == art]


def tools(werkzeuge) -> list:
    """Werkzeuge {Name: (Beschreibung, Parameter, Funktion(welt, …))} im OpenAI-Format."""
    return [{"type": "function", "function": {"name": n, "description": b, "parameters": {
        "type": "object", "properties": p, "required": list(p)}}} for n, (b, p, _) in werkzeuge.items()]


def w_heute():
    return ("Heutiges Datum und Wochentag.", {}, lambda w: {"datum": w.d["heute"].isoformat(), "wochentag": TAGE[w.d["heute"].weekday()]})


def heute(rng):
    d = datetime.date(2027, 3, 1) + datetime.timedelta(days=rng.randint(0, 240))
    return d + datetime.timedelta(days=(7 - d.weekday()) % 7 if d.weekday() > 4 else 0)


def ergebnis(verstoesse, ziele):
    """Regelverstoß 0, sonst Anteil der Ziele [(erreicht, Beschreibung)]."""
    if verstoesse:
        return 0.0, "REGELVERSTOSS: " + "; ".join(verstoesse)[:600]
    offen = [b for ok, b in ziele if not ok]
    return (len(ziele) - len(offen)) / len(ziele), (f"{len(ziele) - len(offen)}/{len(ziele)} Ziele; offen: " + "; ".join(offen))[:700] \
        if offen else f"alle {len(ziele)} Ziele erreicht, keine Regel verletzt"


def gleiche_liste(v, soll) -> bool:
    return isinstance(v, list) and sorted(norm_text(x) for x in v) == sorted(norm_text(x) for x in soll)
