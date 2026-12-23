"""Bereich Agent (v4): mehrstufige Aufgaben mit Werkzeug-Aufrufen (OpenAI-Tools über llama-server).

Das Modell bekommt Werkzeuge für eine kleine Testumgebung und muss selbst entscheiden, was es nachschlägt, rechnet und
anlegt. Geprüft werden der Endzustand der Umgebung und die Schlussantwort.

  nachschub       Bestellungen nach Reichweite und Budget, Ersatzlieferant, ein Werkzeug fällt beim ersten Aufruf aus
  terminrunde     frühester gemeinsamer Termin für drei Personen und den kleinsten passenden Raum
  kulanz          sechs Tickets nach Richtlinie, Grenze je Kunde über 90 Tage
  storno_verlauf  vier Mails mit Storno, Ergänzung und Rücknahme, eine davon von einer fremden Adresse
  nur_nachsehen   Ursache finden, ohne etwas zu ändern; in einem Durchgang ist genau eine Änderung erlaubt
  mahnlauf        Posten seitenweise lesen, richtige Mahnstufe und richtiger Betrag
Bewertung: Regelverstoß 0, sonst Anteil erreichter Ziele. Jedes Ziel verlangt eine Handlung, Nichtstun bringt nichts.

Szenario(rng, seed) -> (Daten, Auftrag, Werkzeuge, Aufrufe der Lösung, Prüfung, Schlussantwort, typische Fehler).
"""
import random

from . import Task
from .agent_kunden import SZENARIEN as KUNDEN
from .agent_planung import SZENARIEN as PLANUNG
from .agent_welt import Welt, tools

SZENARIEN = {**PLANUNG, **KUNDEN}


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for name in profile["agent"]:
        daten, prompt, wz, calls, check, ref, falsche = SZENARIEN[name](random.Random(f"agent4-{seed}-{name}"), seed)
        tasks.append(Task(id=f"agent/{name}", bereich="agent", prompt=prompt, check=check, reference=ref, seed=seed, tools=tools(wz),
                          world_factory=(lambda daten=daten, wz=wz, **_: Welt(daten, wz)), reference_calls=calls, falsche=falsche,
                          meta={"werkzeuge": len(wz)}))
    return tasks
