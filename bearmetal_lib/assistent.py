"""Assistent für Lücken: was den Ranglisten fehlt und welche Jobs das schließen.

Eine Rangliste ist nur fair, wenn alle Einträge dieselben Bereiche haben. Der Assistent sammelt, was fehlt
(Aufgaben, Lachsfang, Schreiben, Parcours), lässt weg, was wartende oder laufende Jobs schon
abdecken, und fasst den Rest zu möglichst wenigen Jobs zusammen. Offene Bewertungen nennt er nur, die vergibt
man auf den Berichtsseiten von Hand.

Vorgeschlagen wird nur, was die Rangliste wertet: Aufgaben (Profil voll), Lachsfang und Schreiben auf Vulkan, sie gelten
auch für ROCm, dazu der Parcours auf beiden Backends. Ein Modell, das bisher nur auf ROCm lief, wird ganz dort gemessen.
"""
import json
from collections import Counter, defaultdict

from . import aufgaben as A
from . import jobs
from . import fassungen
from . import rangliste as R
from . import ratings as rt
from .common import RESULTS

KATEGORIEN = [
    ("aufgaben", "Aufgaben", "Schwerere Aufgaben, zwei Durchgänge, auf Vulkan (gilt auch für ROCm). Ohne sie wird ein Modell nicht gewertet. "
                             "Je nach Modell etwa eine halbe bis gut eine Stunde.", True),
    ("lachsfang", "Lachsfang", "Szene als Code, auf Vulkan. Danach auf der Berichtsseite Sterne vergeben.", True),
    ("schreiben", "Schreiben", "Vier Texte, auf Vulkan. Danach blind bewerten.", True),
    ("parcours", "Tempo (Parcours)", "Tempo-Messung je Backend. Erst damit erscheint ein Modell mit ROCm in der Rangliste; Strom und Dauer der "
                                     "Aufgaben werden dort daraus geschätzt.", True),
]
AKTIV = {"wartet", "läuft"}
FRUEHER = "nur mit einer früheren Fassung der Modelldatei gemessen"


def NIE(*_):
    return False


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


def _aufgaben_stand(frueher=None):
    """(model, backend, bereich, profil) in der aktuellen Version jedes Bereichs, gemessen mit der aktuellen Modelldatei.
    frueher: siehe fassungen.pruefer; NIE lässt auch Läufe mit einer früheren Datei gelten."""
    frueher = frueher or fassungen.pruefer()
    A.bereiche_alle()  # setzt auch die Version von „eigene“
    have = set()
    for f in (RESULTS / "aufgaben").glob("*/results.json"):
        try:
            rows = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for r in rows:
            b = r.get("aufgabe")
            if b in A.VERSIONEN and not rt.ungemessen(r) and str(r.get("suite")) == A.VERSIONEN[b] \
                    and not frueher(r["model"], f.parent.name, r.get("fassung")):
                have.add((r["model"], r["backend"], b, r.get("profil")))
    return have


def _szenen(kind, erlaubt=None, frueher=None):
    """(vorhandene Kombinationen, offene Bewertungen {(model, backend): Anzahl}, Seite des neuesten Laufs mit
    offenen Bewertungen) eines von Hand bewerteten Tests. erlaubt: nur Bewertungen dieser Modelle gelten als offen."""
    vorhanden, offen, link = set(), defaultdict(int), None
    frueher = frueher or fassungen.pruefer()
    items = []
    for run in rt.runs(RESULTS / kind):  # neuester zuerst
        rat = rt.load(run)
        items += [(rat, dict(r, _lauf=run.name)) for r in rt.load_rows(run)]
    aktuell = [it for it in items if not frueher(it[1]["model"], it[1]["_lauf"], it[1].get("fassung"))]
    vorhanden = {(r["model"], r["backend"]) for _, r in aktuell}
    # offen sind Texte und Szenen der aktuellen Modelldatei; gibt es mit ihr noch keine, die der früheren
    for rat, r in rt.nur_neueste(aktuell + [it for it in items if (it[1]["model"], it[1]["backend"]) not in vorhanden]):
        if rt.effective(r, rat)[0] is None and (erlaubt is None or r["model"] in erlaubt):
            offen[(r["model"], r["backend"])] += 1
            link = link or f"/{kind}/{r['_lauf']}/"
    return vorhanden, offen, link


