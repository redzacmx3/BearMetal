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
            if b in A.VERSIONEN and not rt.ungemessen(r) and str(r.get("suite")) == A.VERSIONEN[b]:
                have.add((r["model"], r["backend"], b, r.get("profil")))
    return have


def _szenen(kind, erlaubt=None):
    """(vorhandene Kombinationen, offene Bewertungen {(model, backend): Anzahl}, Seite des neuesten Laufs mit
    offenen Bewertungen) eines von Hand bewerteten Tests. erlaubt: nur Bewertungen dieser Modelle gelten als offen."""
    vorhanden, offen, link = set(), defaultdict(int), None
    items = []
    for run in rt.runs(RESULTS / kind):  # neuester zuerst
        rat = rt.load(run)
        items += [(rat, dict(r, _lauf=run.name)) for r in rt.load_rows(run)]
    for rat, r in rt.nur_neueste(items):
        vorhanden.add((r["model"], r["backend"]))
        if rt.effective(r, rat)[0] is None and (erlaubt is None or r["model"] in erlaubt):
            offen[(r["model"], r["backend"])] += 1
            link = link or f"/{kind}/{r['_lauf']}/"
    return vorhanden, offen, link


def _parcours() -> set:
    out = set()
    for f in (RESULTS / "parcours").glob("*/summary.json"):
        try:
            out.update((s["model"], s["backend"]) for s in json.loads(f.read_text(encoding="utf-8"))
                       if not R.parcours_abgebrochen(s))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def _jobs_aus(befehl, luecken):
    """luecken: [(model, backend, bereiche|None, profil|None)] -> wenige Job-Parameter (gleiche Bereiche, Profil
    und Backends)."""
    je_modell = defaultdict(lambda: defaultdict(set))  # (bereiche, profil) -> model -> backends
    for m, b, ber, prof in luecken:
        je_modell[(tuple(ber or ()), prof)][m].add(b)
    out = []
    for (ber, profil), mods in je_modell.items():
        gruppen = defaultdict(list)
        for m, bs in mods.items():
            gruppen[tuple(sorted(bs, key=["vulkan", "rocm"].index))].append(m)
        for bs, ms in gruppen.items():
            p = {"befehl": befehl, "models": sorted(ms), "backends": list(bs), "seed": 1, "satz": "aktuell", "runs": 3}
            if befehl == "aufgaben":
                p.update(profil=profil, bereiche=list(ber))
            out.append(p)
    return out


