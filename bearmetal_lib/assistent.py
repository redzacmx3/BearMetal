"""Assistent für Lücken: was den Ranglisten fehlt und welche Jobs das schließen.

Eine Rangliste ist nur fair, wenn alle Einträge dieselben Bereiche haben. Der Assistent sammelt, was fehlt
(Aufgaben je Profil, Lachsfang, Schreiben, Parcours), lässt weg, was wartende oder laufende Jobs schon
abdecken, und fasst den Rest zu möglichst wenigen Jobs zusammen. Offene Bewertungen nennt er nur, die vergibt
man auf den Berichtsseiten von Hand.

Regel je Profil: In „schnell“ fehlen nur Bereiche, die es im aktuellen Satz schon mit „schnell“ gibt (sonst
wertet die Rangliste dort für alle das andere Profil, und ein einzelner neuer Lauf würde die übrigen Einträge
unvollständig machen). „voll“ soll ganz aus voll-Läufen bestehen; dort zählen auch Bereiche, die noch niemand
mit „voll“ hat, dann für alle Einträge.
"""
import json
from collections import defaultdict

from . import aufgaben as A
from . import jobs
from . import rangliste as R
from . import ratings as rt
from .common import RESULTS

KATEGORIEN = [
    ("schnell", "Rangliste Schnell", "Aufgaben, die in der Standard-Rangliste fehlen. Ohne sie wird ein Eintrag "
                                     "nicht gewertet.", True),
    ("lachsfang", "Lachsfang", "Szene als Code, je Backend. Danach auf der Berichtsseite Sterne vergeben.", True),
    ("schreiben", "Schreiben", "Vier Texte, ein Backend je Modell reicht. Danach blind bewerten.", True),
    ("parcours", "Tempo (Parcours)", "Tempo-Messung je Backend. Ohne sie beruht das Tempo nur auf tok/s (*).", True),
    ("voll", "Deep Dive (voll)", "Schwerere Aufgaben, drei Durchgänge. Belastbarer, dauert aber je Modell und "
                                 "Backend mehrere Stunden.", False),
]
AKTIV = {"wartet", "läuft"}


def _gedeckt() -> set:
    """Was wartende oder laufende Jobs schon abdecken."""
    out = set()
    for j in jobs._load()["jobs"]:
        if j.get("status") not in AKTIV:
            continue
        a = j["argv"]
        befehl = a[0]
        models, backends = jobs._liste(a, "--models"), jobs._liste(a, "--backends")
        profil = (jobs._liste(a, "--profil") or [None])[0]
        bereiche = jobs._liste(a, "--bereiche") or list(A.BEREICHE)
        for m in models:
            if befehl == "schreiben":
                out.add(("schreiben", m))
            for b in backends:
                if befehl == "aufgaben":
                    out.update(("aufgaben", profil, m, b, x) for x in bereiche)
                else:
                    out.add((befehl, m, b))
    return out


def _aufgaben_stand():
    """(model, backend, bereich, profil) in der aktuellen Version jedes Bereichs."""
    A.bereiche_alle()  # setzt auch die Version von „eigene“
    have = set()
    for f in (RESULTS / "aufgaben").glob("*/results.json"):
        try:
            rows = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for r in rows:
            b = r.get("aufgabe")
            if b in A.VERSIONEN and str(r.get("suite")) == A.VERSIONEN[b]:
                have.add((r["model"], r["backend"], b, r.get("profil")))
    return have


def _szenen(kind):
    """(vorhandene Kombinationen, offene Bewertungen {(model, backend): Anzahl}, Seite des neuesten Laufs mit
    offenen Bewertungen) eines von Hand bewerteten Tests."""
    vorhanden, offen, link = set(), defaultdict(int), None
    items = []
    for run in rt.runs(RESULTS / kind):  # neuester zuerst
        rat = rt.load(run)
        items += [(rat, dict(r, _lauf=run.name)) for r in rt.load_rows(run)]
    for rat, r in rt.nur_neueste(items):
        vorhanden.add((r["model"], r["backend"]))
        if rt.effective(r, rat)[0] is None:
            offen[(r["model"], r["backend"])] += 1
            link = link or f"/{kind}/{r['_lauf']}/"
    return vorhanden, offen, link