def _parcours(mindestens=1, frueher=None) -> set:
    """Kombinationen mit mindestens so vielen Parcours-Läufen ohne Abbruch."""
    out = Counter()
    frueher = frueher or fassungen.pruefer()
    for f in (RESULTS / "parcours").glob("*/summary.json"):
        try:
            out.update((s["model"], s["backend"]) for s in json.loads(f.read_text(encoding="utf-8"))
                       if not R.parcours_abgebrochen(s) and not frueher(s["model"], f.parent.name, s.get("fassung")))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return {k for k, n in out.items() if n >= mindestens}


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


def _kombinationen() -> tuple:
    """(alle Kombinationen mit irgendwelchen Daten, auch aus dem alten Satz; ROCm-Einträge, für die Angaben im Parcours fehlen)."""
    alle, luecke = set(), set()
    for satz in ("v3", "aktuell"):  # der aktuelle zuletzt, damit die Rangliste danach ihn zeigt
        for e in R.collect(satz=satz, profil=None):
            alle.add((e["model"], e["backend"]))
            if e["luecke"]:
                luecke.add(e["model"])
    return alle, luecke


def _heimat(m, combos) -> str:
    """Backend für alles, was die Qualität misst."""
    return "rocm" if (m, "rocm") in combos and (m, "vulkan") not in combos else "vulkan"


def _backends(m, combos) -> tuple:
    return ("rocm",) if _heimat(m, combos) == "rocm" else ("vulkan", "rocm")


@R.exklusiv
def plan() -> dict:
    gedeckt = _gedeckt()
    stand = _aufgaben_stand()
    combos, ohne_angaben = _kombinationen()
    from . import modelle as MO
    auswahl = MO.testauswahl(jobs.live_models())  # None: models.ini und llama nicht lesbar -> nicht filtern
    erlaubt = set(auswahl or [])
    modelle = sorted(erlaubt if auswahl is not None else {m for m, _ in combos})
    lf, lf_offen, lf_link = _szenen("lachsfang", auswahl and erlaubt)
    sw, sw_offen, sw_link = _szenen("schreiben", auswahl and erlaubt)
    pc, wiederholt = _parcours(), _parcours(2)

    luecken = defaultdict(list)
    for m in modelle:
        b = _heimat(m, combos)
        rest = [x for x in A.BEREICHE if (m, b, x, "voll") not in stand and ("aufgaben", "voll", m, b, x) not in gedeckt]
        if rest:
            luecken["aufgaben"].append((m, b, rest, "voll"))
        if (m, b) not in lf and ("lachsfang", m, b) not in gedeckt:
            luecken["lachsfang"].append((m, b, None, None))
        if not any(mm == m for mm, _ in sw) and ("schreiben", m) not in gedeckt:
            luecken["schreiben"].append((m, b, None, None))
        for bb in _backends(m, combos):
            if ((m, bb) not in pc or m in ohne_angaben and (m, bb) not in wiederholt) and ("parcours", m, bb) not in gedeckt:
                luecken["parcours"].append((m, bb, None, None))

    bewertung = []
    for kind, offen, link in (("Lachsfang", lf_offen, lf_link), ("Schreiben", sw_offen, sw_link)):
        if offen:
            bewertung.append({"test": kind, "anzahl": sum(offen.values()), "link": link,
                              "eintraege": [f"{m} | {b}" for m, b in sorted(offen)]})
    kategorien = [{"key": key, "titel": titel, "text": text, "empfohlen": empfohlen,
                   "eintraege": [f"{m} | {b}" + (f": {', '.join(ber)}" if ber else "") for m, b, ber, _ in luecken[key]],
                   "jobs": _jobs_aus(key, luecken[key])}
                  for key, titel, text, empfohlen in KATEGORIEN if luecken.get(key)]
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

TESTS = [("aufgaben", "Aufgaben", True), ("lachsfang", "Lachsfang", True),
         ("schreiben", "Schreiben", True), ("parcours", "Parcours", True), ("korrektheit", "Korrektheit", False)]


def _korrektheit(frueher=None) -> set:
    out = set()
    frueher = frueher or fassungen.pruefer()
    for f in (RESULTS / "korrektheit").glob("*/summary.json"):
        try:
            out.update((r["model"], r["backend"]) for r in json.loads(f.read_text(encoding="utf-8"))
                       if "ppl" in r and not frueher(r["model"], f.parent.name))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