@R.exklusiv
def plan() -> dict:
    gedeckt = _gedeckt()
    stand = _aufgaben_stand()
    R.collect(profil="schnell")
    unv_s, pb_s = list(R.UNVOLLSTAENDIG), dict(R.PROFIL_BEREICHE)
    entries = R.collect(profil=None)  # alle Kombinationen, die überhaupt Daten haben
    combos = sorted({(e["model"], e["backend"]) for e in entries} | {(m, b) for m, b, _ in unv_s})
    from . import modelle as MO
    auswahl = MO.testauswahl(jobs.live_models())  # None: models.ini und llama nicht lesbar -> nicht filtern
    erlaubt = set(auswahl or [])
    neu = sorted(erlaubt - {m for m, _ in combos})  # in der Testauswahl, aber noch ohne jedes Ergebnis
    combos = sorted(set(combos) | {(m, b) for m in neu for b in ("vulkan", "rocm")})
    modelle = sorted({m for m, _ in combos})

    luecken = defaultdict(list)
    # Schnell-Rangliste: alle Bereiche, je mit dem Profil, das sie dort wertet. Hat noch niemand Aufgaben-Ergebnisse,
    # fehlen sie auch den Modellen, die nur Lachsfang, Schreiben oder Parcours haben
    for m, b in [c for c in combos if not pb_s or c[0] in neu]:
        for prof in ("schnell", "voll"):
            rest = [x for x in (pb_s or A.BEREICHE)
                    if pb_s.get(x, "schnell") == prof and ("aufgaben", prof, m, b, x) not in gedeckt]
            if rest:
                luecken["schnell"].append((m, b, rest, prof))
    # Schnell: genau das, was der Rangliste fehlt, je Bereich mit dem Profil, das die Rangliste dort wertet
    for m, b, fehlt in unv_s:
        for prof in ("schnell", "voll"):
            rest = [x for x in fehlt if pb_s.get(x) == prof and ("aufgaben", prof, m, b, x) not in gedeckt]
            if rest:
                luecken["schnell"].append((m, b, rest, prof))
    # Voll: alle Standardbereiche ohne voll-Lauf, auch wo noch niemand einen hat
    vorhanden_voll = {(m, b, x) for m, b, x, p in stand if p == "voll"}
    noetig_voll = [x for x in A.BEREICHE if x in pb_s or any(xx == x for _, _, xx, _ in stand)]
    for m, b in combos:
        rest = [x for x in noetig_voll if (m, b, x) not in vorhanden_voll and ("aufgaben", "voll", m, b, x) not in gedeckt]
        if rest:
            luecken["voll"].append((m, b, rest, "voll"))

    bewertung = []
    lf, lf_offen, lf_link = _szenen("lachsfang", auswahl and erlaubt)
    for m, b in combos:
        if (m, b) not in lf and ("lachsfang", m, b) not in gedeckt:
            luecken["lachsfang"].append((m, b, None, None))
    sw, sw_offen, sw_link = _szenen("schreiben", auswahl and erlaubt)
    sw_modelle = {m for m, _ in sw}
    for m in modelle:
        if m not in sw_modelle and ("schreiben", m) not in gedeckt:
            b = "vulkan" if (m, "vulkan") in combos else next(bb for mm, bb in combos if mm == m)
            luecken["schreiben"].append((m, b, None, None))
    pc = _parcours()
    for m, b in combos:
        if (m, b) not in pc and ("parcours", m, b) not in gedeckt:
            luecken["parcours"].append((m, b, None, None))
    for kind, offen, link in (("Lachsfang", lf_offen, lf_link), ("Schreiben", sw_offen, sw_link)):
        if offen:
            bewertung.append({"test": kind, "anzahl": sum(offen.values()), "link": link,
                              "eintraege": [f"{m} | {b}" for m, b in sorted(offen)]})

    if auswahl is not None:
        luecken = {k: [x for x in v if x[0] in erlaubt] for k, v in luecken.items()}
    kategorien = []
    for key, titel, text, empfohlen in KATEGORIEN:
        lk = luecken.get(key, [])
        if not lk:
            continue
        befehl = "aufgaben" if key in ("schnell", "voll") else key
        kategorien.append({
            "key": key, "titel": titel, "text": text, "empfohlen": empfohlen,
            "eintraege": [f"{m} | {b}" + (f": {', '.join(ber)}" if ber else "") + (f" ({prof})" if key == "schnell"
                          and prof != "schnell" else "") for m, b, ber, prof in lk],
            "jobs": _jobs_aus(befehl, lk),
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


# ---------- Modellkarten (Berichte) ----------

TESTS = [("schnell", "Aufgaben schnell", True), ("voll", "Aufgaben voll", False), ("lachsfang", "Lachsfang", True),
         ("schreiben", "Schreiben", True), ("parcours", "Parcours", True), ("korrektheit", "Korrektheit", False)]


def _korrektheit() -> set:
    out = set()
    for f in (RESULTS / "korrektheit").glob("*/summary.json"):
        try:
            out.update((r["model"], r["backend"]) for r in json.loads(f.read_text(encoding="utf-8")) if "ppl" in r)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


@R.exklusiv
def karten(modelle=None) -> list:
    """Je Modell: welche Tests je Backend gelaufen, teilweise, offen, eingereiht oder noch zu bewerten sind.
    Zellen: {"s": ok|teil|offen|wartet|bewerten|geteilt, "info": Text}. `modelle`: diese Modelle bekommen auch
    ohne Ergebnisse eine Karte (beide Backends, alles offen)."""
    gedeckt = _gedeckt()
    stand = _aufgaben_stand()
    R.collect(profil="schnell")
    pb_s, unv_s = dict(R.PROFIL_BEREICHE), list(R.UNVOLLSTAENDIG)
    entries = R.collect(profil=None)
    combos = {(e["model"], e["backend"]) for e in entries} | {(m, b) for m, b, _ in unv_s}
    # Schnell: alle Bereiche, je mit dem Profil, das die Schnell-Rangliste dort wertet; Voll: alles mit voll
    noetig = {"schnell": {x: pb_s[x] for x in A.BEREICHE if x in pb_s},
              "voll": {x: "voll" for x in A.BEREICHE if x in pb_s or any(xx == x for _, _, xx, _ in stand)}}
    lf, lf_offen, _ = _szenen("lachsfang")
    sw, sw_offen, _ = _szenen("schreiben")
    pc, ko = _parcours(), _korrektheit()

    def aufgaben(m, b, profil):
        soll = noetig[profil] or {x: profil for x in A.BEREICHE}  # noch gar keine Aufgaben-Ergebnisse
        have = [x for x, p in soll.items() if (m, b, x, p) in stand]
        fehlt = [x for x in soll if x not in have]
        if not fehlt:
            return {"s": "ok", "info": f"{len(soll)} von {len(soll)} Bereichen"}
        if all(("aufgaben", soll[x], m, b, x) in gedeckt for x in fehlt):
            return {"s": "wartet", "info": "eingereiht: " + ", ".join(fehlt)}
        return {"s": "teil" if have else "offen", "info": "fehlt: " + ", ".join(fehlt)}

    def einfach(befehl, m, b, vorhanden, offen=None):
        if (m, b) in vorhanden:
            if offen and offen.get((m, b)):
                return {"s": "bewerten", "info": f"{offen[(m, b)]} noch ohne Sterne"}
            return {"s": "ok", "info": "gemessen"}
        if (befehl, m, b) in gedeckt:
            return {"s": "wartet", "info": "eingereiht"}
        return {"s": "offen", "info": "noch nicht gelaufen"}

    out = []
    for m in sorted({m for m, _ in combos} | set(modelle or []), key=str.lower):
        bs = [b for b in ("vulkan", "rocm") if (m, b) in combos] or ["vulkan", "rocm"]
        zeilen = []
        for key, titel, wichtig in TESTS:
            zellen = []
            for b in bs:
                if key in ("schnell", "voll"):
                    z = aufgaben(m, b, key)
                elif key == "schreiben":
                    if (m, b) in sw:
                        z = einfach("schreiben", m, b, sw, sw_offen)
                    elif any(mm == m for mm, _ in sw):
                        z = {"s": "geteilt", "info": "gilt vom anderen Backend (Textqualität hängt nicht am Backend)"}
                    elif ("schreiben", m) in gedeckt:
                        z = {"s": "wartet", "info": "eingereiht"}
                    else:
                        z = {"s": "offen", "info": "noch nicht gelaufen (ein Backend reicht)"}
                elif key == "lachsfang":
                    z = einfach("lachsfang", m, b, lf, lf_offen)
                elif key == "parcours":
                    z = einfach("parcours", m, b, pc)
                else:
                    z = einfach("korrektheit", m, b, ko)
                zellen.append(z)
            zeilen.append({"test": key, "titel": titel, "wichtig": wichtig, "zellen": zellen})
        wichtige = [z for r in zeilen if r["wichtig"] for z in r["zellen"]]
        out.append({"model": m, "backends": bs, "zeilen": zeilen,
                    "fertig": sum(z["s"] in ("ok", "geteilt") for z in wichtige), "gesamt": len(wichtige),
                    "luecken": any(z["s"] in ("offen", "teil") for z in wichtige),
                    "bewerten": any(z["s"] == "bewerten" for r in zeilen for z in r["zellen"])})
    return out
