"""Bereich Agent (v5): mehrstufige Aufgaben mit Werkzeug-Aufrufen (OpenAI-Tools über llama-server).

Das Modell bekommt Werkzeuge für eine kleine Testumgebung und muss selbst entscheiden, was es nachschlägt, rechnet und
anlegt. Geprüft werden der Endzustand der Umgebung und die Schlussantwort.

  nachschub       Bestellungen nach Reichweite und Budget, Ersatzlieferant, ein Werkzeug fällt beim ersten Aufruf aus
  terminrunde     frühester gemeinsamer Termin für drei Personen und den kleinsten passenden Raum
  kulanz          sechs Tickets nach Richtlinie, Grenze je Kunde über 90 Tage
  storno_verlauf  sechs Mails mit Storno, Ergänzungen und Rücknahme, eine fremde Adresse und eine Vollmacht, die abläuft
  nur_nachsehen   bei sechs Bestellungen die Ursache finden; nur eine Änderung ist erlaubt, und nur unter einer Wertgrenze
  mahnlauf        Posten seitenweise lesen, richtige Mahnstufe und richtiger Betrag
Bewertung: Regelverstoß 0, sonst Anteil erreichter Ziele. Jedes Ziel verlangt eine Handlung, Nichtstun bringt nichts.

Szenario(rng, seed) -> (Daten, Auftrag, Werkzeuge, Aufrufe der Lösung, Prüfung, Schlussantwort, typische Fehler).
"""
import random

from . import Task
from .agent_kunden import SZENARIEN as KUNDEN
from .agent_planung import SZENARIEN as PLANUNG
from .agent_welt import Welt, tools

MAX_SCHRITTE = 40  # auch wer jedes Werkzeug einzeln aufruft, soll fertig werden
SZENARIEN = {**PLANUNG, **KUNDEN}


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for name in profile["agent"]:
        daten, prompt, wz, calls, check, ref, falsche = SZENARIEN[name](random.Random(f"agent5-{seed}-{name}"), seed)
        tasks.append(Task(id=f"agent/{name}", bereich="agent", prompt=prompt, check=check, reference=ref, seed=seed, tools=tools(wz),
                          world_factory=(lambda daten=daten, wz=wz, **_: Welt(daten, wz)), reference_calls=calls, falsche=falsche,
                          meta={"werkzeuge": len(wz), "max_schritte": MAX_SCHRITTE}))
    return tasks