@R.exklusiv
def karten(modelle=None) -> list:
    """Je Modell: welche Tests je Backend gelaufen, teilweise, offen, eingereiht oder noch zu bewerten sind.
    Zellen: {"s": ok|teil|offen|wartet|bewerten|geteilt, "info": Text}; geteilt mit "von" = Stand auf Vulkan. `modelle`: diese Modelle bekommen auch
    ohne Ergebnisse eine Karte (beide Backends, alles offen)."""
    gedeckt = _gedeckt()
    stand = _aufgaben_stand()
    combos, _ = _kombinationen()
    lf, lf_offen, _ = _szenen("lachsfang")
    sw, sw_offen, _ = _szenen("schreiben")
    pc, ko = _parcours(), _korrektheit()
    # auch mit einer früheren Modelldatei gemessen: Lücke, aber mit anderer Erklärung
    frueher = {"aufgaben": {x[:2] for x in _aufgaben_stand(NIE)}, "parcours": _parcours(frueher=NIE), "korrektheit": _korrektheit(NIE),
               **{k: _szenen(k, frueher=NIE)[0] for k in ("lachsfang", "schreiben")}}

    def aufgaben(m, b):
        have = [x for x in A.BEREICHE if (m, b, x, "voll") in stand]
        fehlt = [x for x in A.BEREICHE if x not in have]
        if not fehlt:
            return {"s": "ok", "info": f"{len(have)} von {len(have)} Bereichen"}
        if all(("aufgaben", "voll", m, b, x) in gedeckt for x in fehlt):
            return {"s": "wartet", "info": "eingereiht: " + ", ".join(fehlt)}
        return {"s": "teil" if have else "offen",
                "info": FRUEHER if not have and (m, b) in frueher["aufgaben"] else "fehlt: " + ", ".join(fehlt)}

    def einfach(befehl, m, b, vorhanden, offen=None):
        if (m, b) in vorhanden:
            if offen and offen.get((m, b)):
                return {"s": "bewerten", "info": f"{offen[(m, b)]} noch ohne Sterne"}
            return {"s": "ok", "info": "gemessen"}
        if (befehl, m, b) in gedeckt:
            return {"s": "wartet", "info": "eingereiht"}
        return {"s": "offen", "info": FRUEHER if (m, b) in frueher.get(befehl, ()) else "noch nicht gelaufen"}

    out = []
    for m in sorted({m for m, _ in combos} | set(modelle or []), key=str.lower):
        bs, heimat = _backends(m, combos), _heimat(m, combos)
        zeilen = []
        for key, titel, wichtig in TESTS:
            zellen = []
            for b in bs:
                if key in ("aufgaben", "lachsfang", "schreiben") and b != heimat:
                    z = {"s": "geteilt", "info": "gilt von Vulkan (Qualität hängt nicht am Backend)"}
                elif key == "aufgaben":
                    z = aufgaben(m, b)
                elif key == "schreiben":
                    da = next((bb for bb in (b, "rocm") if (m, bb) in sw), None)  # ein Backend reicht, auch bei alten Läufen
                    if da:
                        z = einfach("schreiben", m, da, sw, sw_offen)
                    elif ("schreiben", m) in gedeckt:
                        z = {"s": "wartet", "info": "eingereiht"}
                    else:
                        z = einfach("schreiben", m, b, sw)
                elif key == "lachsfang":
                    z = einfach("lachsfang", m, b, lf, lf_offen)
                elif key == "parcours":
                    z = einfach("parcours", m, b, pc)
                else:
                    z = einfach("korrektheit", m, b, ko)
                zellen.append(z)
            quelle = next((z["s"] for z in zellen if z["s"] != "geteilt"), "offen")
            for z in zellen:
                if z["s"] == "geteilt":
                    z["von"] = quelle
            zeilen.append({"test": key, "titel": titel, "wichtig": wichtig, "zellen": zellen})
        wichtige = [z for r in zeilen if r["wichtig"] for z in r["zellen"] if z["s"] != "geteilt"]
        out.append({"model": m, "backends": list(bs), "zeilen": zeilen,
                    "fertig": sum(z["s"] == "ok" for z in wichtige), "gesamt": len(wichtige),
                    "luecken": any(z["s"] in ("offen", "teil") for z in wichtige),
                    "bewerten": any(z["s"] == "bewerten" for r in zeilen for z in r["zellen"])})
    return out
