"""Wie belastbar sind die Sterne? Kennzahlen aus den Einzelversuchen (attempts.json) der Aufgabenläufe.

- ci95: halbe Breite des 95-%-Bereichs in Sternen. Gerechnet über die Aufgaben (Mittel je Aufgabe über die
  Durchgänge), weil die Auswahl der Aufgaben die größte Unsicherheit ist. Grob: Liegen zwei Modelle weniger als
  etwa ihre ci95 auseinander, ist der Unterschied nicht belastbar.
- konstant: Anteil der Aufgaben, die in allen Durchgängen gelöst wurden (nur bei mindestens 2 Durchgängen).
  Für Agenten und Alltag wichtiger als der Mittelwert: klappt es jedes Mal?
- durchgaenge: Sterne je Durchgang, zeigt die Schwankung von Lauf zu Lauf.
"""
import math
import statistics
from collections import defaultdict


def _ci(values):
    values = [v for v in values if v is not None]
    if len(values) < 2:
        return None
    return 1.96 * statistics.stdev(values) / math.sqrt(len(values))


def kennzahlen(attempts) -> dict:
    """attempts: Liste von Einzelversuchen. Ergebnis: {(model, backend, bereich): {...}}"""
    by = defaultdict(lambda: defaultdict(dict))  # key -> aufgabe -> durchgang -> score
    for a in attempts:
        if "score" not in a:
            continue
        by[(a["model"], a["backend"], a["bereich"])][a["aufgabe"]][a.get("durchgang", 1)] = a["score"]
    out = {}
    for key, tasks in by.items():
        means = [statistics.mean(d.values()) for d in tasks.values()]
        reps = sorted({r for d in tasks.values() for r in d})
        multi = [d for d in tasks.values() if len(d) >= 2]
        per_rep = []
        for r in reps:
            xs = [d[r] for d in tasks.values() if r in d]
            per_rep.append(round(5 * statistics.mean(xs), 2))
        ci = _ci(means)
        out[key] = {"ci95": None if ci is None else round(5 * ci, 2),
                    "konstant": round(sum(all(v == 1 for v in d.values()) for d in multi) / len(multi), 3) if multi else None,
                    "durchgaenge": per_rep, "aufgaben": len(tasks)}
    return out


def backend_vergleich(attempts) -> list:
    """Vulkan gegen ROCm je Modell: gleiche Aufgabe, gleicher Durchgang, gleicher Lauf. Differenz in Sternen
    (positiv = Vulkan besser) mit 95-%-Bereich über die Aufgaben."""
    pairs = defaultdict(lambda: defaultdict(list))  # model -> (lauf, aufgabe) -> [diff]
    idx = {}
    for a in attempts:
        if "score" in a:
            idx[(a.get("_lauf"), a["model"], a["backend"], a["aufgabe"], a.get("durchgang", 1))] = a["score"]
    for (lauf, m, b, t, d), s in idx.items():
        if b == "vulkan" and (lauf, m, "rocm", t, d) in idx:
            pairs[m][(lauf, t)].append(s - idx[(lauf, m, "rocm", t, d)])
    out = []
    for m, tasks in pairs.items():
        diffs = [statistics.mean(v) for v in tasks.values()]
        delta = 5 * statistics.mean(diffs)
        ci = _ci(diffs)
        ci = None if ci is None else 5 * ci
        if ci is None:
            urteil = "zu wenig Daten"
        elif abs(delta) <= ci:
            urteil = "kein belastbarer Unterschied"
        else:
            urteil = ("Vulkan" if delta > 0 else "ROCm") + " belastbar besser"
        out.append({"model": m, "delta": round(delta, 2), "ci95": None if ci is None else round(ci, 2),
                    "aufgaben": len(diffs), "urteil": urteil})
    return sorted(out, key=lambda x: x["model"])