def _parcours() -> set:
    out = set()
    for f in (RESULTS / "parcours").glob("*/summary.json"):
        try:
            out.update((s["model"], s["backend"]) for s in json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def _jobs_aus(befehl, luecken, profil=None):
    """luecken: [(model, backend, bereiche|None)] -> wenige Job-Parameter (gleiche Bereiche und Backends)."""
    je_modell = defaultdict(lambda: defaultdict(set))  # bereiche -> model -> backends
    for m, b, ber in luecken:
        je_modell[tuple(ber or ())][m].add(b)
    out = []
    for ber, mods in je_modell.items():
        gruppen = defaultdict(list)
        for m, bs in mods.items():
            gruppen[tuple(sorted(bs, key=["vulkan", "rocm"].index))].append(m)
        for bs, ms in gruppen.items():
            p = {"befehl": befehl, "models": sorted(ms), "backends": list(bs), "seed": 1, "satz": "aktuell", "runs": 3}
            if befehl == "aufgaben":
                p.update(profil=profil, bereiche=list(ber))
            out.append(p)
    return out


def plan() -> dict:
    gedeckt = _gedeckt()
    stand = _aufgaben_stand()
    R.collect(profil="schnell")
    unv_s, pb_s = list(R.UNVOLLSTAENDIG), dict(R.PROFIL_BEREICHE)
    entries = R.collect(profil=None)  # alle Kombinationen, die überhaupt Daten haben
    combos = sorted({(e["model"], e["backend"]) for e in entries} | {(m, b) for m, b, _ in unv_s})
    modelle = sorted({m for m, _ in combos})

    luecken = defaultdict(list)
    # Schnell: genau das, was der Rangliste fehlt
    for m, b, fehlt in unv_s:
        rest = [x for x in fehlt if ("aufgaben", "schnell", m, b, x) not in gedeckt]
        if rest:
            luecken["schnell"].append((m, b, rest))
    # Voll: alle Standardbereiche ohne voll-Lauf, auch wo noch niemand einen hat
    vorhanden_voll = {(m, b, x) for m, b, x, p in stand if p == "voll"}
    noetig_voll = [x for x in A.BEREICHE if x in pb_s or any(xx == x for _, _, xx, _ in stand)]
    for m, b in combos:
        rest = [x for x in noetig_voll if (m, b, x) not in vorhanden_voll and ("aufgaben", "voll", m, b, x) not in gedeckt]
        if rest:
            luecken["voll"].append((m, b, rest))

    bewertung = []
    lf, lf_offen, lf_link = _szenen("lachsfang")
    for m, b in combos:
        if (m, b) not in lf and ("lachsfang", m, b) not in gedeckt:
            luecken["lachsfang"].append((m, b, None))
    sw, sw_offen, sw_link = _szenen("schreiben")
    sw_modelle = {m for m, _ in sw}
    for m in modelle:
        if m not in sw_modelle and ("schreiben", m) not in gedeckt:
            b = "vulkan" if (m, "vulkan") in combos else next(bb for mm, bb in combos if mm == m)
            luecken["schreiben"].append((m, b, None))
    pc = _parcours()
    for m, b in combos:
        if (m, b) not in pc and ("parcours", m, b) not in gedeckt:
            luecken["parcours"].append((m, b, None))
    for kind, offen, link in (("Lachsfang", lf_offen, lf_link), ("Schreiben", sw_offen, sw_link)):
        if offen:
            bewertung.append({"test": kind, "anzahl": sum(offen.values()), "link": link,
                              "eintraege": [f"{m} | {b}" for m, b in sorted(offen)]})

    kategorien = []
    for key, titel, text, empfohlen in KATEGORIEN:
        lk = luecken.get(key, [])
        if not lk:
            continue
        befehl = "aufgaben" if key in ("schnell", "voll") else key
        kategorien.append({
            "key": key, "titel": titel, "text": text, "empfohlen": empfohlen,
            "eintraege": [f"{m} | {b}" + (f": {', '.join(ber)}" if ber else "") for m, b, ber in lk],
            "jobs": _jobs_aus(befehl, lk, key if befehl == "aufgaben" else None),
        })
    return {"noetig": bool(kategorien or bewertung), "kategorien": kategorien, "bewertung": bewertung,
            "wartend": sum(1 for j in jobs._load()["jobs"] if j.get("status") in AKTIV)}


def einreihen(auswahl: list) -> dict:
    """Jobs der gewählten Kategorien einreihen (Plan wird frisch berechnet)."""
    p = plan()
    n = 0
    for k in p["kategorien"]:
        if k["key"] in auswahl:
            for job in k["jobs"]:
                jobs.enqueue(job)
                n += 1
    return {"eingereiht": n}


def kurz() -> str:
    """Ein Satz für Start- und Ranglistenseite, leer wenn nichts fehlt."""
    p = plan()
    teile = [f"{k['titel']} ({len(k['eintraege'])})" for k in p["kategorien"] if k["empfohlen"]]
    offen = sum(b["anzahl"] for b in p["bewertung"])
    if offen:
        teile.append("1 offene Bewertung" if offen == 1 else f"{offen} offene Bewertungen")
    return ", ".join(teile)
