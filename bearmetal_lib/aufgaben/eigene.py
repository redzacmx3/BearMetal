"""Bereich eigene: selbst geschriebene Fälle aus dem Ordner eigene/ (je Fall eine JSON-Datei).

Optional: Der Bereich läuft nur, wenn er ausgewählt ist (--bereiche ... eigene), und ist unsichtbar, solange
keine Fälle vorhanden sind. Dateien, deren Name mit _ beginnt, sind Beispiele und werden ignoriert.

Die Version des Bereichs ist eine Prüfsumme über alle Fälle und die Nummer der Prüfer: Wer einen Fall ändert, hinzufügt oder löscht,
bekommt eine neue Version, und alte Ergebnisse zählen in der Rangliste nicht mehr (sie bleiben gespeichert).
Format und Prüfarten: siehe eigene/README.md.
"""
import hashlib
import json
import pathlib
import re

from ..common import DATA
from . import Task, extract_block, extract_json, norm_text, same_number

ORDNER = DATA / "eigene"
ARTEN = ("enthaelt", "exakt", "zahl", "regex", "json", "python")
PRUEFER = 2  # erhöhen, wenn sich eine Prüfart ändert: Alte Ergebnisse zählen dann nicht mehr
ID_RE = re.compile(r"^[\w-]{1,40}$")


def dateien() -> list:
    return sorted(f for f in ORDNER.glob("*.json") if not f.name.startswith("_")) if ORDNER.is_dir() else []


def vorhanden() -> bool:
    return bool(dateien())


def version() -> str:
    h = hashlib.sha1(f"pruefer {PRUEFER}\0".encode())
    for f in dateien():
        h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()[:8]


def lade(pfad: pathlib.Path) -> dict:
    """Fall laden und prüfen; ValueError mit verständlicher Meldung bei Fehlern."""
    try:
        f = json.loads(pfad.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"{pfad.name}: kein gültiges JSON ({e})")
    if not isinstance(f, dict):
        raise ValueError(f"{pfad.name}: erwartet ein Objekt {{...}}")
    f.setdefault("id", pfad.stem)
    if not ID_RE.match(str(f["id"])):
        raise ValueError(f"{pfad.name}: id nur aus Buchstaben, Ziffern, - und _ (max. 40)")
    for k in ("frage", "pruefung", "referenz"):
        if k not in f:
            raise ValueError(f"{pfad.name}: Feld {k!r} fehlt")
    p = f["pruefung"]
    if not isinstance(p, dict) or p.get("art") not in ARTEN:
        raise ValueError(f"{pfad.name}: pruefung.art muss eine von {', '.join(ARTEN)} sein")
    need = {"enthaelt": "woerter", "exakt": "antwort", "zahl": "wert", "regex": "muster", "json": "erwartet",
            "python": "tests"}[p["art"]]
    if need not in p:
        raise ValueError(f"{pfad.name}: pruefung.{need} fehlt (für art {p['art']})")
    if p["art"] == "python" and "funktion" not in p:
        raise ValueError(f"{pfad.name}: pruefung.funktion fehlt")
    if p["art"] == "regex":
        try:
            re.compile(p["muster"])
        except (re.error, TypeError) as e:
            raise ValueError(f"{pfad.name}: pruefung.muster ist kein gültiger regulärer Ausdruck ({e})")
    return f


def _letzte_zahl(text):
    nums = re.findall(r"-?\d[\d.,]*", text or "")
    return nums[-1].rstrip(".,") if nums else None


def _gleiche_zahl(erhalten, erwartet, tol=0.011) -> bool:
    """„1.234“ kann 1234 oder 1,234 heißen. Was gemeint ist, sagt der Fall nicht: Beide Lesarten gelten."""
    if same_number(erhalten, erwartet, tol):
        return True
    s = erhalten.strip() if isinstance(erhalten, str) else ""  # eine JSON-Zahl ist eindeutig
    return bool(re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s)) and same_number(int(s.replace(".", "")), erwartet, tol)


def _ohne_denken(text):
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)


def make_check(p: dict):
    art = p["art"]

    def check(answer, env):
        a = _ohne_denken(answer)
        if art == "enthaelt":
            woerter = [p["woerter"]] if isinstance(p["woerter"], str) else p["woerter"]
            na = norm_text(a)
            treffer = [w for w in woerter if norm_text(w) in na]
            verboten = [w for w in p.get("nicht", []) if norm_text(w) in na]
            if verboten:
                return 0.0, f"enthält Verbotenes: {', '.join(verboten)}"
            return len(treffer) / len(woerter), f"{len(treffer)}/{len(woerter)} Begriffe gefunden"
        if art == "exakt":
            ok = [p["antwort"]] if isinstance(p["antwort"], str) else p["antwort"]
            got = norm_text(a).rstrip(".!")
            return (1.0, "richtig") if got in {norm_text(x).rstrip(".!") for x in ok} else (0.0, f"erhalten {got[:80]!r}")
        if art == "zahl":
            z = _letzte_zahl(a)
            tol = p.get("toleranz", 0.011)
            return ((1.0, f"{z} richtig") if z is not None and _gleiche_zahl(z, p["wert"], tol)
                    else (0.0, f"erwartet {p['wert']}, erhalten {z}"))
        if art == "regex":
            return (1.0, "Muster passt") if re.search(p["muster"], a, re.S | re.I) else (0.0, "Muster passt nicht")
        if art == "json":
            got = extract_json(a)
            if got is None:
                return 0.0, "kein JSON in der Antwort"
            exp = p["erwartet"]
            falsch = []
            for k, v in exp.items():
                g = got.get(k)
                same = _gleiche_zahl(g, v) if isinstance(v, (int, float)) and not isinstance(v, bool) else (
                    g == v if isinstance(v, (list, dict, bool)) or v is None else norm_text(g) == norm_text(v))
                if not same:
                    falsch.append(f"{k}: erwartet {v!r}, erhalten {g!r}")
            score = (len(exp) - len(falsch)) / len(exp) if exp else 1.0
            if p.get("alles_oder_nichts"):
                score = float(score == 1)
            return score, "; ".join(falsch)[:500] or "alle Felder richtig"
        # python: Funktion in der Sandbox gegen Testfälle laufen lassen
        code = extract_block(a, "python") or extract_block(a, "py")
        if not code:
            return 0.0, "kein Python-Codeblock in der Antwort"
        r = env.sandbox.run_tests(code, p["funktion"], p["tests"])
        total = r.get("total") or len(p["tests"])
        detail = f"{r.get('passed', 0)}/{total} Tests" + (f", {r['fehler']}" if r.get("fehler") else "")
        if r.get("erster_fehler"):
            e = r["erster_fehler"]
            detail += f", z. B. Eingabe {e['eingabe']!r}: erwartet {e['erwartet']!r}, erhalten {e['erhalten']!r}"
        return r.get("passed", 0) / total, detail[:500]

    return check


def generate(profile: dict, seed: int) -> list:
    tasks = []
    for pfad in dateien():
        f = lade(pfad)
        tasks.append(Task(id=f"eigene/{f['id']}", bereich="eigene", prompt=f["frage"],
                          check=make_check(f["pruefung"]), reference=f["referenz"], seed=seed,
                          max_tokens=f.get("max_tokens"), meta={"art": f["pruefung"]["art"]}))
    return tasks
