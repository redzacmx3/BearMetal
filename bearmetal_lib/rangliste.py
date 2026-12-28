"""BearMetal rangliste: Bestenlisten über alle Läufe, mit Filtern.

Ohne --nach zeigt der Befehl die Sieger jeder Wertung. Mit --nach kommt die vollständige Rangliste.

Wertungen (--nach):
  gesamt      Qualität, Tempo und Effizienz gewichtet (Standard 50/30/20, --gewichte)
  qualitaet   Ø Sterne über alle Qualitätsaufgaben (jede Aufgabe zählt gleich, egal wie oft gelaufen)
  tempo       Tempo-Index 0–100: Generierung, Prompt-Verarbeitung, Agenten-Schleife, Antwortzeit,
              jeweils relativ zum Besten der Auswahl (ohne Parcours: tok/s aus den Qualitätsaufgaben);
              Antwortzeiten unter 0,5 s gelten als gleich schnell
  effizienz   Energie je Aufgabe, logarithmisch gegen den Sparsamsten (10-mal mehr Strom = halbe Punkte),
              mal einem Qualitätsfaktor: ab --min-sterne (Standard 3,5) steigend, eine Stufe höher voll.
              Wer liefert brauchbare Ergebnisse mit dem wenigsten Strom?
  vram        geringster VRAM-Bedarf (Spitze bei vollem Kontext)
  korrektheit kleinste KL-Divergenz zu Vulkan f16 (KV wie in der models.ini; alte Läufe: Perplexity-Abweichung)
  <aufgabe>   eine Qualitätsaufgabe, z. B. werkstatt, schreiben oder lachsfang (Sterne, dann Dauer)
  chat, pp, agent-zeit, gen, vision   eine Parcours-Disziplin (agent: Sterne der Agenten-Aufgaben)

Mit --empfehlung: Empfehlung je Einsatzgebiet (Programmieren, Agenten, Büro, lange Texte, Kreativ/Visuell,
schneller Chat, sparsam, Allrounder), jeweils das beste Modell und eine schnellere Alternative mit fast
gleicher Qualität.

Einträge sind Kombinationen aus Modell und Backend; --pro-modell behält je Modell nur das bessere Backend.

Beispiele:
  python3 bearmetal.py rangliste
  python3 bearmetal.py rangliste --nach gesamt
  python3 bearmetal.py rangliste --nach effizienz --min-sterne 4
  python3 bearmetal.py rangliste --nach tempo --backend vulkan --max-vram 24
  python3 bearmetal.py rangliste --nach gesamt --gewichte 70 20 10 --pro-modell
  python3 bearmetal.py rangliste --nach lachsfang --modell Qwen
  python3 bearmetal.py rangliste --empfehlung --max-vram 24
"""
import argparse
import csv
import functools
import html
import json
import math
import statistics
import threading
from collections import defaultdict

from . import aufgaben as A
from . import ratings as rt
from . import fassungen, streuung
from . import ui
from .fassungen import AKTUELL
from .aufgaben_v2 import VERSIONEN as VERSIONEN_V2
from .common import RESULTS, json_lesen, llama_ausfall

# collect() hinterlegt Profil, Lücken und Versionen in den Variablen darunter. Der Server beantwortet Anfragen
# gleichzeitig: Wer sie nach collect() noch braucht, hält die Sperre bis zum Schluss (@exklusiv).
_sperre = threading.RLock()


def exklusiv(fn):
    @functools.wraps(fn)
    def mit_sperre(*a, **k):
        with _sperre:
            return fn(*a, **k)
    return mit_sperre


VERSIONEN_GEWERTET = {}
# Gewicht je Bereich im Qualitäts-Index: alltagsnahe, schwer zu fälschende Bereiche zählen mehr. Fehlende
# Bereiche zählen nicht als 0, sie fallen heraus; die Spalte „Abdeck.“ zeigt, auf wie vielen Bereichen der Wert
# beruht. Unbekannte Bereiche (z. B. alte Aufgaben) zählen 1.
GEWICHTE = {"werkstatt": 1.5, "agent": 1.5, "code": 1.0, "extraktion": 1.0, "kontext": 1.0, "anweisungen": 1.0,
            "eigene": 1.0, "lachsfang": 0.5, "schreiben": 0.5}
FEHLT_AKTUELL = set()  # (Modell, Backend, Bereich): nur ältere Versionen vorhanden, daher nicht gewertet
# Profile: „schnell“ (alle Modelle, kurz) und „voll“ (schwerer, drei Durchgänge). Eine Rangliste wertet je
# Bereich nur ein Profil, sonst wirken Einträge mit den leichteren Aufgaben besser.
PROFILE = {"schnell": "Schnell", "voll": "Voll · Deep Dive"}
PROFIL_AKTIV = ["voll"]
# Wählbare Aufgabensätze. „aktuell“ wertet genau die Versionen aus dem Programm, die anderen den alten Stand.
SAETZE = {"aktuell": "aktuell (ab 0.8.0)", "v3": "v3 (bis 0.7.0)", "v2": "v2 (eingefroren)"}
SATZ_AKTIV = ["aktuell"]
PROFIL_BEREICHE = {}  # Bereich -> gewertetes Profil (weicht ab, wenn das gewählte dort fehlt)
UNVOLLSTAENDIG = []  # (Modell, Backend, fehlende Bereiche): im gewählten Profil nicht vollständig
PERF_KINDS = {"parcours", "korrektheit"}
# Bereiche, deren Sterne nur vom Modell abhängen: läuft nur auf einem Backend, gilt für beide
BACKEND_UNABHAENGIG = {"schreiben"}
ARCHIV_KINDS = {"giraffe"}  # bleiben gespeichert und ansehbar, zählen aber nicht mehr (ersetzt durch lachsfang)

# Parcours-Kennzahlen: (Schlüssel, Bezeichnung, Einheit, höher_ist_besser)
PERF = [("gen_tg", "Generierung", "tok/s", True), ("pp", "Prompt", "tok/s", True),
        ("agent_s", "Agent", "s", False), ("chat_ttft", "Antwortzeit", "s", False),
        ("vision_ttft", "Vision", "s", False)]
DISCIPLINES = {"chat": "chat_ttft", "pp": "pp", "agent-zeit": "agent_s", "gen": "gen_tg", "vision": "vision_ttft"}
ANTWORT_AUFGABE = "anweisungen"  # kurze Anfragen, an ihnen misst „Schneller Chat“ die ganze Antwortzeit
TEMPO_KEYS = ["gen_tg", "pp", "agent_s", "chat_ttft"]
# darunter merkt man keinen Unterschied; sonst zählt 0,1 gegen 0,2 s wie doppeltes Tempo
TEMPO_BODEN = {"chat_ttft": 0.5}
# Effizienz: Faktor 10 mehr Energie kostet die Hälfte der Punkte, Faktor 100 alle
EFF_DEKADEN = 2.0
EFF_RAMPE = 1.0  # Sterne von „Effizienz beginnt zu zählen“ bis „zählt voll“
LOWER_BETTER = {k for k, _, _, hi in PERF if not hi}


def _gewichtet(per_task):
    w = {t: GEWICHTE.get(t, 1.0) for t in per_task}
    return sum(w[t] * v for t, v in per_task.items()) / sum(w.values()) if per_task else None


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def _geo(xs):
    xs = [x for x in xs if x]
    return math.exp(sum(map(math.log, xs)) / len(xs)) if xs else None


# ---------- Daten sammeln ----------

