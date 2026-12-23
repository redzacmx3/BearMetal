"""Aufgabensatz für bearmetal aufgaben: automatisch geprüfte Qualitätsaufgaben.

Jeder Bereich liefert über generate(profil, seed) eine Liste von Task-Objekten. Alle Daten entstehen aus
einem Zufallsgenerator mit festem Seed: gleicher Seed, gleiche Aufgaben; neuer Seed, neue Zahlen und Namen.
So kann ein Modell nichts auswendig kennen und jeder Lauf ist wiederholbar.

Eine Aufgabe bewertet sich selbst mit check(antwort, umgebung) -> (punkte 0..1, detail).
reference ist eine richtige Antwort; bearmetal.py aufgaben --selbsttest prüft damit alle Prüfer.
"""
import json
import re
from dataclasses import dataclass, field
from typing import Callable

SATZ = "aktuell"
SUITE_VERSION = "4"  # Bezeichnung des ganzen Satzes; für die Wertung zählt die Version je Bereich
# Version je Bereich: steigt nur, wenn sich Aufgaben oder Bewertung dieses Bereichs ändern. Ergebnisse
# unveränderter Bereiche bleiben dadurch gültig und müssen nicht neu gemessen werden.
VERSIONEN = {"code": "3", "extraktion": "4", "kontext": "4", "agent": "4", "anweisungen": "2", "werkstatt": "3"}
# Der Stand davor (0.7.0): in der Rangliste noch wählbar, aber nicht mehr messbar
VERSIONEN_V3 = {"code": "2", "extraktion": "3", "kontext": "3", "agent": "3", "anweisungen": "1", "werkstatt": "2"}

# Profile: welche Aufgaben je Bereich und wie oft jede läuft (mit Seed, Seed + 1, …). Nur „voll“ zählt in der
# Rangliste; „schnell“ ist ein Probelauf und dient Vergleichen und Auto-Tuning.
PROFILES = {
    "schnell": {"wiederholungen": 1, "code": ["tabelle", "drei_fehler"],
                "extraktion": ["bestellverlauf", "feststand", "sammelrechnung", "abgleich"], "kontext": [32],
                "agent": ["kulanz", "nur_nachsehen"], "anweisungen": ["geaendert", "zwei_fassungen", "bedingt"],
                "werkstatt": ["fehlvermutung"]},
    "voll": {"wiederholungen": 2,
             "code": ["ausdruck", "tabelle", "arbeitszeit", "vorlage", "verbindung", "drei_fehler"],
             "extraktion": ["bestellverlauf", "feststand", "sammelrechnung", "abgleich"], "kontext": [32, 64, 120],
             "agent": ["nachschub", "terminrunde", "kulanz", "storno_verlauf", "nur_nachsehen", "mahnlauf"],
             "anweisungen": ["geaendert", "zwei_fassungen", "uebersicht", "bedingt"],
             "werkstatt": ["fehlvermutung", "zwischenspeicher", "rundung", "teilretoure", "ablage"]},
}


def anzahl(profil: str, bereich: str) -> int:
    """Aufgaben eines Durchgangs in diesem Bereich."""
    return len(PROFILES[profil].get(bereich, ()))


@dataclass
class Task:
    id: str
    bereich: str
    prompt: str
    check: Callable  # (antwort: str, umgebung) -> (float, str)
    reference: str
    seed: int = 0
    max_tokens: int = None
    meta: dict = field(default_factory=dict)
    # nur Agenten-Aufgaben: Werkzeuge (OpenAI-Format), frische Testumgebung je Versuch,
    # und die Aufrufe einer richtigen Lösung für den Selbsttest
    tools: list = None
    world_factory: Callable = None
    reference_calls: list = None
    # typische Fehler, die nicht die volle Punktzahl bekommen dürfen: [(Name, Antwort)], mit Werkzeugen
    # [(Name, Aufrufe, Antwort)]; eine Antwort darf auch eine Funktion der Testumgebung sein
    falsche: list = field(default_factory=list)


def extract_block(text: str, lang: str):
    """Letzten Codeblock der Sprache lang (oder ohne Angabe) holen."""
    blocks = re.findall(r"```[ \t]*([A-Za-z0-9_+-]*)[^\n]*\n(.*?)```", text, re.S)
    hits = [b for l, b in blocks if l.lower() == lang] or [b for l, b in blocks if not l]
    return hits[-1].strip() if hits else None


def extract_json(text: str):
    """JSON aus der Antwort holen: zuerst ```json-Block, sonst das letzte {...} im Text."""
    block = extract_block(text, "json")
    candidates = [block] if block else []
    depth, start = 0, None
    spans = []
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0:
                spans.append(text[start:i + 1])
    candidates += reversed(spans)
    for c in candidates:
        try:
            v = json.loads(c)
            if isinstance(v, dict):
                return v
        except (json.JSONDecodeError, TypeError):
            continue
    return None


def norm_text(v) -> str:
    return re.sub(r"\s+", " ", str(v)).strip().casefold() if v is not None else ""


def same_number(a, b, tol=0.011) -> bool:
    try:
        if isinstance(a, str):
            a = a.replace("€", "").replace("kg", "").strip()
            if re.fullmatch(r"-?\d{1,3}(\.\d{3})+", a) and abs(float(a.replace(".", "")) - float(b)) <= tol:
                return True  # „9.000“ kann neuntausend heißen
            a = a.replace(".", "").replace(",", ".") if re.fullmatch(r"-?[\d.]+,\d+", a) else a
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return False


def generate(bereich: str, profil: str, seed: int) -> list:
    from . import agent, anweisungen, code, eigene, extraktion, kontext, werkstatt
    mod = {"code": code, "extraktion": extraktion, "kontext": kontext, "agent": agent, "anweisungen": anweisungen,
           "werkstatt": werkstatt, "eigene": eigene}[bereich]
    return mod.generate(PROFILES[profil], seed)


BEREICHE = ["code", "extraktion", "kontext", "agent", "anweisungen", "werkstatt"]  # laufen standardmäßig
OPTIONAL = ["eigene"]  # nur auf Wunsch, und nur sichtbar, wenn es Fälle gibt


def bereiche_alle() -> list:
    """Standardbereiche plus optionale, die Inhalt haben. Setzt dabei die Version von eigene (Prüfsumme)."""
    from . import eigene
    if eigene.vorhanden():
        VERSIONEN["eigene"] = eigene.version()
        return BEREICHE + ["eigene"]
    VERSIONEN.pop("eigene", None)
    return list(BEREICHE)