def _ver(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def filter_suite(items: list, satz: str = None, profil: str = None) -> list:
    """Automatisch geprüfte Aufgaben: je Bereich zählt nur eine Version (jeder Bereich hat seine eigene). Im aktuellen
    Satz ist das die aus dem Programm; satz="v3" nimmt die neueste bis 0.7.0.
    Mit profil zählt je Bereich nur dieses Profil; gibt es im Bereich gar keinen Lauf damit, das andere (für
    alle gleich, damit innerhalb eines Bereichs nie gemischt wird). Ohne profil je Modell, Backend und Bereich
    das größte vorhandene. Ältere Läufe bleiben gespeichert, fließen aber nicht mehr ein, damit leichtere oder
    anders bewertete Aufgaben nichts verfälschen.
    satz="v2" wertet stattdessen den eingefrorenen Satz v2 (alle Bereiche in Version 2)."""
    # eigene Fälle: nur Ergebnisse zur aktuellen Fallsammlung (Prüfsumme), ohne Fälle oder bei v2 gar nicht
    eigene_v = None if satz == "v2" else ("eigene" in A.bereiche_alle() and A.VERSIONEN.get("eigene"))
    items = [it for it in items if it[2].get("aufgabe") != "eigene" or "suite" not in it[2]
             or it[2]["suite"] == eigene_v]
    if satz == "v2":  # neuere Bereiche haben auch einmal bei 2 gestanden, gehören aber nicht zu diesem Satz
        items = [it for it in items if "suite" not in it[2] or it[2].get("aufgabe") in VERSIONEN_V2]
    aktuell_v = {b: _ver(A.VERSIONEN[b]) for b in A.BEREICHE} | ({"eigene": 0} if eigene_v else {})
    if satz == "v3":
        items = [it for it in items if "suite" not in it[2] or it[2].get("aufgabe") == "eigene"
                 or _ver(it[2]["suite"]) <= _ver(A.VERSIONEN_V3.get(it[2].get("aufgabe"), 0))]
    elif satz != "v2":
        items = [it for it in items if "suite" not in it[2] or it[2].get("aufgabe") in aktuell_v]
    newest = {}
    for _, _, r in items:
        if "suite" in r:
            b = r.get("aufgabe")
            newest[b] = 2 if satz == "v2" else max(newest.get(b, 0), _ver(r["suite"]))
    if satz not in ("v2", "v3"):
        newest = aktuell_v
    newest = {b: (eigene_v if b == "eigene" else v) for b, v in newest.items()}
    FEHLT_AKTUELL.clear()
    PROFIL_BEREICHE.clear()
    if not newest:
        return items
    alt_melden = set(newest) if satz in ("v2", "v3") else {"eigene"}  # sonst steht jedes Modell in der Liste
    rank = {"schnell": 1, "voll": 2}
    aktuell = [r for _, _, r in items if "suite" in r and _gleich(r, newest)]
    vorhanden = {(r["model"], r["backend"], r.get("aufgabe")) for r in aktuell}
    for _, _, r in items:
        if "suite" in r and r.get("aufgabe") in alt_melden and (r["model"], r["backend"], r["aufgabe"]) not in vorhanden:
            FEHLT_AKTUELL.add((r["model"], r["backend"], r.get("aufgabe")))
    if profil:
        da = defaultdict(set)
        for r in aktuell:
            da[r.get("aufgabe")].add(r.get("profil"))
        if satz not in ("v2", "v3"):  # nur voll zählt; eigene Fälle dürfen auch schnell gelaufen sein
            da.update({b: {"voll"} for b in A.BEREICHE})
        for b, ps in da.items():
            PROFIL_BEREICHE[b] = profil if profil in ps else max(ps, key=lambda p: rank.get(p, 0))

    def passt(r):
        return not profil or r.get("profil") == PROFIL_BEREICHE.get(r.get("aufgabe"))
    best = {}
    for r in aktuell:
        if passt(r):
            k = (r["model"], r["backend"], r.get("aufgabe"))
            best[k] = max(best.get(k, 0), rank.get(r.get("profil"), 0))
    out = []
    for it in items:
        r = it[2]
        if "suite" not in r:
            out.append(it)
        elif (_gleich(r, newest) and passt(r)
              and rank.get(r.get("profil"), 0) == best[(r["model"], r["backend"], r.get("aufgabe"))]):
            out.append(it)
    return out


def _gleich(r, newest) -> bool:
    v = newest[r.get("aufgabe")]
    return r["suite"] == v if r.get("aufgabe") == "eigene" else _ver(r["suite"]) == v


def versionen(items) -> dict:
    """Welche Version je Bereich gewertet wird (für die Anzeige)."""
    v = {}
    for _, _, r in items:
        if "suite" in r:
            v[r["aufgabe"]] = r["suite"]
    return v


def standard_profil(results=None, satz=None) -> str:
    """Der aktuelle Satz wertet nur „voll“. Ältere: „voll“, sobald jeder Eintrag einen vollständigen voll-Lauf hat,
    sonst „schnell“."""
    if satz not in ("v2", "v3"):
        return "voll"
    voll = collect(results, satz, "voll")
    profile = {p for b, p in PROFIL_BEREICHE.items() if b != "eigene"}
    return "voll" if voll and not UNVOLLSTAENDIG and profile == {"voll"} else "schnell"


def _leerer_eintrag(m, b) -> dict:
    return {"model": m, "backend": b, "stars": defaultdict(list),
            "wh": defaultdict(list), "dauer": defaultdict(list), "tg": [],
            "tok_wh": [], "vram": [], "perf": {}, "ppl_delta": None, "unrated": 0,
            "profil": {}, "ci": defaultdict(list), "konstant": defaultdict(list),
            "faelle": defaultdict(int), "antwort": [], "frueher": set()}


def _lade_zeilen(results) -> list:
    """[(Testart, Bewertungen, Zeile)] aus jedem Ergebnisordner außer Parcours und Korrektheit, in dem results.json liegt."""
    items = []
    for kind in sorted(p for p in results.glob("*") if p.is_dir() and p.name not in PERF_KINDS | ARCHIV_KINDS):
        neu = []
        for run in rt.runs(kind):
            rat = rt.load(run)
            rows = rt.load_rows(run)
            att = run / "attempts.json"
            if rows and "ci95" not in rows[0] and att.exists():  # ältere Läufe: Streuung nachrechnen
                try:
                    kz = streuung.kennzahlen(json.loads(att.read_text(encoding="utf-8")))
                    for r in rows:
                        r.update(kz.get((r["model"], r["backend"], r.get("aufgabe")), {}))
                except (OSError, ValueError, KeyError):
                    pass
            neu += [(rat, {**r, "_lauf": run.name}) for r in rows if not rt.ungemessen(r)]
        items += [(kind, rat, r) for rat, r in neu]
    return items


def fassung_waehlen(items, fassung) -> list:
    """Ergebnisse verschiedener Fassungen der Modelldatei nie mitteln: Je Test, Modell und Backend zählt genau eine. Die
    aktuelle, sobald sie alles abdeckt, was es von früheren gibt; bis dahin die vollständigste, bei Gleichstand die neueste
    (markiert mit _frueher). Noch unbewertete neue Texte und Szenen bleiben als offen drin (_nur_offen). Eigene Fälle sind
    freiwillig und werden für sich gewählt. Bei Tests mit Sternen von Hand ersetzt ein neuer Lauf danach den alten."""
    gruppen = defaultdict(list)
    for it in items:
        kind, _, r = it
        gruppen[kind, r["model"], r["backend"], r.get("aufgabe") == "eigene"].append((fassung(r["model"], r["_lauf"], r.get("fassung")), it))
    out = []
    for (kind, *_), mit in gruppen.items():
        teile, zuletzt = defaultdict(set), {}
        for f, (_, rat, r) in mit:
            zuletzt[f] = max(zuletzt.get(f, ""), r["_lauf"])
            if rt.effective(r, rat)[0] is not None:
                teile[f].add((r.get("aufgabe"), r.get("fall")))
        wahl = max(zuletzt, key=lambda f: (len(teile[f]), f == AKTUELL, zuletzt[f]))
        if teile[AKTUELL] and teile[AKTUELL] >= set().union(*teile.values()):
            wahl = AKTUELL
        gewaehlt = []
        for f, (_, rat, r) in mit:
            if f == wahl:
                gewaehlt.append((rat, r if f == AKTUELL else {**r, "_frueher": True}))
            elif f == AKTUELL and rt.effective(r, rat)[0] is None:
                gewaehlt.append((rat, {**r, "_nur_offen": True}))
        if kind.name in rt.SKALEN:
            gewaehlt = rt.nur_neueste(gewaehlt)
        out += [(kind, rat, r) for rat, r in gewaehlt]
    return out


def _sammle_qualitaet(items, entry):
    for kind, rat, r in items:
        x = entry(r["model"], r["backend"])
        task = r.get("aufgabe") or kind.name
        if r.get("_nur_offen"):
            x["unrated"] += 1
            continue
        if r.get("_frueher"):
            x["frueher"].add("eigene Fälle" if task == "eigene" else kind.name)
        stars, _ = rt.effective(r, rat)
        if stars is None:
            x["unrated"] += 1
        else:
            x["stars"][task].append(stars)
            if r.get("ci95") is not None:
                x["ci"][task].append(r["ci95"])
            if r.get("konstant") is not None:
                x["konstant"][task].append(r["konstant"])
        if r.get("profil"):
            x["profil"][task] = "voll" if "voll" in (r["profil"], x["profil"].get(task)) else r["profil"]
        if r.get("energy_wh"):
            x["wh"][task].append(r["energy_wh"])
            if r.get("gen_tok"):
                x["tok_wh"].append(r["gen_tok"] / r["energy_wh"])
        if r.get("wall_s") is not None and r.get("load_s") is not None:
            x["dauer"][task].append((r["wall_s"] - r["load_s"]) / 60)
            if task == ANTWORT_AUFGABE and r.get("n"):  # kurze Anfragen: ganze Antwort samt Nachdenken
                x["antwort"].append((r["wall_s"] - r["load_s"]) / r["n"])
        if r.get("n") and stars is not None:
            x["faelle"][task] += int(r["n"])
        if r.get("tg_tok_s"):
            x["tg"].append(r["tg_tok_s"])
        if r.get("vram_peak_mib"):
            x["vram"].append(r["vram_peak_mib"] / 1024)


def parcours_abgebrochen(s) -> bool:
    """Modell nicht geladen oder llama unterwegs ausgefallen. Dass eine Disziplin nie geht (keine Bildeingabe, Kontext zu
    klein für 65k), ist kein Abbruch."""
    return any(str(e).startswith("load:") or llama_ausfall(e) for e in s.get("errors") or [])


def _energie(datei, s) -> dict:
    """Wh je erzeugtem Token (gen) und je Durchgang der Agenten-Schleife (agent). Die Energie in summary.json gilt für
    alle Durchgänge zusammen, wie viele gelungen sind, steht in runs.csv. Was fehlt, fehlt auch hier."""
    tokens = laeufe = 0
    try:
        with open(datei, newline="", encoding="utf-8") as f:
            for z in csv.DictReader(f):
                if (z.get("model"), z.get("backend")) == (s["model"], s["backend"]):
                    if z.get("discipline") == "gen":
                        tokens += float(z.get("gen_tok") or 0)
                    laeufe += z.get("discipline") == "agent"
    except (OSError, ValueError, csv.Error):
        return {}
    gen, agent = ((s.get(k) or {}).get("energy_wh") for k in ("gen", "agent"))
    return {**({"gen": gen / tokens} if gen and tokens else {}), **({"agent": agent / laeufe} if agent and laeufe else {})}


def _faktoren(v, r) -> tuple:
    """(Strom, Dauer): womit Werte von Vulkan (v) malzunehmen sind, um ROCm (r) zu schätzen; None ohne Angaben im
    Parcours. Jeweils das geometrische Mittel aus Generierung und Agenten-Schleife."""
    def mittel(a, b, c, d):
        return math.sqrt(a / b * c / d) if all((a, b, c, d)) else None
    ev, er, pv, pr = v.get("energie", {}), r.get("energie", {}), v["perf"], r["perf"]
    return (mittel(er.get("gen"), ev.get("gen"), er.get("agent"), ev.get("agent")),
            mittel(pr.get("agent_s"), pv.get("agent_s"), pv.get("gen_tg"), pr.get("gen_tg")))


def _uebertrage_vulkan(E):
    """Aktueller Satz: Qualität wird auf Vulkan gemessen und gilt auch für ROCm, sobald dort ein Parcours vorliegt.
    Strom und Dauer werden dafür geschätzt. Ohne die Angaben dafür bleiben sie leer („luecke“). Hat nur ROCm alle
    Bereiche, bleibt es bei dem, was dort gemessen wurde."""
    def alle(x):
        return all(t in x["stars"] for t in A.BEREICHE)
    for (m, b), x in list(E.items()):
        v = E.get((m, "vulkan"))
        if b != "rocm" or not v or not any(t in v["stars"] for t in A.BEREICHE) or alle(x) and not alle(v):
            continue
        if not set(x["perf"]) - {"_run"}:  # kein Parcours, oder das Modell lief dort nicht
            del E[(m, b)]
            continue
        strom, zeit = _faktoren(v, x)
        for t in v["stars"]:
            for feld in ("stars", "ci", "konstant"):
                x[feld].pop(t, None)
                if t in v[feld]:
                    x[feld][t] = list(v[feld][t])
            x["faelle"].pop(t, None)
            if t in v["faelle"]:
                x["faelle"][t] = v["faelle"][t]
            if t in v["profil"]:
                x["profil"][t] = v["profil"][t]
            for feld, faktor in (("wh", strom), ("dauer", zeit)):
                x[feld].pop(t, None)
                if faktor and v[feld].get(t):
                    x[feld][t] = [w * faktor for w in v[feld][t]]
        x["antwort"] = [w * zeit for w in v["antwort"]] if zeit else []
        x["tok_wh"], x["unrated"] = [], v["unrated"]
        x["geteilt"] = sorted(v["stars"])
        x["frueher"] = (x["frueher"] & {"parcours", "korrektheit"}) | (v["frueher"] - {"parcours", "korrektheit"})
        x["luecke"] = bool(v["wh"] and not strom or v["dauer"] and not zeit)
        x["geschaetzt"] = bool(x["wh"] or x["dauer"])


def _sammle_parcours(results, entry, frueher=lambda *a: False):
    """Je Kombination der jüngste vollständige Lauf; sonst der jüngste ohne Abbruch, sonst der jüngste. Läufe mit der
    aktuellen Modelldatei gehen vor, solange sie nicht abgebrochen sind (wie im Assistenten)."""
    beste = {}
    for f in sorted((results / "parcours").glob("*/summary.json"), reverse=True):
        for s in json_lesen(f, []):
            voll = all(s.get(d) for d in ("chat", "agent", "gen")) and any(k.startswith("pp") and s[k] for k in s)
            guete = 0 if parcours_abgebrochen(s) else 2 if voll else 1
            guete = (guete > 0, not frueher(s["model"], f.parent.name, s.get("fassung")), guete)
            k = (s["model"], s["backend"])
            if k not in beste or guete > beste[k][0]:
                beste[k] = (guete, f, s)
    for (m, b), (_, f, s) in beste.items():
        x = entry(m, b)
        pp = [k for k in s if k.startswith("pp") and k[2:].isdigit()]
        ppk = "pp16384" if "pp16384" in s else (max(pp, key=lambda k: int(k[2:])) if pp else None)
        x["perf"] = {k: v for k, v in {
            "gen_tg": s.get("gen", {}).get("tg_tok_s"),
            "pp": s.get(ppk, {}).get("pp_tok_s") if ppk else None,
            "agent_s": s.get("agent", {}).get("total_s"),
            "chat_ttft": s.get("chat", {}).get("ttft_s"),
            "vision_ttft": s.get("vision", {}).get("ttft_s"),
        }.items() if v}
        x["perf"]["_run"] = f.parent.name
        if frueher(m, f.parent.name, s.get("fassung")):
            x["frueher"].add("parcours")
        x["energie"] = _energie(f.parent / "runs.csv", s)
        if s.get("vram_peak_mib"):
            x["vram"].append(s["vram_peak_mib"] / 1024)


def _sammle_korrektheit(results, entry, frueher=lambda *a: False):
    """Jüngster Wert mit KV wie in der models.ini, möglichst mit der aktuellen Modelldatei."""
    laeufe = [(f.parent.name, json_lesen(f, [])) for f in sorted((results / "korrektheit").glob("*/summary.json"), reverse=True)]
    for alt in (False, True):
        for r in (r for lauf, zeilen in laeufe for r in zeilen if bool(frueher(r.get("model"), lauf)) == alt):
            if r.get("kv") != "preset" or "ppl" not in r or r.get("backend") not in ("vulkan", "rocm"):
                continue
            x = entry(r["model"], r["backend"])
            vorher = x.get("kld"), x["ppl_delta"], x.get("ppl_ref")
            if "kld" in r and x.get("kld") is None:
                x["kld"] = r["kld"]
            if x["ppl_delta"] is None and not x.get("ppl_ref"):
                if r.get("ppl_roh_unbrauchbar") or r["ppl"] > 100:
                    pass  # Instruct-Modell auf Rohtext: Perplexity-Abweichung sagt nichts
                elif "delta_pct" in r:
                    x["ppl_delta"] = r["delta_pct"]
                else:
                    x["ppl_ref"] = True  # Vulkan ist die Referenz, keine eigene Abweichung
            if alt and vorher != (x.get("kld"), x["ppl_delta"], x.get("ppl_ref")):
                x["frueher"].add("korrektheit")


def _uebertrage_geteilte(E):
    """Schreiben läuft nur auf einem Backend; ohne Übertrag hätte das andere eine Lücke und einen anderen Schnitt."""
    for (m, b), x in E.items():
        for task in BACKEND_UNABHAENGIG:
            if x["stars"].get(task):
                continue
            other = [y["stars"][task] for (mm, bb), y in E.items() if mm == m and bb != b and y["stars"].get(task)]
            if other:
                x["stars"][task] = list(other[0])
                x.setdefault("geteilt", []).append(task)


def _abschluss(x) -> dict:
    """Aus den gesammelten Einzelwerten einer Kombination die Kennzahlen der Rangliste."""
    per_task = {t: statistics.mean(v) for t, v in x["stars"].items()}
    e = {
        "model": x["model"], "backend": x["backend"],
        "aufgaben": per_task,
        "n_aufgaben": {t: len(v) for t, v in x["stars"].items()},
        "n_faelle": dict(x["faelle"]), "antwort_s": _mean(x["antwort"]),
        "profil": x["profil"],
        # mehrere Läufe derselben Aufgabe: Mittel der Bereiche, durch Wurzel n kleiner
        "ci": {t: statistics.mean(v) / math.sqrt(len(v)) for t, v in x["ci"].items()},
        "konstant": {t: statistics.mean(v) for t, v in x["konstant"].items()},
        "qualitaet": _gewichtet(per_task),
        "qualitaet_ungewichtet": _mean(per_task.values()),
        "bewertet": sum(len(v) for v in x["stars"].values()),
        "unbewertet": x["unrated"],
        "wh": {t: statistics.mean(v) for t, v in x["wh"].items()},
        "dauer": {t: statistics.mean(v) for t, v in x["dauer"].items()},
        "tok_wh": _mean(x["tok_wh"]),
        "perf": {**x["perf"], **({} if x["perf"].get("gen_tg") or not x["tg"]
                                else {"gen_tg": statistics.mean(x["tg"]), "_tg_aus_aufgaben": True})},
        "vram_gb": max(x["vram"]) if x["vram"] else None,
        "ppl_delta": x["ppl_delta"], "ppl_ref": x.get("ppl_ref", False), "kld": x.get("kld"),
        "geteilt": x.get("geteilt", []), "geschaetzt": x.get("geschaetzt", False), "luecke": x.get("luecke", False),
        "frueher": sorted(x["frueher"]),
    }
    ci = e["ci"]
    # Unsicherheit des Mittels über die Aufgaben; Aufgaben ohne Angabe (z. B. Lachsfang) zählen mit 0
    wsum = sum(GEWICHTE.get(t, 1.0) for t in e["aufgaben"])
    e["qualitaet_ci"] = (math.sqrt(sum((GEWICHTE.get(t, 1.0) * v) ** 2 for t, v in ci.items())) / wsum
                         if ci and wsum else None)
    e["konstant_avg"] = _mean(e["konstant"].values())
    return e


def _nur_vollstaendige(out, aktuell=False) -> list:
    """Wer einen Bereich nicht hat, wird nicht gewertet: fehlende Bereiche fielen sonst heraus und schonten oder
    drückten den Schnitt. Das gilt auch für Bereiche, die hier mit dem anderen Profil zählen (für alle gleich).
    Eigene Fälle sind freiwillig und zählen hier nicht. Was fehlt, steht danach in UNVOLLSTAENDIG."""
    noetig = set(A.BEREICHE) if aktuell else {b for b in PROFIL_BEREICHE if b != "eigene"}
    vulkan = {e["model"] for e in out if e["backend"] == "vulkan"}
    keep = []
    for e in out:
        fehlt = sorted(noetig - set(e["aufgaben"]))
        if fehlt:
            if aktuell and e["backend"] == "rocm" and e["model"] in vulkan:
                continue  # Qualität kommt von Vulkan, dort steht die Lücke schon
            UNVOLLSTAENDIG.append((e["model"], e["backend"], fehlt))
        else:
            keep.append(e)
    return keep


@exklusiv
def collect(results=None, satz=None, profil="auto") -> list:
    """Einträge je Modell und Backend. satz: siehe SAETZE. profil: „schnell“, „voll“, „auto“ (siehe standard_profil)
    oder None (altes Verhalten: je Bereich das größte vorhandene Profil, gemischt). Im aktuellen Satz zählt nur „voll“."""
    satz = satz or "aktuell"
    aktuell = satz == "aktuell"
    if profil == "auto" or profil and aktuell:
        profil = standard_profil(results, satz)
    PROFIL_AKTIV[0], SATZ_AKTIV[0] = profil, satz
    results = results or RESULTS
    E = {}

    def entry(m, b):
        if (m, b) not in E:
            E[(m, b)] = _leerer_eintrag(m, b)
        return E[(m, b)]

    items = filter_suite(_lade_zeilen(results), satz, profil)
    fassung = fassungen.zuordnung() if aktuell else lambda *a: AKTUELL  # die alten Sätze bleiben, wie sie sind
    items = fassung_waehlen(items, fassung)

    def frueher(*a):
        return fassung(*a) != AKTUELL
    VERSIONEN_GEWERTET.clear()
    VERSIONEN_GEWERTET.update(versionen(items))
    _sammle_qualitaet(items, entry)
    _sammle_parcours(results, entry, frueher)
    _sammle_korrektheit(results, entry, frueher)
    _uebertrage_geteilte(E)
    if aktuell:
        _uebertrage_vulkan(E)
    out = [_abschluss(x) for x in E.values()]
    UNVOLLSTAENDIG.clear()
    return _nur_vollstaendige(out, aktuell) if profil else out


def tasks_of(entries) -> list:
    return sorted({t for e in entries for t in e["aufgaben"]} | {t for e in entries for t in e["wh"]})


# ---------- Indizes relativ zur Auswahl ----------

ABDECKUNG = [0]  # Zahl der Qualitätsbereiche in der Auswahl (für die Spalte Abdeck.)


def qual_faktor(q, min_stars=3.5) -> float:
    """0 unter min_stars, linear bis 1 bei min_stars + EFF_RAMPE: keine harte Kante, an der ein Zehntel Stern
    über volle oder keine Effizienzpunkte entscheidet."""
    if q is None:
        return 0.0
    return min(1.0, max(0.0, (q - min_stars) / EFF_RAMPE))


def _perf(e, k):
    v = e["perf"].get(k)
    return max(v, TEMPO_BODEN.get(k, 0)) if v else None


def add_indices(entries, weights=(50, 30, 20), min_stars=3.5):
    ABDECKUNG[0] = len({t for e in entries for t in e["aufgaben"]})
    best = {}
    for k in TEMPO_KEYS:
        vals = [_perf(e, k) for e in entries if e["perf"].get(k)]
        if vals:
            best[k] = min(vals) if k in LOWER_BETTER else max(vals)
    for e in entries:
        e["qual_faktor"] = qual_faktor(e["qualitaet"], min_stars)
    # Maßstab ist der Sparsamste unter den brauchbaren: wer schnell scheitert, braucht wenig Strom
    qualified = [e for e in entries if e["qual_faktor"] > 0]
    best_wh = {}
    for t in tasks_of(entries):
        vals = [e["wh"][t] for e in qualified if e["wh"].get(t)]
        if vals:
            best_wh[t] = min(vals)

    for e in entries:
        ratios = []
        for k, b in best.items():
            v = _perf(e, k)
            if v:
                ratios.append(b / v if k in LOWER_BETTER else v / b)
        e["tempo"] = 100 * _geo(ratios) if ratios else None
        e["tempo_basis"] = len(ratios)
        logs = [math.log10(e["wh"][t] / best_wh[t]) for t in best_wh if e["wh"].get(t)]
        if e in qualified and logs:
            e["effizienz_roh"] = 100 * max(0.0, 1 - _mean(logs) / EFF_DEKADEN)
            e["effizienz"] = e["effizienz_roh"] * e["qual_faktor"]
        else:
            e["effizienz_roh"] = e["effizienz"] = None
        # Schreiben läuft nur auf einem Backend: Im Schnitt wären die beiden sonst nicht vergleichbar
        e["wh_avg"] = _mean(v for t, v in e["wh"].items() if t not in BACKEND_UNABHAENGIG)
        e["dauer_avg"] = _mean(v for t, v in e["dauer"].items() if t not in BACKEND_UNABHAENGIG)

        parts = [(weights[0], e["qualitaet"] * 20 if e["qualitaet"] is not None else None),
                 (weights[1], e["tempo"]), (weights[2], e["effizienz"])]
        # ohne Mindestqualität zählt Effizienz als 0 statt zu fehlen, sonst würde schlechte Qualität belohnt
        if e["qualitaet"] is not None and e["effizienz"] is None and e["wh"]:
            parts[2] = (weights[2], 0.0)
        have = [] if e.get("luecke") else [(w, v) for w, v in parts if v is not None and w]
        if e.get("luecke"):
            e["effizienz_roh"] = e["effizienz"] = None
        e["gesamt"] = sum(w * v for w, v in have) / sum(w for w, _ in have) if have else None
        e["gesamt_basis"] = "".join(c for (w, v), c in zip(parts, "QTE") if v is not None and w)


# ---------- Wertungen ----------

def criteria(entries) -> dict:
    """Name -> (Bezeichnung, Wertfunktion, höher_ist_besser, Format)."""
    c = {
        "gesamt": ("Gesamt", lambda e: e["gesamt"], True, "{:.0f}"),
        "qualitaet": ("Ø Sterne", lambda e: e["qualitaet"], True, "{:.2f}"),
        "tempo": ("Tempo-Index", lambda e: e["tempo"], True, "{:.0f}"),
        "effizienz": ("Effizienz", lambda e: e["effizienz"], True, "{:.0f}"),
        "vram": ("VRAM GB", lambda e: e["vram_gb"], False, "{:.1f}"),
        "korrektheit": (("KLD", lambda e: e.get("kld"), False, "{:.4f}") if any(e.get("kld") is not None for e in entries)
                        else ("|PPL Δ| %", lambda e: None if e["ppl_delta"] is None else abs(e["ppl_delta"]), False,
                              "{:.2f}")),
    }
    for t in tasks_of(entries):
        c[t] = (f"Sterne {t}", (lambda t: lambda e: e["aufgaben"].get(t))(t), True, "{:.1f}")
    for name, k in DISCIPLINES.items():
        label, unit, hi = next((lbl, u, h) for kk, lbl, u, h in PERF if kk == k)
        c[name] = (f"{label} {unit}", (lambda k: lambda e: e["perf"].get(k))(k), hi, "{:.1f}" if hi else "{:.2f}")
    return c


def apply_filters(entries, backend=None, models=None, max_vram=None):
    out = entries
    if backend:
        out = [e for e in out if e["backend"] == backend]
    if models:
        out = [e for e in out if any(m.lower() in e["model"].lower() for m in models)]
    if max_vram:
        out = [e for e in out if e["vram_gb"] is None or e["vram_gb"] <= max_vram]
    return out


DUENN_HINTEN = ("qualitaet", "gesamt", "effizienz")


def wenig_daten(e) -> bool:
    return bool(ABDECKUNG[0]) and len(e["aufgaben"]) * 2 < ABDECKUNG[0]


def rank(entries, crit, per_model=False):
    label, fn, higher, fmt = criteria(entries)[crit]
    have = [e for e in entries if fn(e) is not None]

    def key(e):
        v = fn(e)
        tie = e["dauer"].get(crit) if crit in e["aufgaben"] else None
        # Qualität, Gesamt und Effizienz (zählt erst ab Mindest-Sternen): wer weniger als die Hälfte der Bereiche
        # hat, steht hinter den gut abgedeckten
        duenn = crit in DUENN_HINTEN and wenig_daten(e)
        # Ganzzahlig angezeigte Punkte: bei gleicher Anzeige entscheiden die Sterne, nicht Nachkommastellen
        shown = round(v) if fmt == "{:.0f}" else v
        sterne = -(e["qualitaet"] or 0) if fmt == "{:.0f}" else 0
        return (duenn, -shown if higher else shown, sterne, -v if higher else v,
                tie if tie is not None else 1e9, -(e["gesamt"] or 0))
    have.sort(key=key)
    have = _je_modell(have, per_model)
    missing = [e for e in entries if fn(e) is None and (not per_model or e["model"] not in {h["model"] for h in have})]
    return label, fmt, have, missing


@exklusiv
def build(args_ns) -> list:
    entries = collect(satz=getattr(args_ns, "satz", None), profil=getattr(args_ns, "profil", "auto"))
    entries = apply_filters(entries, args_ns.backend, args_ns.modell, args_ns.max_vram)
    UNVOLLSTAENDIG[:] = [u for u in UNVOLLSTAENDIG if (not args_ns.backend or u[1] == args_ns.backend)
                         and (not args_ns.modell or any(m.lower() in u[0].lower() for m in args_ns.modell))]
    add_indices(entries, tuple(args_ns.gewichte), args_ns.min_sterne)
    return entries


def winners(entries, per_model=False) -> list:
    out = []
    for name, (label, *_rest) in criteria(entries).items():
        _, fmt, have, _ = rank(entries, name, per_model)
        if have:
            e = have[0]
            v = criteria(entries)[name][1](e)
            out.append((name, label, e, fmt.format(v), have[1] if len(have) > 1 else None))
    return out


# ---------- Empfehlungen je Einsatzgebiet ----------

# Schlüssel: (Titel, Frage, {Aufgabe: Gewicht}, Kernaufgabe, Hinweis zur Grundlage)
EINSATZ = [
    ("programmieren", "Programmieren", "Code schreiben und Fehler beheben", {"code": 2, "werkstatt": 2, "lachsfang": 1},
     "code", "Code-Aufgaben mit versteckten Tests, Werkstatt (Fehler in einem Projekt per Shell beheben, "
     "fail-to-pass und pass-to-pass), dazu der Three.js-Code des Lachsfangs"),
    ("agenten", "Agenten & Werkzeuge", "mehrstufig planen und Werkzeuge aufrufen", {"agent": 1}, "agent",
     "Agenten-Szenarien mit Werkzeug-Aufrufen, geprüft am Endzustand; Kundendienst nach Richtlinie "
     "(Regelverstoß gibt 0)"),
    ("buero", "Büro & Dokumente", "Dokumente auswerten, Texte nach Vorgabe schreiben",
     {"extraktion": 2, "anweisungen": 1}, "extraktion",
     "Extraktion (ein Dokument zählt nur ganz richtig) und Anweisungen "
     "(Formvorgaben einhalten)"),
    ("lange_texte", "Lange Texte & Recherche", "in langen Dokumenten Fakten finden und verknüpfen",
     {"kontext": 1}, "kontext", "Fragen zu Protokollen mit 32k bis 120k Tokens"),
    ("kreativ", "Kreativ & Visuell", "Texte schreiben, Szenen als Code", {"schreiben": 1, "lachsfang": 1},
     ("schreiben", "lachsfang"),
     "Schreiben (Geschichte, Gedicht, Werbetext, Brief; blind von Hand bewertet, Formvorgaben deckeln) und "
     "Lachsfang (Three.js-Szene, Sterne von Hand)"),
]
_DUENN = "Qualität beruht auf weniger als der Hälfte der Bereiche, noch unsicher"
ABSTAND = 0.5   # Sterne, um die eine schnellere Alternative schlechter sein darf
MIN_EMPF = 3.0  # darunter wird nichts empfohlen
WENIG_FAELLE = 5  # so wenige Aufgaben je Modell: ein Unterschied kann Zufall sein
KNAPP = 0.05  # Sterne, die in der Anzeige gleich aussehen


def _score(e, gewichte):
    have = [(w, e["aufgaben"][t]) for t, w in gewichte.items() if e["aufgaben"].get(t) is not None]
    return sum(w * v for w, v in have) / sum(w for w, _ in have) if have else None


def _anderes_backend(entries, best):
    return next((e for e in entries if e["model"] == best["model"] and e["backend"] != best["backend"]), None)


def _name(e):
    return f"{e['model']} | {e['backend']}"


def _je_modell(entries, per_model=True) -> list:
    """Je Modell nur der erste (beste) Eintrag; ohne per_model unverändert."""
    if not per_model:
        return entries
    erste = {}
    for e in entries:
        erste.setdefault(e["model"], e)
    return list(erste.values())


def _gebiet_hinweise(best, kern, gew, order, sc, cands) -> list:
    """Wie sicher der Vorsprung in einem Einsatzgebiet ist. sc: Sterne je Eintrag (id)."""
    n = best["n_aufgaben"].get(kern, 0)
    fehlend = [t for t in gew if best["aufgaben"].get(t) is None]
    notes = []
    if kern not in best["profil"] and n < 2:
        notes.append("nur ein Lauf, noch unsicher")
    if fehlend:
        notes.append(f"ohne {', '.join(fehlend)}")
    if len(cands) < 3:
        notes.append(f"nur {len(cands)} Kandidat(en) gemessen")

    def knapp(e):
        spanne = math.sqrt(best["ci"].get(kern, 0) ** 2 + e["ci"].get(kern, 0) ** 2)
        return sc[id(best)] - sc[id(e)] <= min(max(spanne, KNAPP), ABSTAND)
    gleich = {}
    for e in order[1:]:
        if e["model"] != best["model"] and knapp(e):
            gleich.setdefault(e["model"], e)
    if gleich:
        z = next(iter(gleich.values()))
        notes.append(f"gleichauf mit {_name(z)} ({sc[id(z)]:.1f} ★, Unterschied innerhalb der Schwankung)"
                     if len(gleich) == 1 else
                     f"gleichauf mit {len(gleich)} weiteren Modellen, z. B. {_name(z)} ({sc[id(z)]:.1f} ★); bei "
                     "gleichen Sternen steht das schnellste vorn")
    faelle = best.get("n_faelle", {}).get(kern)
    wenig = bool(faelle) and faelle <= WENIG_FAELLE
    ab = _anderes_backend(cands, best)
    if ab is not None and sc[id(best)] - sc[id(ab)] > KNAPP and (wenig or knapp(ab)):
        notes.append(f"dasselbe Modell auf {ab['backend']} {sc[id(ab)]:.1f} ★, der Unterschied zwischen den Backends "
                     "ist vermutlich Zufall")
    if wenig:
        notes.append(f"nur {faelle} Aufgaben je Modell gemessen")
    return notes


def _empf_gebiet(entries, per_model, key, titel, frage, gew, kerne, basis) -> dict:
    # mehrere Kernaufgaben (Kreativ): Kandidat ist, wer eine davon hat; Zeiten werden summiert
    kerne = kerne if isinstance(kerne, tuple) else (kerne,)
    kern = kerne[0]

    def da(e):
        return tuple(k for k in kerne if e["aufgaben"].get(k) is not None)

    def dauer(e):
        ts = [e["dauer"].get(k) for k in da(e)]
        return sum(ts) if ts and None not in ts else None

    cands = [(e, _score(e, gew)) for e in entries if da(e)]
    cands = [(e, sc) for e, sc in cands if sc is not None]
    rec = {"key": key, "titel": titel, "frage": frage, "basis": basis, "best": None, "alt": None, "hinweis": ""}
    if not cands:
        rec["hinweis"] = f"Noch keine Ergebnisse für {' oder '.join(kerne)}" + (
            " – mit bearmetal.py aufgaben --bereiche agent messen." if kern == "agent" else
            " – auf Lauf Schreiben oder den Lachsfang einreihen." if key == "kreativ" else ".")
        return rec
    cands.sort(key=lambda c: (-c[1], dauer(c[0]) or 1e9))
    order = _je_modell([e for e, _ in cands], per_model)
    sc = dict((id(e), s) for e, s in cands)
    best = order[0]
    if sc[id(best)] < MIN_EMPF:
        rec["hinweis"] = (f"Kein Modell erreicht {MIN_EMPF:g} Sterne; bestes ist {_name(best)} mit "
                          f"{sc[id(best)]:.1f}.")
        return rec
    rec.update(best=best, wert=f"{sc[id(best)]:.1f} ★")
    t_best = dauer(best)
    alts = [e for e in order[1:] if e["model"] != best["model"] and sc[id(e)] >= max(MIN_EMPF, sc[id(best)] - ABSTAND)
            and da(e) == da(best) and dauer(e) is not None and t_best and dauer(e) < 0.8 * t_best]
    if alts:
        a = min(alts, key=dauer)
        rec.update(alt=a, alt_label="schneller", alt_grund=f"{sc[id(a)]:.1f} ★ in {dauer(a):.1f} statt {t_best:.1f} min")
    rec["hinweis"] = "; ".join(_gebiet_hinweise(best, da(best)[0], gew, order, sc, [e for e, _ in cands]))
    return rec


def _empf_chat(entries, per_model) -> dict:
    """Schneller Chat: Tempo bei ordentlicher Qualität."""
    rec = {"key": "chat", "titel": "Schneller Chat", "frage": "kurze Antworten ohne Wartezeit",
           "basis": f"Zeit bis zur fertigen Antwort auf kurze Anfragen, samt Nachdenken, bei mindestens {MIN_EMPF + 0.5:g} Ø Sternen", "best": None, "alt": None, "hinweis": ""}
    ok = _je_modell(sorted([e for e in entries if e.get("antwort_s") and (e["qualitaet"] or 0) >= MIN_EMPF + 0.5],
                              key=lambda e: (wenig_daten(e), e["antwort_s"])), per_model)
    if ok:
        rec.update(best=ok[0], wert=f"{ok[0]['antwort_s']:.1f} s je Antwort, {ok[0]['qualitaet']:.1f} ★")
        better = [e for e in ok[1:] if e["model"] != ok[0]["model"] and e["qualitaet"] > ok[0]["qualitaet"] + 0.3]
        if better:
            b = better[0]
            rec.update(alt=b, alt_label="klüger", alt_grund=f"{b['qualitaet']:.1f} ★ bei {b['antwort_s']:.0f} s je Antwort")
        notes = []
        if wenig_daten(ok[0]):
            notes.append(_DUENN)
        rec["hinweis"] = "; ".join(notes)
    else:
        rec["hinweis"] = "Kein Modell mit genug Qualität und gemessenen Aufgaben „Anweisungen“."
    return rec


def _empf_wertung(entries, per_model, key, titel, frage, crit, basis) -> dict:
    """Empfehlung aus einer Wertung der Rangliste (Effizienz, Gesamt)."""
    rec = {"key": key, "titel": titel, "frage": frage, "basis": basis, "best": None, "alt": None, "hinweis": ""}
    _, fmt, have, _ = rank(entries, crit, per_model)
    if have:
        v = criteria(entries)[crit][1](have[0])
        rec.update(best=have[0], wert=f"{fmt.format(v)} ({have[0]['qualitaet'] or 0:.1f} ★)")
        if len(have) > 1:
            rec.update(alt=have[1], alt_label="Zweiter", alt_grund=f"{fmt.format(criteria(entries)[crit][1](have[1]))}")
        notes = [_DUENN] if wenig_daten(have[0]) else []
        best = have[0]
        if key == "sparsam":
            klein = min((e for e in entries if e["wh_avg"] and (e["qualitaet"] or 0) >= MIN_EMPF + 0.5),
                        key=lambda e: e["wh_avg"], default=None)
            if klein is not None and klein is not best and klein["wh_avg"] < best["wh_avg"]:
                notes.append(f"am wenigsten Strom braucht {_name(klein)}: {klein['wh_avg']:.1f} Wh je Aufgabe bei "
                             f"{klein['qualitaet']:.1f} ★, hier {best['wh_avg']:.1f} Wh")
        ab = _anderes_backend(entries, best)
        # im aktuellen Satz ist die Qualität beider Backends dieselbe Messung, da gibt es nichts zu vergleichen
        if key == "allrounder" and SATZ_AKTIV[0] != "aktuell" and ab is not None and ab["qualitaet"] is not None and best["qualitaet"] is not None:
            spanne = math.hypot(best["qualitaet_ci"] or 0, ab["qualitaet_ci"] or 0)
            if abs(best["qualitaet"] - ab["qualitaet"]) <= max(spanne, KNAPP):
                rec["backend_egal"] = True
                notes.append(f"Backend: {ab['backend']} ist in der Qualität gleichauf (Unterschied innerhalb der "
                             "Schwankung)")
        rec["hinweis"] = "; ".join(notes)
    else:
        rec["hinweis"] = "Noch zu wenig Daten (Energie wird nur mit GPU-Sensor gemessen)."
    return rec


def empfehlungen(entries, per_model=False) -> list:
    """Liste von dicts: key, titel, frage, best, wert, alt, alt_grund, hinweis."""
    return [
        *(_empf_gebiet(entries, per_model, *gebiet) for gebiet in EINSATZ),
        _empf_chat(entries, per_model),
        _empf_wertung(entries, per_model, "sparsam", "Sparsam", "wenig Strom je Aufgabe", "effizienz",
                      "Energie je Aufgabe, gewichtet mit den Sternen"),
        _empf_wertung(entries, per_model, "allrounder", "Allrounder", "ein Modell für alles", "gesamt",
                      "Gesamtwertung Qualität/Tempo/Effizienz"),
    ]


def render_empfehlungen_text(entries, per_model) -> str:
    out = ["Empfehlungen je Einsatzgebiet", ""]
    for r in empfehlungen(entries, per_model):
        head = f"  {r['titel']:24s}"
        if r["best"]:
            out.append(f"{head} {_name(r['best']):36s} {r['wert']}")
            if r["alt"]:
                out.append(f"  {'':24s} {r['alt_label']}: {_name(r['alt'])} ({r['alt_grund']})")
        else:
            out.append(f"{head} –")
        if r["hinweis"]:
            out.append(f"  {'':24s} Hinweis: {r['hinweis']}")
    out += ["", "Grundlage je Gebiet: " + "; ".join(f"{r['titel']}: {r['basis']}" for r in empfehlungen(entries)[:5])]
    return "\n".join(out)


def render_empfehlungen_html(entries, per_model) -> str:
    cards = []
    for r in empfehlungen(entries, per_model):
        if r["best"]:
            body = (f"<div class=em-best>{html.escape(r['best']['model'])} {ui.be(r['best']['backend'])}</div>"
                    f"<div><b>{html.escape(r['wert'])}</b></div>")
            if r["alt"]:
                body += (f"<div class=em-alt>{html.escape(r['alt_label'])}: {html.escape(_name(r['alt']))}<br>"
                         f"<small>{html.escape(r['alt_grund'])}</small></div>")
        else:
            body = "<div class=em-best>–</div>"
        if r["hinweis"]:
            body += f"<div class=em-note>{html.escape(r['hinweis'])}</div>"
        cards.append(f"<div class=em><div class=em-t>{html.escape(r['titel'])}</div>"
                     f"<div class=em-q>{html.escape(r['frage'])}</div>{body}"
                     f"<div class=em-b>Grundlage: {html.escape(r['basis'])}</div></div>")
    return ("<h2>Empfehlungen je Einsatzgebiet</h2><div class=ems>" + "".join(cards) + "</div>"
            "<p class=muted style='font-size:.8rem;margin-top:-.6rem'>"
            f"„schneller“: anderes Modell, höchstens {ABSTAND:g} Sterne schlechter und mindestens 20 % schneller "
            "je Aufgabe.</p>")


# ---------- Ausgabe ----------

def _f(v, fmt="{:.1f}"):
    return "–" if v is None else fmt.format(v)


def _tempo(e):
    if e["tempo"] is None:
        return "–"
    return f"{e['tempo']:.0f}" + ("*" if e["perf"].get("_tg_aus_aufgaben") and e["tempo_basis"] == 1 else "")


def geschaetzt(e, text) -> str:
    """Kennzeichnet einen aus dem Parcours geschätzten Wert (Strom und Dauer auf ROCm)."""
    return f"≈{text}" if e.get("geschaetzt") and text != "–" else text


COLS = [("Ø Sterne", lambda e: _f(e["qualitaet"], "{:.2f}")),
        ("±", lambda e: _f(e.get("qualitaet_ci"), "{:.2f}")),
        ("Abdeck.", lambda e: f"{len(e['aufgaben'])}/{ABDECKUNG[0]}{'!' if wenig_daten(e) else ''}" if ABDECKUNG[0] else "–"),
        ("konst.", lambda e: _f(None if e.get("konstant_avg") is None else 100 * e["konstant_avg"], "{:.0f} %")),
        ("Tempo", _tempo),
        ("Effiz.", lambda e: geschaetzt(e, _f(e["effizienz"], "{:.0f}"))),
        ("Ø Wh", lambda e: geschaetzt(e, _f(e["wh_avg"]))),
        ("Ø min", lambda e: geschaetzt(e, _f(e["dauer_avg"]))), ("tok/s", lambda e: _f(e["perf"].get("gen_tg"))),
        ("VRAM GB", lambda e: _f(e["vram_gb"])),
        ("KLD / PPL Δ%", lambda e: f"{e['kld']:.4f}" if e.get("kld") is not None else
         "Ref" if e["ppl_ref"] else ("–" if e["ppl_delta"] is None else f"{e['ppl_delta']:+.2f} %"))]


def profil_text() -> str:
    """Worauf die Rangliste beruht: Profil, abweichende Bereiche, nicht gewertete Einträge."""
    p = PROFIL_AKTIV[0]
    if not p:
        return ""
    if SATZ_AKTIV[0] == "aktuell":
        n = sum(A.anzahl("voll", b) for b in A.BEREICHE)
        return (f"Profil voll: {n} Aufgaben, je {A.PROFILES['voll']['wiederholungen']} Durchgänge, gemessen auf Vulkan. Die Qualität gilt auch für "
                "ROCm, sobald dort ein Parcours vorliegt; Strom und Dauer sind dort daraus geschätzt (≈).")
    t = (f"Profil {p}: " + ("alle Modelle, kurze Aufgaben, ein Durchgang. Gut zur Orientierung, kleine Abstände "
                             "sind nicht belastbar." if p == "schnell" else
                             "schwerere und mehr Aufgaben (Kontext bis 120k, zusätzliche Agenten-Szenarien), drei "
                             "Durchgänge. Belastbarer, aber nur für Modelle mit vollständigem voll-Lauf."))
    anders = sorted(b for b, q in PROFIL_BEREICHE.items() if q != p)
    if anders:
        t += f" {', '.join(anders)}: kein {p}-Lauf im aktuellen Aufgabensatz, gewertet wird dort für alle das andere Profil."
    return t


def unvollstaendig_text() -> str:
    if not UNVOLLSTAENDIG:
        return ""
    if SATZ_AKTIV[0] == "aktuell":  # nach dem Neuanfang fehlt vielen noch alles: nur zählen
        ganz = sum(len(f) == len(A.BEREICHE) for _, _, f in UNVOLLSTAENDIG)
        teils = [f"{m} | {b} (fehlt {', '.join(f)})" for m, b, f in UNVOLLSTAENDIG if len(f) < len(A.BEREICHE)]
        return " ".join(([f"Nicht gewertet, weil Bereiche fehlen: {'; '.join(teils)}."] if teils else [])
                        + ([f"{ganz} {'Eintrag hat' if ganz == 1 else 'Einträge haben'} im aktuellen Aufgabensatz noch keine Ergebnisse."] if ganz else []))
    return (f"Nicht gewertet, weil im Profil {PROFIL_AKTIV[0]} Bereiche fehlen: "
            + "; ".join(f"{m} | {b} (fehlt {', '.join(f)})" for m, b, f in UNVOLLSTAENDIG) + ".")


def luecken_text(entries) -> str:
    """Einträge, für die sich Strom und Dauer auf ROCm nicht schätzen lassen."""
    namen = [_name(e) for e in entries if e.get("luecke")]
    return (f"Ohne Gesamt und Effizienz: {', '.join(namen)}. Im Parcours fehlen dort oder auf Vulkan Strom, Generierung oder "
            "Agenten-Schleife, daraus wird geschätzt.") if namen else ""


def frueher_text(entries) -> str:
    """Einträge, deren Werte (zum Teil) von einer früheren Fassung der Modelldatei stammen."""
    namen = [f"{_name(e)} ({', '.join(e['frueher'])})" for e in entries if e.get("frueher")]
    return (f"Mit einer früheren Fassung der Modelldatei gemessen: {'; '.join(namen)}. Diese Werte zählen, bis neue da sind."
            if namen else "")


def alter_stand() -> bool:
    """Gibt es Ergebnisse aus dem vorigen Aufgabensatz?"""
    return any("suite" in r and r.get("aufgabe") in A.BEREICHE and _ver(r["suite"]) != _ver(A.VERSIONEN[r["aufgabe"]])
               for _, _, r in _lade_zeilen(RESULTS))


def leer_html() -> str:
    """Erklärt eine leere Rangliste nach dem Wechsel auf neue Aufgaben; ohne ältere Ergebnisse leer."""
    if not alter_stand():
        return ""
    return ("Seit Version 0.8.0 gibt es einen neuen, schwereren Aufgabensatz. Die alten Aufgaben haben fast alle Modelle gelöst, sie sagten "
            "nichts mehr aus. Die neuen Ergebnisse sind mit den alten nicht vergleichbar, deshalb fängt die Rangliste leer an und füllt sich mit "
            "jedem vollen Lauf. Der <a href='/lauf#assistent'>Assistent</a> reiht die Läufe ein. Deine Sterne für Lachsfang und Schreiben "
            "gelten weiter. Den alten Stand zeigt die <a href='/rangliste?satz=v3'>Rangliste v3 (bis 0.7.0)</a>.")


def render_ranking_text(entries, crit, per_model, top=None) -> str:
    label, fmt, have, missing = rank(entries, crit, per_model)
    fn = criteria(entries)[crit][1]
    have = have[:top] if top else have
    out = [f"Rangliste nach {label}", ""]
    cols = [(c, g) for c, g in COLS if c != label]
    out.append(f"{'#':>2s}  {'Modell':26s} {'Backend':7s} {label[:14]:>14s} " + " ".join(f"{c:>7s}" for c, _ in cols))
    for i, e in enumerate(have, 1):
        out.append(f"{i:>2d}  {e['model'][:26]:26s} {e['backend']:7s} {fmt.format(fn(e)):>14s} "
                   + " ".join(f"{g(e):>7s}" for _, g in cols)
                   + (f"  ({e['unbewertet']} unbewertet)" if e["unbewertet"] else ""))
    if missing:
        out += ["", "Ohne Wert: " + ", ".join(f"{e['model']}|{e['backend']}" for e in missing)]
    out += [x for t in (profil_text(), unvollstaendig_text(), luecken_text(entries), frueher_text(entries)) if t for x in ("", t)]
    return "\n".join(out)


def render_winners_text(entries, per_model) -> str:
    out = ["Sieger je Wertung", ""]
    for name, label, e, val, second in winners(entries, per_model):
        sec = f"   vor {second['model']}|{second['backend']}" if second else ""
        out.append(f"  {name:12s} {e['model'] + ' | ' + e['backend']:36s} {label}: {val}{sec}")
    out += ["", "Details: bearmetal.py rangliste --nach <wertung>"]
    return "\n".join(out)


def explain(args_ns) -> str:
    w = args_ns.gewichte
    return (f"Gesamt = Qualität {w[0]} %, Tempo {w[1]} %, Effizienz {w[2]} %. Effizienz beginnt ab "
            f"Ø {args_ns.min_sterne:g} Sternen zu zählen und zählt ab {args_ns.min_sterne + EFF_RAMPE:g} voll, darunter als 0. "
            "Tempo und Effizienz sind relativ zum Besten der aktuellen Auswahl (100 = Bester); bei der Effizienz "
            "kostet zehnmal mehr Energie die Hälfte der Punkte, Antwortzeiten unter 0,5 s gelten als gleich. Tempo mit * beruht nur auf tok/s aus den "
            "Qualitätsaufgaben, weil für diese Kombination noch kein Parcours-Lauf vorliegt. ± ist der "
            "95-%-Bereich der Sterne: Liegen zwei Einträge näher beieinander, ist der Unterschied nicht belastbar. "
            "konst. ist der Anteil der Aufgaben, die in allen Durchgängen gelöst wurden. Ø Sterne ist gewichtet "
            "(Werkstatt und Agent 1,5, Lachsfang 0,5, übrige 1); fehlende Bereiche zählen nicht als 0, Abdeck. zeigt, "
            "auf wie vielen Bereichen der Wert beruht; mit weniger als der Hälfte (!) steht ein Eintrag in Qualität, "
            "Gesamt und Effizienz sowie bei den Empfehlungen hinter den gut abgedeckten."
            + (" ≈ ist geschätzt: Strom und Dauer der Aufgaben auf Vulkan, umgerechnet mit dem Verhältnis ROCm zu Vulkan "
               "aus dem Parcours." if SATZ_AKTIV[0] == "aktuell" else ""))


def render_html(args_ns, entries) -> str:
    crit = args_ns.nach or "gesamt"
    crits = criteria(entries)
    if crit not in crits:
        crit = "gesamt"
    label, fmt, have, missing = rank(entries, crit, args_ns.pro_modell)
    fn = crits[crit][1]
    cols = [(c, g) for c, g in COLS if c != label]

    def opt(name, lbl, cur):
        return f"<option value='{html.escape(name)}'{' selected' if name == cur else ''}>{html.escape(lbl)}</option>"
    form = ("<details class=card><summary><b>Filter und Wertung</b></summary><form method=get class=flt>"
            f"<input type=hidden name=profil value='{html.escape(args_ns.profil)}'>"
            "<label>Wertung <select name=nach onchange='this.form.submit()'>"
            + "".join(opt(n, f"{n} – {c[0]}", crit) for n, c in crits.items()) + "</select></label>"
            "<label>Backend <select name=backend onchange='this.form.submit()'>"
            + opt("", "beide", args_ns.backend or "") + opt("vulkan", "vulkan", args_ns.backend)
            + opt("rocm", "rocm", args_ns.backend) + "</select></label>"
            f"<label>Modell enthält <input name=modell size=10 value='{html.escape(' '.join(args_ns.modell or []))}'></label>"
            f"<label>max. VRAM GB <input name=max_vram size=4 value='{args_ns.max_vram or ''}'></label>"
            f"<label>Effizienz ab Sternen <input name=min_sterne size=3 value='{args_ns.min_sterne:g}'></label>"
            f"<label>Gewichte Q/T/E <input name=gewichte size=8 value='{' '.join(str(x) for x in args_ns.gewichte)}'></label>"
            "<label>Aufgabensatz <select name=satz onchange='this.form.submit()'>"
            + "".join(opt(k, lbl, args_ns.satz) for k, lbl in SAETZE.items())
            + "</select></label>"
            f"<label><input type=checkbox name=pro_modell value=1{' checked' if args_ns.pro_modell else ''}> "
            "nur bestes Backend je Modell</label> <button class=primary>Anwenden</button></form></details>")
    win = "".join(
        f"<tr><td><a href='{html.escape(_query(args_ns, nach=n))}'>{html.escape(n)}</a></td><td>{html.escape(e['model'])}</td>"
        f"<td>{ui.be(e['backend'])}</td><td>{html.escape(lbl)}: <b>{html.escape(v)}</b></td></tr>"
        for n, lbl, e, v, _ in winners(entries, args_ns.pro_modell))
    rows = "".join(
        f"<tr{' class=thin' if wenig_daten(e) else ''}><td>{i}</td><td>{html.escape(e['model'])}</td><td>{ui.be(e['backend'])}</td><td><b>{html.escape(fmt.format(fn(e)))}</b></td>"
        + "".join(f"<td>{html.escape(g(e))}</td>" for _, g in cols)
        + f"<td>{e['unbewertet'] or ''}</td></tr>" for i, e in enumerate(have, 1))
    if not entries and args_ns.satz == "aktuell" and not (args_ns.backend or args_ns.modell or args_ns.max_vram):
        leer = leer_html() or "Noch keine Ergebnisse. Auf <a href='/lauf'>Lauf</a> reihst du den ersten Benchmark ein."
        return ui.page("BearMetal · Rangliste", f"<h1>Rangliste</h1>{_profil_schalter(args_ns)}{form}<div class=card>{leer}</div>"
                       f"{_unvollstaendig_html()}", "rangliste", RANG_CSS)
    miss = ("<p class=muted>Ohne Wert: " + html.escape(", ".join(f"{e['model']}|{e['backend']}" for e in missing))
            + "</p>") if missing else ""
    return ui.page("BearMetal · Rangliste",
        "<h1>Rangliste</h1>"
        f"{_profil_schalter(args_ns)}{form}{render_empfehlungen_html(entries, args_ns.pro_modell)}<h2>Sieger je Wertung</h2><table><tr><th>Wertung</th><th>Modell</th><th>Backend</th><th>Wert</th></tr>{win}</table>"
        f"<h2>Rangliste nach {html.escape(label)}</h2><table><tr><th>#</th><th>Modell</th><th>Backend</th>"
        f"<th>{html.escape(label)}</th>" + "".join(f"<th>{c}</th>" for c, _ in cols)
        + f"<th>unbewertet</th></tr>{rows}</table>{miss}{_unvollstaendig_html(entries)}"
        f"<p class=muted style='font-size:.9rem'>{html.escape(explain(args_ns))}</p>{_versionen_html()}", "rangliste", RANG_CSS)


def _query(args_ns, **over) -> str:
    """Abfrage für einen Link, der die aktuellen Filter behält."""
    import urllib.parse
    q = {"nach": args_ns.nach, "backend": args_ns.backend, "max_vram": args_ns.max_vram,
         "modell": " ".join(args_ns.modell or []) or None, "profil": args_ns.profil,
         "pro_modell": "1" if args_ns.pro_modell else None}
    if list(args_ns.gewichte) != [50, 30, 20]:
        q["gewichte"] = " ".join(f"{w:g}" for w in args_ns.gewichte)
    if args_ns.min_sterne != 3.5:
        q["min_sterne"] = f"{args_ns.min_sterne:g}"
    if args_ns.satz != "aktuell":
        q["satz"] = args_ns.satz
    q.update(over)
    return "?" + urllib.parse.urlencode({k: v for k, v in q.items() if v not in (None, "")})


def _profil_schalter(args_ns) -> str:
    aktiv = PROFIL_AKTIV[0]
    knoepfe = "".join(
        f"<a class='pbtn{' on' if p == aktiv else ''}' href='{html.escape(_query(args_ns, profil=p))}'>{html.escape(lbl)}</a>"
        for p, lbl in PROFILE.items())
    if SATZ_AKTIV[0] == "aktuell":  # wertet nur voll
        knoepfe = ""
    return ((f"<div class=pwahl><span>Profil</span>{knoepfe}</div>" if knoepfe else "")
            + f"<p class=muted style='font-size:.85rem;margin-top:.3rem'>{html.escape(profil_text())}</p>")


def _unvollstaendig_html(entries=()) -> str:
    t = " ".join(x for x in (unvollstaendig_text(), luecken_text(entries), frueher_text(entries)) if x)
    hilfe = " Der <a href='/lauf#assistent'>Assistent</a> reiht die fehlenden Läufe ein." if SATZ_AKTIV[0] == "aktuell" else ""
    return f"<p class=warn style='font-size:.9rem'>{html.escape(t)}{hilfe}</p>" if t else ""


def _versionen_html() -> str:
    if not VERSIONEN_GEWERTET:
        return ""
    out = ("<p class=muted style='font-size:.85rem'>Gewertete Versionen: "
           + html.escape(", ".join(f"{b} v{v}" for b, v in sorted(VERSIONEN_GEWERTET.items()))) + ".")
    if FEHLT_AKTUELL:
        by = defaultdict(list)
        for m, be, b in sorted(FEHLT_AKTUELL):
            by[f"{m} | {be}"].append(b)
        out += (" Nicht gewertet, weil nur ältere Versionen vorliegen: "
                + html.escape("; ".join(f"{m} ({', '.join(bs)})" for m, bs in by.items()))
                + " – der <a href='/lauf#assistent'>Assistent</a> reiht sie ein.")
    return out + "</p>"


RANG_CSS = (
    "td{text-align:right;font-family:var(--f-mono);white-space:nowrap}td:nth-child(-n+3){text-align:left}"
    "th{text-align:right}th:nth-child(-n+3){text-align:left}td:nth-child(2){font-family:var(--f-body);font-weight:600}"
    "tr.thin td{color:var(--dim)}tr.thin td:nth-child(2){font-weight:400}"
    ".pwahl{display:flex;flex-wrap:wrap;gap:.4rem;align-items:center;margin:.2rem 0 0}.pwahl span{color:var(--dim);"
    "font-size:.85rem;margin-right:.3rem}.pbtn{padding:.3rem .8rem;border:1px solid var(--line);border-radius:6px;"
    "text-decoration:none;color:var(--fg)}.pbtn.on{background:var(--accent);border-color:var(--accent);color:var(--bg);"
    "font-weight:600}"
    ".flt{display:flex;flex-wrap:wrap;gap:.5rem 1rem;align-items:center;margin-top:.6rem}.flt label{white-space:nowrap}"
    "summary{cursor:pointer}"
    ".ems{display:grid;grid-template-columns:repeat(auto-fill,minmax(15rem,1fr));gap:.7rem;margin-bottom:1.5rem}"
    ".em{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:.7rem .9rem;box-shadow:var(--shadow);"
    "border-top:3px solid var(--amber)}"
    ".em-t{font:600 1rem var(--f-tech)}.em-q{color:var(--muted);font-size:.8rem;margin-bottom:.45rem}"
    ".em-best{font-size:1.05rem;font-weight:600}.em-alt{margin-top:.45rem;font-size:.85rem}"
    ".em-note{margin-top:.45rem;font-size:.75rem;color:var(--amber)}.em-best .be{font-size:.72rem;vertical-align:middle}"
    ".em-b{margin-top:.45rem;font-size:.72rem;color:var(--muted);border-top:1px dashed var(--border);padding-top:.35rem}"
    "@media (max-width:820px){.ems{grid-template-columns:1fr 1fr}.flt label{white-space:normal}}"
    "@media (max-width:480px){.ems{grid-template-columns:1fr}}")


def parser():
    ap = argparse.ArgumentParser(prog="bearmetal rangliste", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--nach", help="Wertung (siehe oben); ohne: Sieger je Wertung")
    ap.add_argument("--backend", choices=["vulkan", "rocm"], help="nur dieses Backend")
    ap.add_argument("--modell", nargs="+", help="nur Modelle, deren Name einen dieser Texte enthält")
    ap.add_argument("--max-vram", type=float, help="nur Modelle bis zu diesem VRAM-Bedarf in GB")
    ap.add_argument("--min-sterne", type=float, default=3.5,
                    help="ab hier zählt die Effizienz, eine Stufe höher voll (Standard 3.5)")
    ap.add_argument("--gewichte", type=float, nargs=3, default=[50, 30, 20], metavar=("Q", "T", "E"),
                    help="Gewichte für Gesamt: Qualität Tempo Effizienz (Standard 50 30 20)")
    ap.add_argument("--pro-modell", action="store_true", help="je Modell nur das bessere Backend")
    ap.add_argument("--satz", choices=list(SAETZE), default="aktuell",
                    help="aktuell: die Aufgaben ab 0.8.0 (Standard); v3: der Stand bis 0.7.0; v2: der eingefrorene Satz v2")
    ap.add_argument("--profil", choices=["schnell", "voll", "auto"], default="auto",
                    help="nur für v3 und v2 (der aktuelle Satz wertet immer voll): schnell: alle Modelle, kurze Aufgaben; voll: nur "
                         "Modelle mit vollständigem voll-Lauf; auto: voll, sobald alle ihn haben (Standard)")
    ap.add_argument("--top", type=int, help="nur die ersten N")
    ap.add_argument("--empfehlung", action="store_true", help="Empfehlung je Einsatzgebiet zeigen")
    ap.add_argument("--json", action="store_true", help="Rohdaten als JSON ausgeben")
    return ap


def main(argv=None):
    args = parser().parse_args(argv)
    entries = build(args)
    if not entries:
        print(unvollstaendig_text() or "Keine Ergebnisse gefunden (results/ ist leer).")
        if args.satz == "aktuell" and alter_stand():
            print("Seit 0.8.0 gilt ein neuer Aufgabensatz. Den alten Stand zeigt --satz v3.")
        return
    if args.json:
        print(json.dumps(entries, indent=2, ensure_ascii=False, default=dict))
        return
    crits = criteria(entries)
    if args.nach and args.nach not in crits:
        if args.nach in GEWICHTE:
            raise SystemExit(f"Noch keine Ergebnisse für {args.nach!r}.")
        raise SystemExit(f"Unbekannte Wertung {args.nach!r}. Möglich: {', '.join(crits)}")
    if args.empfehlung:
        print(render_empfehlungen_text(entries, args.pro_modell))
        return
    print(render_ranking_text(entries, args.nach, args.pro_modell, args.top) if args.nach
          else render_winners_text(entries, args.pro_modell))
    print("\n" + explain(args))
